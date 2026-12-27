"""Genie Recovery — bounded self-healing failure classifier & safe alternative finder.

Failure classes:
- `retryable_transient`: network/timeout/rate-limit/temporary DB error (safe read retries only)
- `recoverable_business_rule`: closed restaurant, allergen/diet mismatch, budget overrun, invalid ID
- `requires_user_approval`: expired/stale confirmation or material cart/restaurant switch
- `ambiguous_outcome`: uncertain order placement — NEVER blind-retry!
- `permanent`: invalid input / unauthorized / unsupported request

Never weakens diet, allergen, budget, or human-approval guardrails.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Dish, Profile, Restaurant
from app.services.catalog import search_restaurants
from app.services.intelligence.optimizer import optimize_budget_meals


def classify_failure(error_code: str) -> str:
    code = (error_code or "").lower()
    if code in ("ambiguous_outcome",):
        return "ambiguous_outcome"
    if code in (
        "tool_timeout",
        "mcp_transport_error",
        "database_error",
        "rate_limit",
        "timeout",
        "network",
        "unavailable",
    ):
        return "retryable_transient"
    if code in (
        "guardrail_restaurant_closed",
        "guardrail_diet_mismatch",
        "guardrail_allergen_conflict",
        "guardrail_budget_exceeded",
        "not_found",
    ):
        return "recoverable_business_rule"
    if code in (
        "guardrail_invalid_confirmation",
        "guardrail_missing_confirmation",
        "approval_expired",
        "approval_stale_cart",
        "high_value_approval_required",
        "human_approval_required",
        "multiple_restaurants",
    ):
        return "requires_user_approval"
    return "permanent"


async def suggest_safe_recovery(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    error_code: str,
    restaurant_id: str | None = None,
    budget_inr: int | None = None,
) -> dict[str, Any]:
    """Propose safe, constraint-preserving alternatives without modifying the cart."""
    category = classify_failure(error_code)
    profile = (
        await session.execute(select(Profile).where(Profile.user_id == user_id))
    ).scalar_one_or_none()
    if profile is None:
        return {"category": category, "error_code": error_code, "message": "User profile not found.", "alternatives": []}

    effective_budget = budget_inr if budget_inr is not None else profile.default_budget

    if error_code == "guardrail_restaurant_closed":
        cuisine = None
        city = profile.city
        if restaurant_id:
            closed_rest = await session.get(Restaurant, restaurant_id.strip())
            if closed_rest:
                cuisine = closed_rest.cuisine
                city = closed_rest.city
        alts = await search_restaurants(
            session,
            city=city,
            cuisine=cuisine,
            diet=profile.diet,
            exclude_allergens=list(profile.allergens or []),
            max_price=effective_budget,
            only_open=True,
            user_lat=profile.address_lat,
            user_lng=profile.address_lng,
            page=1,
            page_size=4,
        )
        # Broaden cuisine only if same-cuisine search returned nothing (keeps city/diet/allergens/budget!)
        if not alts.items and cuisine:
            alts = await search_restaurants(
                session,
                city=city,
                diet=profile.diet,
                exclude_allergens=list(profile.allergens or []),
                max_price=effective_budget,
                only_open=True,
                user_lat=profile.address_lat,
                user_lng=profile.address_lng,
                page=1,
                page_size=4,
            )
        return {
            "category": category,
            "error_code": error_code,
            "requires_user_approval": True,
            "message": (
                f"Restaurant {restaurant_id or ''} is currently closed. "
                "Here are open compatible alternatives preserving your diet, allergen, and budget rules. "
                "Please confirm if you'd like to switch."
            ),
            "alternatives": [r.model_dump(mode="json") for r in alts.items],
        }

    if error_code in ("guardrail_budget_exceeded", "guardrail_allergen_conflict", "guardrail_diet_mismatch"):
        opt = await optimize_budget_meals(
            session,
            user_id=user_id,
            budget_inr=effective_budget or 500,
            max_items=1,
            restaurant_id=restaurant_id,
            limit=4,
        )
        return {
            "category": category,
            "error_code": error_code,
            "requires_user_approval": True,
            "message": (
                "Your original safety and budget constraints were preserved. "
                "Here are compatible lower-cost or safe alternatives — nothing was changed in your cart."
            ),
            "alternatives": opt["results"],
        }

    if category == "requires_user_approval":
        return {
            "category": category,
            "error_code": error_code,
            "requires_user_approval": True,
            "message": (
                "A fresh order preview and explicit human confirmation are required before proceeding. "
                "No order has been placed."
            ),
            "alternatives": [],
        }

    if category == "ambiguous_outcome":
        return {
            "category": category,
            "error_code": error_code,
            "requires_user_approval": True,
            "message": (
                "Do NOT blindly retry this order placement. Check My Orders first or retry strictly "
                "with the exact same idempotency key."
            ),
            "alternatives": [],
        }

    # Generic not_found / transient fallback
    sample = (
        await session.execute(
            select(Restaurant)
            .where(Restaurant.is_open.is_(True), func.lower(Restaurant.city) == profile.city.lower())
            .order_by(Restaurant.rating.desc())
            .limit(3)
        )
    ).scalars().all()
    return {
        "category": category,
        "error_code": error_code,
        "requires_user_approval": False,
        "message": (
            "The requested item could not be completed. "
            "Your constraints and cart remain intact. Here are open options in your city."
        ),
        "alternatives": [
            {"id": r.id, "name": r.name, "cuisine": r.cuisine, "rating": float(r.rating), "city": r.city}
            for r in sample
        ],
    }
