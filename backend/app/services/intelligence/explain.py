"""Structured, evidence-based explanations ('Why Genie Recommended This').

Separates verified dataset facts, deterministic calculations, user-approved
preferences, ranking factors, and honest missing-information disclosures.
Never exposes private LLM chain-of-thought or fabricates attributes.
"""

from __future__ import annotations

from typing import Any

MISSING_CATALOG_DISCLOSURE = (
    "Full ingredient lists, kitchen cross-contact information, portion sizes, "
    "taxes, delivery charges, and discounts are unavailable in the dataset."
)


def build_dish_explanation(
    *,
    dish: dict[str, Any],
    restaurant: dict[str, Any] | None = None,
    user_diet: str | None = None,
    user_allergens: list[str] | None = None,
    budget_inr: int | None = None,
    eta_minutes: int | None = None,
    max_eta_minutes: int | None = None,
    matched_preferences: list[str] | None = None,
    ranking_note: str | None = None,
    is_recovery_alternative: bool = False,
) -> dict[str, Any]:
    """Build a concise, auditable explanation backed strictly by real data."""
    verified_facts: list[str] = []
    calculations: list[str] = []
    preferences: list[str] = list(matched_preferences or [])
    ranking_factors: list[str] = []
    missing_info: list[str] = [MISSING_CATALOG_DISCLOSURE]

    verified_facts.append(f"Dataset price: ₹{dish['price']} ({dish['id']})")
    verified_facts.append(f"Dataset rating: {dish['rating']}★")
    veg_label = "Jain-friendly veg" if dish.get("jain_friendly") else str(dish.get("veg_type", "unknown"))
    verified_facts.append(f"Dietary tag: {veg_label}")
    if dish.get("spice_level") is not None:
        verified_facts.append(f"Spice level: {dish['spice_level']}/5")

    listed_allergens = dish.get("allergens") or []
    if user_allergens:
        conflicts = sorted(set(user_allergens) & set(listed_allergens))
        if conflicts:
            verified_facts.append(f"Listed allergen conflict: {', '.join(conflicts)}")
        else:
            missing_info.insert(
                0,
                f"No {', '.join(user_allergens)} allergen is listed in the dataset. "
                "Ingredient and cross-contact information is unavailable.",
            )
    elif listed_allergens:
        verified_facts.append(f"Listed allergens: {', '.join(listed_allergens)}")

    if user_diet:
        verified_facts.append(f"Checked against '{user_diet}' profile rule")

    if restaurant is not None:
        verified_facts.append(
            f"Restaurant {restaurant.get('name', restaurant.get('id'))}: "
            f"{'Open' if restaurant.get('is_open') else 'Closed'}"
        )

    if budget_inr is not None:
        diff = budget_inr - int(dish["price"])
        if diff >= 0:
            calculations.append(f"Fits ₹{budget_inr} budget (₹{diff} remaining before other items)")
        else:
            calculations.append(f"Exceeds ₹{budget_inr} budget by ₹{abs(diff)}")

    if eta_minutes is not None:
        eta_txt = f"Estimated ETA: {eta_minutes} min (prep + 25 km/h Haversine travel assumption)"
        if max_eta_minutes is not None:
            eta_txt += " — within limit" if eta_minutes <= max_eta_minutes else " — above limit"
        calculations.append(eta_txt)

    if is_recovery_alternative:
        ranking_factors.append("Selected as a compatible safe alternative during failure recovery")
    if ranking_note:
        ranking_factors.append(ranking_note)

    summary_parts = [f"₹{dish['price']}", f"{dish['rating']}★", veg_label]
    if eta_minutes is not None:
        summary_parts.append(f"~{eta_minutes} min")
    if matched_preferences:
        summary_parts.append("Matches saved preference")

    return {
        "summary": " · ".join(summary_parts),
        "verified_facts": verified_facts,
        "calculations": calculations,
        "user_preferences": preferences,
        "ranking_factors": ranking_factors,
        "missing_information": missing_info,
    }
