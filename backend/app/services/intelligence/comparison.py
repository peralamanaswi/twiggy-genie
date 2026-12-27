"""Deterministic Intelligent Food Comparison & Ranking service.

Strictly separates:
1. Mandatory safety filtering (`is_open`, diet, Jain, allergens, budget).
   Unsafe/incompatible items are flagged `eligible=False` and NEVER ranked
   as valid recommendations even if cheaper or higher rated.
2. Documented, transparent weighted scoring (0..100). Clearly labeled as a
   preference-based score, not an objective fact.
"""

from __future__ import annotations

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

DISH_SCORE_WEIGHTS = {
    "rating": 0.35,
    "price_value": 0.30,
    "eta_speed": 0.20,
    "preference_match": 0.15,
}

RESTAURANT_SCORE_WEIGHTS = {
    "rating": 0.40,
    "eta_speed": 0.25,
    "price_band": 0.20,
    "preference_match": 0.15,
}


async def compare_dishes(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    dish_ids: list[str],
    budget_inr: int | None = None,
) -> dict[str, Any]:
    if not dish_ids or len(dish_ids) > 6:
        raise GuardrailError("invalid_comparison", "Provide between 1 and 6 dish IDs to compare.")

    profile = (
        await session.execute(select(Profile).where(Profile.user_id == user_id))
    ).scalar_one_or_none()
    if profile is None:
        raise NotFoundError("User profile not found.")

    prefs = await get_active_preferences(session, user_id)
    effective_budget = budget_inr if budget_inr is not None else profile.default_budget
    user_allergens = list(profile.allergens or [])

    rows = (
        await session.execute(
            select(Dish, Restaurant)
            .join(Restaurant, Restaurant.id == Dish.restaurant_id)
            .where(Dish.id.in_([d.strip().upper() for d in dish_ids]))
        )
    ).all()

    if not rows:
        raise NotFoundError("None of the specified dish IDs were found.")

    max_price = max(d.price for d, _ in rows)
    min_price = min(d.price for d, _ in rows)
    price_span = max(1, max_price - min_price)

    entries: list[dict[str, Any]] = []
    for d, rest in rows:
        eta, dist_km = calculate_delivery_eta(
            prep_minutes=d.prep_minutes,
            restaurant_lat=rest.lat,
            restaurant_lng=rest.lng,
            user_lat=profile.address_lat,
            user_lng=profile.address_lng,
            city=profile.city,
        )
        blockers: list[str] = []
        if not rest.is_open:
            blockers.append(f"Restaurant {rest.id} is closed")
        if not is_dish_diet_compatible(profile.diet, d.veg_type, d.jain_friendly):
            blockers.append(f"Incompatible with '{profile.diet}' diet ({d.veg_type})")
        conflicts = find_allergen_conflicts(user_allergens, list(d.allergens or []))
        if conflicts:
            blockers.append(f"Listed allergen conflict: {', '.join(conflicts)}")
        if effective_budget is not None and d.price > effective_budget:
            blockers.append(f"Exceeds budget ₹{effective_budget}")

        eligible = len(blockers) == 0

        pref_hits: list[str] = []
        pref_norm = 0.0
        if rest.cuisine.lower() in {c.lower() for c in prefs["favorite_cuisines"]}:
            pref_norm += 0.5
            pref_hits.append(f"Favorite cuisine: {rest.cuisine}")
        if prefs["preferred_spice_level"] is not None and abs(d.spice_level - prefs["preferred_spice_level"]) <= 1:
            pref_norm += 0.5
            pref_hits.append(f"Near preferred spice ({prefs['preferred_spice_level']}/5)")
        pref_norm = min(1.0, pref_norm)

        score: float | None = None
        if eligible:
            rating_norm = float(d.rating) / 5.0
            price_norm = 1.0 - ((d.price - min_price) / price_span) if max_price != min_price else 1.0
            speed_norm = max(0.0, 1.0 - max(0, eta - 15) / 60.0)
            score = round(
                100.0
                * (
                    DISH_SCORE_WEIGHTS["rating"] * rating_norm
                    + DISH_SCORE_WEIGHTS["price_value"] * price_norm
                    + DISH_SCORE_WEIGHTS["eta_speed"] * speed_norm
                    + DISH_SCORE_WEIGHTS["preference_match"] * pref_norm
                ),
                2,
            )

        d_dict = {
            "id": d.id,
            "name": d.name,
            "restaurant_id": rest.id,
            "restaurant_name": rest.name,
            "cuisine": rest.cuisine,
            "price": d.price,
            "rating": float(d.rating),
            "veg_type": d.veg_type,
            "jain_friendly": d.jain_friendly,
            "spice_level": d.spice_level,
            "allergens": list(d.allergens or []),
            "prep_minutes": d.prep_minutes,
            "eta_minutes": eta,
            "distance_km": dist_km,
            "restaurant_open": rest.is_open,
        }
        entries.append(
            {
                **d_dict,
                "eligible": eligible,
                "blockers": blockers,
                "labels": [],
                "score": score,
                "explanation": build_dish_explanation(
                    dish=d_dict,
                    restaurant={"id": rest.id, "name": rest.name, "is_open": rest.is_open},
                    user_diet=profile.diet,
                    user_allergens=user_allergens,
                    budget_inr=effective_budget,
                    eta_minutes=eta,
                    matched_preferences=pref_hits,
                    ranking_note="Subjective preference score based on documented weights." if eligible else "Excluded by mandatory safety/budget checks.",
                ),
            }
        )

    eligible_entries = [e for e in entries if e["eligible"]]
    if eligible_entries:
        cheapest_id = min(eligible_entries, key=lambda x: (x["price"], x["id"]))["id"]
        highest_id = max(eligible_entries, key=lambda x: (x["rating"], -x["price"]))["id"]
        fastest_id = min(eligible_entries, key=lambda x: (x["eta_minutes"], x["id"]))["id"]
        best_val_id = max(eligible_entries, key=lambda x: (x["score"] or 0.0, -x["price"]))["id"]
        for e in entries:
            if e["id"] == cheapest_id:
                e["labels"].append("Cheapest Compatible")
            if e["id"] == highest_id:
                e["labels"].append("Highest Rated")
            if e["id"] == fastest_id:
                e["labels"].append("Fastest ETA")
            if e["id"] == best_val_id:
                e["labels"].append("Best Value")

    entries.sort(key=lambda x: (not x["eligible"], -(x["score"] or -1.0), x["price"], x["id"]))
    return {
        "kind": "dishes",
        "weights": DISH_SCORE_WEIGHTS,
        "score_disclaimer": "Scores reflect documented preference weights, not objective quality.",
        "budget_inr": effective_budget,
        "items": entries,
        "missing_information": MISSING_CATALOG_DISCLOSURE,
    }


