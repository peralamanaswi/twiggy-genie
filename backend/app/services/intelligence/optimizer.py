"""Deterministic bounded AI Budget Optimizer over real Supabase catalog data.

Algorithm:
- Step 1: Strictly filter open restaurants and compatible dishes via Genie Shield
  (diet, Jain, normalized allergens, optional ETA, optional disliked terms).
- Step 2: Within each single restaurant (preserving single-restaurant cart rule),
  run a bounded search (`MAX_COMBO_ITEMS=3`, `MAX_COMBINATIONS_EVALUATED=2000`)
  to find exact integer-INR dish combinations whose total <= `budget_inr`.
- Step 3: Rank valid combinations deterministically using documented weights:
    rating (45%) + budget utilization efficiency (30%) + speed/ETA (15%) + preference bonus (10%).
- Never invents taxes, delivery fees, discounts, portion sizes, or meal categories!
- Never modifies the user's cart automatically.
"""

from __future__ import annotations

import itertools
import time
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Dish, Profile, Restaurant
from app.errors import GuardrailError, NotFoundError
from app.services.guardrails import (
    calculate_delivery_eta,
    find_allergen_conflicts,
    is_dish_diet_compatible,
)
from app.services.intelligence.explain import MISSING_CATALOG_DISCLOSURE, build_dish_explanation
from app.services.intelligence.memory import get_active_preferences

MAX_RESTAURANTS_SCANNED = 12
MAX_DISHES_PER_RESTAURANT = 25
MAX_COMBINATIONS_EVALUATED = 2000
MAX_COMBO_ITEMS = 3

OPTIMIZER_WEIGHTS = {
    "rating": 0.45,
    "budget_efficiency": 0.30,
    "eta_speed": 0.15,
    "preference_match": 0.10,
}


