"""Genie Memory — user-controlled persistent personalization service.

Strictly separates:
1. Explicit user-approved preferences (`user_memories` table).
2. Observed order history (derived read-only from `orders` / `order_items`).
3. Suggested preferences requiring explicit user approval (never auto-saved).

Security guarantees:
- Never stores API keys, JWTs, bearer tokens, or confirmation tokens.
- Never overrides mandatory profile safety rules (`diet`, `allergens`, `default_budget`).
- Disabling personalization prevents memory from affecting recommendations.
- Clearing memory deletes ONLY `user_memories`, never `orders` history.
"""

from __future__ import annotations

import re
import uuid
from collections import Counter
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Dish, Order, OrderItem, Restaurant, UserMemory
from app.errors import GuardrailError

_CREDENTIAL_PATTERN = re.compile(
    r"(AIza[0-9A-Za-z_\-]{16,}|gsk_[0-9A-Za-z_\-]{16,}|sk-or-[0-9A-Za-z_\-]{12,}|sk-[0-9A-Za-z_\-]{16,}|Bearer\s+\S+)",
    re.IGNORECASE,
)

DELETABLE_FIELDS: frozenset[str] = frozenset(
    {
        "favorite_cuisines",
        "favorite_restaurant_ids",
        "favorite_dish_ids",
        "disliked_terms",
        "preferred_spice_level",
        "preferred_price_range",
        "typical_notes",
    }
)


def _clean_str_list(values: list[str] | None, *, max_items: int = 20, max_len: int = 60) -> list[str]:
    if not values:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for raw in values:
        val = raw.strip()
        if not val:
            continue
        if _CREDENTIAL_PATTERN.search(val):
            raise GuardrailError("invalid_memory_value", "Credentials or tokens cannot be stored in memory.")
        val = val[:max_len]
        key = val.lower()
        if key not in seen:
            seen.add(key)
            out.append(val)
        if len(out) >= max_items:
            break
    return out


async def _get_or_create_memory(session: AsyncSession, user_id: uuid.UUID) -> UserMemory:
    mem = (
        await session.execute(select(UserMemory).where(UserMemory.user_id == user_id))
    ).scalar_one_or_none()
    if mem is None:
        mem = UserMemory(user_id=user_id, personalization_enabled=True)
        session.add(mem)
        await session.flush()
    return mem


