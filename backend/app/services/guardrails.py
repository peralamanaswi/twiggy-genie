"""Deterministic backend business guardrails and dataset-grounded ETA math.

These rules execute in Python/SQL independently of any AI model so neither
hallucinations nor prompt injections can bypass allergy, diet, budget,
availability, or confirmation restrictions.
"""

from __future__ import annotations

import math

from app.errors import GuardrailError

SUPPORTED_DIETS: frozenset[str] = frozenset({"veg", "nonveg", "jain", "eggetarian"})

# Synonym maps keep diet & allergen validation consistent across REST, eval, and MCP.
_DIET_ALIASES: dict[str, str] = {
    "veg": "veg",
    "vegetarian": "veg",
    "nonveg": "nonveg",
    "non-veg": "nonveg",
    "non_veg": "nonveg",
    "non-vegetarian": "nonveg",
    "jain": "jain",
    "eggetarian": "eggetarian",
    "egg": "eggetarian",
    "ovo-vegetarian": "eggetarian",
}

_ALLERGEN_ALIASES: dict[str, str] = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "tree_nut": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "nut": "tree_nut",
    "nuts": "tree_nut",
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "gluten": "gluten",
    "wheat": "gluten",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "egg": "egg",
    "eggs": "egg",
    "shellfish": "shellfish",
    "shrimp": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
}

# Dataset city fallback coordinates (used only when a user has not saved lat/lng yet).
CITY_DEFAULT_COORDS: dict[str, tuple[float, float]] = {
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}

# Documented assumption for the travel-time term in:
# `Delivery ETA = prep_minutes + travel time from restaurant lat/lng to user address`
# (Exact courier speed is not pinned in twiggy_genie_v1/README.md.)
COURIER_SPEED_KMH = 25.0
MIN_TRAVEL_MINUTES = 5
MAX_REASONABLE_TRAVEL_MINUTES = 120


def normalize_diet(raw_diet: str) -> str:
    cleaned = raw_diet.strip().lower()
    if cleaned not in _DIET_ALIASES:
        raise GuardrailError(
            "invalid_diet",
            f"Unsupported diet '{raw_diet}'. Allowed values: veg, nonveg, jain, eggetarian.",
        )
    return _DIET_ALIASES[cleaned]


def normalize_allergens(allergens: list[str] | None) -> list[str]:
    if not allergens:
        return []
    result: list[str] = []
    seen: set[str] = set()
    for item in allergens:
        cleaned = item.strip().lower().replace("-", " ")
        if not cleaned:
            continue
        canonical = _ALLERGEN_ALIASES.get(cleaned, cleaned.replace(" ", "_"))
        if canonical not in seen:
            seen.add(canonical)
            result.append(canonical)
    return result


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in kilometers between two lat/lng coordinates."""
    earth_radius_km = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * earth_radius_km * math.asin(min(1.0, math.sqrt(a)))


def resolve_user_coords(
    *,
    city: str | None,
    address_lat: float | None,
    address_lng: float | None,
) -> tuple[float, float] | None:
    if address_lat is not None and address_lng is not None:
        return address_lat, address_lng
    if city:
        return CITY_DEFAULT_COORDS.get(city.strip().lower())
    return None


def calculate_delivery_eta(
    *,
    prep_minutes: int,
    restaurant_lat: float,
    restaurant_lng: float,
    user_lat: float | None,
    user_lng: float | None,
    city: str | None = None,
) -> tuple[int, float | None]:
    """Compute `(eta_minutes, distance_km)` following the dataset README formula:

    `ETA = prep_minutes + travel time from restaurant lat/lng to user address`
    Uses Haversine distance at `COURIER_SPEED_KMH` (25 km/h) with a 5-min minimum
    travel time. If no coordinates can be resolved, assumes 15-min default travel.
    """
    coords = resolve_user_coords(city=city, address_lat=user_lat, address_lng=user_lng)
    if coords is None:
        return int(prep_minutes) + 15, None

    dist_km = haversine_km(restaurant_lat, restaurant_lng, coords[0], coords[1])
    raw_travel = (dist_km / COURIER_SPEED_KMH) * 60.0
    travel_minutes = max(MIN_TRAVEL_MINUTES, min(MAX_REASONABLE_TRAVEL_MINUTES, math.ceil(raw_travel)))
    return int(prep_minutes) + travel_minutes, round(dist_km, 2)


def is_dish_diet_compatible(diet: str, veg_type: str, jain_friendly: bool) -> bool:
    """Map dataset `veg_type` (`veg`, `egg`, `nonveg`) and `jain_friendly` to user diets."""
    canonical = normalize_diet(diet)
    if canonical == "jain":
        return veg_type == "veg" and bool(jain_friendly)
    if canonical == "veg":
        return veg_type == "veg"
    if canonical == "eggetarian":
        return veg_type in ("veg", "egg")
    return True


def find_allergen_conflicts(user_allergens: list[str], dish_allergens: list[str]) -> list[str]:
    blocked = set(normalize_allergens(user_allergens))
    present = set(normalize_allergens(dish_allergens))
    return sorted(blocked & present)


def check_restaurant_open(restaurant_id: str, is_open: bool) -> None:
    if not is_open:
        raise GuardrailError(
            "restaurant_closed",
            f"Restaurant {restaurant_id} is currently closed and cannot accept orders.",
            status_code=409,
            details={"restaurant_id": restaurant_id},
        )


def check_dish_allowed_for_profile(
    *,
    dish_id: str,
    dish_name: str,
    veg_type: str,
    jain_friendly: bool,
    dish_allergens: list[str],
    user_diet: str,
    user_allergens: list[str],
) -> None:
    """Enforce diet and allergen safety deterministically on the backend."""
    if not is_dish_diet_compatible(user_diet, veg_type, jain_friendly):
        raise GuardrailError(
            "diet_mismatch",
            f"Dish '{dish_name}' ({dish_id}) is not compatible with your '{user_diet}' diet.",
            details={
                "dish_id": dish_id,
                "user_diet": user_diet,
                "veg_type": veg_type,
                "jain_friendly": jain_friendly,
            },
        )
    conflicts = find_allergen_conflicts(user_allergens, dish_allergens)
    if conflicts:
        raise GuardrailError(
            "allergen_conflict",
            f"Dish '{dish_name}' ({dish_id}) contains restricted allergen(s): {', '.join(conflicts)}.",
            details={"dish_id": dish_id, "conflicting_allergens": conflicts},
        )


def check_budget(
    *,
    total_inr: int,
    budget_inr: int | None,
    budget_source: str = "default",
) -> None:
    """Enforce budget without silently exceeding it."""
    if budget_inr is not None and total_inr > budget_inr:
        hint = (
            "Please remove an item or explicitly update your budget to continue."
            if budget_source == "default"
            else "Total exceeds your specified budget."
        )
        raise GuardrailError(
            "budget_exceeded",
            f"Cart total ₹{total_inr} exceeds your {budget_source} budget of ₹{budget_inr}. {hint}",
            details={
                "total_inr": total_inr,
                "budget_inr": budget_inr,
                "budget_source": budget_source,
            },
        )