async def compare_restaurants(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    restaurant_ids: list[str],
) -> dict[str, Any]:
    if not restaurant_ids or len(restaurant_ids) > 6:
        raise GuardrailError("invalid_comparison", "Provide between 1 and 6 restaurant IDs to compare.")

    profile = (
        await session.execute(select(Profile).where(Profile.user_id == user_id))
    ).scalar_one_or_none()
    if profile is None:
        raise NotFoundError("User profile not found.")

    prefs = await get_active_preferences(session, user_id)
    fav_cuisines = {c.lower() for c in prefs["favorite_cuisines"]}

    rests = list(
        (
            await session.execute(
                select(Restaurant).where(Restaurant.id.in_([r.strip().upper() for r in restaurant_ids]))
            )
        )
        .scalars()
        .all()
    )
    if not rests:
        raise NotFoundError("None of the specified restaurant IDs were found.")

    prep_rows = (
        await session.execute(
            select(Dish.restaurant_id, func.min(Dish.prep_minutes), func.min(Dish.price))
            .where(Dish.restaurant_id.in_([r.id for r in rests]))
            .group_by(Dish.restaurant_id)
        )
    ).all()
    stats = {rid: (int(mp or 15), int(mpr or 0)) for rid, mp, mpr in prep_rows}

    entries: list[dict[str, Any]] = []
    for rest in rests:
        min_prep, min_price = stats.get(rest.id, (15, 0))
        eta, dist_km = calculate_delivery_eta(
            prep_minutes=min_prep,
            restaurant_lat=rest.lat,
            restaurant_lng=rest.lng,
            user_lat=profile.address_lat,
            user_lng=profile.address_lng,
            city=profile.city,
        )
        eligible = bool(rest.is_open)
        blockers = [] if eligible else [f"Restaurant {rest.id} is currently closed"]
        pref_norm = 1.0 if rest.cuisine.lower() in fav_cuisines else 0.0
        score = None
        if eligible:
            rating_norm = float(rest.rating) / 5.0
            speed_norm = max(0.0, 1.0 - max(0, eta - 15) / 60.0)
            band_norm = max(0.0, (5 - rest.price_band) / 4.0)
            score = round(
                100.0
                * (
                    RESTAURANT_SCORE_WEIGHTS["rating"] * rating_norm
                    + RESTAURANT_SCORE_WEIGHTS["eta_speed"] * speed_norm
                    + RESTAURANT_SCORE_WEIGHTS["price_band"] * band_norm
                    + RESTAURANT_SCORE_WEIGHTS["preference_match"] * pref_norm
                ),
                2,
            )

        entries.append(
            {
                "id": rest.id,
                "name": rest.name,
                "city": rest.city,
                "cuisine": rest.cuisine,
                "rating": float(rest.rating),
                "price_band": rest.price_band,
                "min_dish_price": min_price,
                "open_hours": rest.open_hours,
                "is_open": rest.is_open,
                "eta_minutes": eta,
                "distance_km": dist_km,
                "eligible": eligible,
                "blockers": blockers,
                "labels": [],
                "score": score,
                "matched_preferences": [f"Favorite cuisine: {rest.cuisine}"] if pref_norm else [],
            }
        )

    eligible_entries = [e for e in entries if e["eligible"]]
    if eligible_entries:
        best_val_id = max(eligible_entries, key=lambda x: x["score"] or 0.0)["id"]
        fastest_id = min(eligible_entries, key=lambda x: x["eta_minutes"])["id"]
        highest_id = max(eligible_entries, key=lambda x: x["rating"])["id"]
        for e in entries:
            if e["id"] == best_val_id:
                e["labels"].append("Best Value")
            if e["id"] == fastest_id:
                e["labels"].append("Fastest ETA")
            if e["id"] == highest_id:
                e["labels"].append("Highest Rated")

    entries.sort(key=lambda x: (not x["eligible"], -(x["score"] or -1.0), x["id"]))
    return {
        "kind": "restaurants",
        "weights": RESTAURANT_SCORE_WEIGHTS,
        "score_disclaimer": "Scores reflect documented preference weights, not objective quality. Untrusted descriptions excluded.",
        "items": entries,
        "missing_information": MISSING_CATALOG_DISCLOSURE,
    }