async def _compute_observed_and_suggested(
    session: AsyncSession, user_id: uuid.UUID, mem: UserMemory
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Derive observed history from simulated orders & suggest unapproved preferences."""
    orders = list(
        (
            await session.execute(
                select(Order).where(Order.user_id == user_id).order_by(Order.placed_at.desc()).limit(25)
            )
        )
        .scalars()
        .all()
    )
    if not orders:
        return {"order_count": 0, "top_cuisines": [], "top_restaurants": [], "recent_dishes": []}, []

    rest_counts = Counter(o.restaurant_id for o in orders)
    rest_rows = list(
        (await session.execute(select(Restaurant).where(Restaurant.id.in_(list(rest_counts.keys())))))
        .scalars()
        .all()
    )
    rest_map = {r.id: r for r in rest_rows}
    cuisine_counts = Counter(rest_map[o.restaurant_id].cuisine for o in orders if o.restaurant_id in rest_map)

    order_ids = [o.id for o in orders]
    items = list(
        (await session.execute(select(OrderItem).where(OrderItem.order_id.in_(order_ids))))
        .scalars()
        .all()
    )
    dish_counts = Counter(it.dish_id for it in items)
    dish_rows = list(
        (await session.execute(select(Dish).where(Dish.id.in_(list(dish_counts.keys())))))
        .scalars()
        .all()
    )
    dish_map = {d.id: d for d in dish_rows}

    observed = {
        "order_count": len(orders),
        "top_cuisines": [{"cuisine": c, "orders": n} for c, n in cuisine_counts.most_common(3)],
        "top_restaurants": [
            {"id": rid, "name": rest_map[rid].name if rid in rest_map else rid, "orders": n}
            for rid, n in rest_counts.most_common(3)
        ],
        "recent_dishes": [
            {"id": did, "name": dish_map[did].name if did in dish_map else did, "times_ordered": n}
            for did, n in dish_counts.most_common(5)
        ],
    }

    existing_cuisines = {c.lower() for c in (mem.favorite_cuisines or [])}
    suggestions: list[dict[str, Any]] = []
    for cuisine, count in cuisine_counts.most_common(3):
        if count >= 2 and cuisine.lower() not in existing_cuisines:
            suggestions.append(
                {
                    "field": "favorite_cuisines",
                    "value": cuisine,
                    "reason": f"Observed in {count} of your past simulated orders (requires your approval).",
                }
            )
    return observed, suggestions


def _memory_to_explicit_dict(mem: UserMemory) -> dict[str, Any]:
    return {
        "personalization_enabled": mem.personalization_enabled,
        "favorite_cuisines": list(mem.favorite_cuisines or []),
        "favorite_restaurant_ids": list(mem.favorite_restaurant_ids or []),
        "favorite_dish_ids": list(mem.favorite_dish_ids or []),
        "disliked_terms": list(mem.disliked_terms or []),
        "preferred_spice_level": mem.preferred_spice_level,
        "preferred_min_price": mem.preferred_min_price,
        "preferred_max_price": mem.preferred_max_price,
        "typical_notes": mem.typical_notes,
        "updated_at": mem.updated_at.isoformat() if mem.updated_at else None,
    }


async def get_memory(
    session: AsyncSession, user_id: uuid.UUID, *, _mem: UserMemory | None = None
) -> dict[str, Any]:
    if _mem is not None:
        mem = _mem
    else:
        mem = await _get_or_create_memory(session, user_id)
        await session.commit()
    observed, suggestions = await _compute_observed_and_suggested(session, user_id, mem)
    return {
        "explicit_preferences": _memory_to_explicit_dict(mem),
        "observed_order_history": observed,
        "suggested_preferences": suggestions,
        "safety_note": (
            "Memory stores preference hints only. It never stores credentials or overrides "
            "mandatory diet, allergen, budget, or order-confirmation rules."
        ),
    }


async def get_active_preferences(session: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    """Return active preferences ONLY when personalization is enabled."""
    mem = (
        await session.execute(select(UserMemory).where(UserMemory.user_id == user_id))
    ).scalar_one_or_none()
    if mem is None or not mem.personalization_enabled:
        return {
            "enabled": False,
            "favorite_cuisines": [],
            "favorite_restaurant_ids": [],
            "favorite_dish_ids": [],
            "disliked_terms": [],
            "preferred_spice_level": None,
            "preferred_min_price": None,
            "preferred_max_price": None,
            "typical_notes": None,
        }
    return {"enabled": True, **_memory_to_explicit_dict(mem)}


async def update_memory(
    session: AsyncSession,
    user_id: uuid.UUID,
    updates: dict[str, Any],
) -> dict[str, Any]:
    mem = await _get_or_create_memory(session, user_id)

    if "personalization_enabled" in updates and updates["personalization_enabled"] is not None:
        mem.personalization_enabled = bool(updates["personalization_enabled"])
    if "favorite_cuisines" in updates and updates["favorite_cuisines"] is not None:
        mem.favorite_cuisines = _clean_str_list(updates["favorite_cuisines"])
    if "favorite_restaurant_ids" in updates and updates["favorite_restaurant_ids"] is not None:
        mem.favorite_restaurant_ids = _clean_str_list(updates["favorite_restaurant_ids"], max_len=16)
    if "favorite_dish_ids" in updates and updates["favorite_dish_ids"] is not None:
        mem.favorite_dish_ids = _clean_str_list(updates["favorite_dish_ids"], max_len=16)
    if "disliked_terms" in updates and updates["disliked_terms"] is not None:
        mem.disliked_terms = _clean_str_list(updates["disliked_terms"])
    if "preferred_spice_level" in updates:
        sp = updates["preferred_spice_level"]
        if sp is not None and not (0 <= int(sp) <= 5):
            raise GuardrailError("invalid_spice", "preferred_spice_level must be between 0 and 5.")
        mem.preferred_spice_level = int(sp) if sp is not None else None
    if "preferred_min_price" in updates:
        val = updates["preferred_min_price"]
        if val is not None and int(val) <= 0:
            raise GuardrailError("invalid_price", "preferred_min_price must be positive.")
        mem.preferred_min_price = int(val) if val is not None else None
    if "preferred_max_price" in updates:
        val = updates["preferred_max_price"]
        if val is not None and int(val) <= 0:
            raise GuardrailError("invalid_price", "preferred_max_price must be positive.")
        mem.preferred_max_price = int(val) if val is not None else None
    if mem.preferred_min_price and mem.preferred_max_price and mem.preferred_min_price > mem.preferred_max_price:
        raise GuardrailError("invalid_price_range", "Minimum price cannot exceed maximum price.")
    if "typical_notes" in updates:
        note = updates["typical_notes"]
        if note is not None:
            if _CREDENTIAL_PATTERN.search(str(note)):
                raise GuardrailError("invalid_memory_value", "Credentials or tokens cannot be stored in memory.")
            mem.typical_notes = str(note).strip()[:300] or None
        else:
            mem.typical_notes = None

    await session.commit()
    await session.refresh(mem, attribute_names=["updated_at"])
    return await get_memory(session, user_id, _mem=mem)


async def delete_memory_field(session: AsyncSession, user_id: uuid.UUID, field_name: str) -> dict[str, Any]:
    if field_name not in DELETABLE_FIELDS:
        raise GuardrailError("invalid_field", f"Unknown memory field '{field_name}'.")
    mem = await _get_or_create_memory(session, user_id)
    if field_name == "favorite_cuisines":
        mem.favorite_cuisines = []
    elif field_name == "favorite_restaurant_ids":
        mem.favorite_restaurant_ids = []
    elif field_name == "favorite_dish_ids":
        mem.favorite_dish_ids = []
    elif field_name == "disliked_terms":
        mem.disliked_terms = []
    elif field_name == "preferred_spice_level":
        mem.preferred_spice_level = None
    elif field_name == "preferred_price_range":
        mem.preferred_min_price = None
        mem.preferred_max_price = None
    elif field_name == "typical_notes":
        mem.typical_notes = None
    await session.commit()
    await session.refresh(mem, attribute_names=["updated_at"])
    return await get_memory(session, user_id, _mem=mem)


async def clear_memory(session: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    """Delete ONLY personalization memory; simulated order history stays intact."""
    await session.execute(delete(UserMemory).where(UserMemory.user_id == user_id))
    await session.commit()
    return await get_memory(session, user_id)