async def optimize_budget_meals(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    budget_inr: int,
    max_items: int = 2,
    city: str | None = None,
    cuisine: str | None = None,
    restaurant_id: str | None = None,
    max_eta_minutes: int | None = None,
    preferred_spice_level: int | None = None,
    limit: int = 5,
) -> dict[str, Any]:
    """Find top deterministic valid meal combinations strictly within `budget_inr`."""
    if budget_inr <= 0:
        raise GuardrailError("invalid_budget", "budget_inr must be a positive integer.")
    max_items = max(1, min(MAX_COMBO_ITEMS, int(max_items)))
    limit = max(1, min(10, int(limit)))

    start = time.perf_counter()
    profile = (
        await session.execute(select(Profile).where(Profile.user_id == user_id))
    ).scalar_one_or_none()
    if profile is None:
        raise NotFoundError("User profile not found.")

    prefs = await get_active_preferences(session, user_id)
    disliked = [d.lower() for d in prefs["disliked_terms"]]
    fav_cuisines = {c.lower() for c in prefs["favorite_cuisines"]}
    fav_rests = set(prefs["favorite_restaurant_ids"])
    fav_dishes = set(prefs["favorite_dish_ids"])
    target_spice = preferred_spice_level if preferred_spice_level is not None else prefs["preferred_spice_level"]

    target_city = (city or profile.city).strip()
    rest_stmt = select(Restaurant).where(Restaurant.is_open.is_(True))
    if restaurant_id:
        rest_stmt = rest_stmt.where(Restaurant.id == restaurant_id.strip())
    else:
        rest_stmt = rest_stmt.where(func.lower(Restaurant.city) == target_city.lower())
        if cuisine:
            rest_stmt = rest_stmt.where(func.lower(Restaurant.cuisine) == cuisine.strip().lower())
    rest_stmt = rest_stmt.order_by(Restaurant.rating.desc(), Restaurant.id.asc()).limit(MAX_RESTAURANTS_SCANNED)
    restaurants = list((await session.execute(rest_stmt)).scalars().all())

    if restaurant_id and not restaurants:
        existing_rest = await session.get(Restaurant, restaurant_id.strip())
        if existing_rest is not None and not existing_rest.is_open:
            return {
                "budget_inr": budget_inr,
                "max_items": max_items,
                "results": [],
                "combinations_evaluated": 0,
                "restaurants_scanned": 0,
                "duration_ms": round((time.perf_counter() - start) * 1000, 2),
                "weights": OPTIMIZER_WEIGHTS,
                "message": f"Restaurant {restaurant_id} is currently closed and excluded.",
                "missing_information": MISSING_CATALOG_DISCLOSURE,
            }

    candidates: list[dict[str, Any]] = []
    combinations_evaluated = 0
    user_allergens = list(profile.allergens or [])

    # Batch-fetch dishes for all scanned restaurants in ONE query (avoids N+1 DB round-trips)
    all_rest_ids = [r.id for r in restaurants]
    dishes_by_rest: dict[str, list[Dish]] = {rid: [] for rid in all_rest_ids}
    if all_rest_ids:
        all_dishes = list(
            (
                await session.execute(
                    select(Dish)
                    .where(Dish.restaurant_id.in_(all_rest_ids), Dish.price <= budget_inr)
                    .order_by(Dish.restaurant_id.asc(), Dish.rating.desc(), Dish.price.asc(), Dish.id.asc())
                )
            )
            .scalars()
            .all()
        )
        for d in all_dishes:
            bucket = dishes_by_rest.get(d.restaurant_id)
            if bucket is not None and len(bucket) < MAX_DISHES_PER_RESTAURANT:
                bucket.append(d)

    for rest in restaurants:
        if combinations_evaluated >= MAX_COMBINATIONS_EVALUATED:
            break
        dishes = dishes_by_rest.get(rest.id, [])

        # Mandatory safety filter FIRST (never compromises diet/allergens)
        safe_dishes: list[tuple[Dish, int, float | None]] = []
        for d in dishes:
            if not is_dish_diet_compatible(profile.diet, d.veg_type, d.jain_friendly):
                continue
            if find_allergen_conflicts(user_allergens, list(d.allergens or [])):
                continue
            if disliked and any(term in d.name.lower() for term in disliked):
                continue
            eta, dist_km = calculate_delivery_eta(
                prep_minutes=d.prep_minutes,
                restaurant_lat=rest.lat,
                restaurant_lng=rest.lng,
                user_lat=profile.address_lat,
                user_lng=profile.address_lng,
                city=profile.city,
            )
            if max_eta_minutes is not None and eta > max_eta_minutes:
                continue
            safe_dishes.append((d, eta, dist_km))

        if not safe_dishes:
            continue

        # Keep top 12 safe dishes per restaurant to bound combinatorics cleanly
        pool = safe_dishes[:12]
        rest_dict = {
            "id": rest.id,
            "name": rest.name,
            "city": rest.city,
            "cuisine": rest.cuisine,
            "rating": float(rest.rating),
            "is_open": rest.is_open,
        }

        for r_size in range(1, min(max_items, len(pool)) + 1):
            for combo in itertools.combinations(pool, r_size):
                combinations_evaluated += 1
                if combinations_evaluated > MAX_COMBINATIONS_EVALUATED:
                    break
                total_inr = sum(item[0].price for item in combo)
                if total_inr > budget_inr:
                    continue

                avg_rating = sum(float(item[0].rating) for item in combo) / r_size
                max_eta = max(item[1] for item in combo)
                dist_km = combo[0][2]

                # Deterministic preference bonus (0..1)
                pref_hits: list[str] = []
                pref_score = 0.0
                if rest.cuisine.lower() in fav_cuisines:
                    pref_score += 0.4
                    pref_hits.append(f"Favorite cuisine: {rest.cuisine}")
                if rest.id in fav_rests:
                    pref_score += 0.3
                    pref_hits.append(f"Favorite restaurant: {rest.name}")
                if any(item[0].id in fav_dishes for item in combo):
                    pref_score += 0.3
                    pref_hits.append("Includes favorite dish")
                if target_spice is not None:
                    avg_spice = sum(item[0].spice_level for item in combo) / r_size
                    if abs(avg_spice - target_spice) <= 1.0:
                        pref_score += 0.2
                        pref_hits.append(f"Near preferred spice level ({target_spice}/5)")
                pref_score = min(1.0, pref_score)

                rating_norm = avg_rating / 5.0
                eff_norm = total_inr / budget_inr
                speed_norm = max(0.0, 1.0 - max(0, max_eta - 15) / 60.0)
                score = round(
                    100.0
                    * (
                        OPTIMIZER_WEIGHTS["rating"] * rating_norm
                        + OPTIMIZER_WEIGHTS["budget_efficiency"] * eff_norm
                        + OPTIMIZER_WEIGHTS["eta_speed"] * speed_norm
                        + OPTIMIZER_WEIGHTS["preference_match"] * pref_score
                    ),
                    2,
                )

                items_out = []
                for d, d_eta, _ in combo:
                    d_dict = {
                        "id": d.id,
                        "name": d.name,
                        "veg_type": d.veg_type,
                        "jain_friendly": d.jain_friendly,
                        "spice_level": d.spice_level,
                        "allergens": list(d.allergens or []),
                        "price": d.price,
                        "prep_minutes": d.prep_minutes,
                        "rating": float(d.rating),
                    }
                    items_out.append(
                        {
                            "dish_id": d.id,
                            "dish_name": d.name,
                            "quantity": 1,
                            "unit_price_inr": d.price,
                            "line_total_inr": d.price,
                            "veg_type": d.veg_type,
                            "jain_friendly": d.jain_friendly,
                            "spice_level": d.spice_level,
                            "allergens": list(d.allergens or []),
                            "rating": float(d.rating),
                            "eta_minutes": d_eta,
                            "explanation": build_dish_explanation(
                                dish=d_dict,
                                restaurant=rest_dict,
                                user_diet=profile.diet,
                                user_allergens=user_allergens,
                                budget_inr=budget_inr,
                                eta_minutes=d_eta,
                                max_eta_minutes=max_eta_minutes,
                                matched_preferences=pref_hits,
                            ),
                        }
                    )

                candidates.append(
                    {
                        "restaurant": rest_dict,
                        "items": items_out,
                        "total_inr": total_inr,
                        "remaining_budget_inr": budget_inr - total_inr,
                        "avg_rating": round(avg_rating, 2),
                        "estimated_eta_minutes": max_eta,
                        "distance_km": dist_km,
                        "score": score,
                        "matched_preferences": pref_hits,
                        "validation": {
                            "diet_ok": True,
                            "allergen_tags_clear": True,
                            "restaurant_open": True,
                            "within_budget": True,
                        },
                        "explanation_note": (
                            f"{r_size} dish(es) totaling ₹{total_inr} (₹{budget_inr - total_inr} left), "
                            f"avg {round(avg_rating, 2)}★, ~{max_eta} min ETA. "
                            "Scores reflect documented preference weights, not objective quality."
                        ),
                    }
                )
            if combinations_evaluated > MAX_COMBINATIONS_EVALUATED:
                break

    # Deterministic tie-breaking: score DESC, total ASC, restaurant ID ASC
    candidates.sort(key=lambda c: (-c["score"], c["total_inr"], c["restaurant"]["id"]))
    top = candidates[:limit]
    duration_ms = round((time.perf_counter() - start) * 1000, 2)

    return {
        "budget_inr": budget_inr,
        "max_items": max_items,
        "city": target_city,
        "results": top,
        "combinations_evaluated": min(combinations_evaluated, MAX_COMBINATIONS_EVALUATED),
        "restaurants_scanned": len(restaurants),
        "duration_ms": duration_ms,
        "weights": OPTIMIZER_WEIGHTS,
        "personalization_applied": bool(prefs["enabled"]),
        "message": (
            f"Found {len(top)} valid combination(s) within ₹{budget_inr}."
            if top
            else f"No safe open-restaurant combination fits within ₹{budget_inr} under your current rules."
        ),
        "missing_information": MISSING_CATALOG_DISCLOSURE,
    }
