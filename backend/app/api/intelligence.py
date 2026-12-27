"""Authenticated REST endpoints for Phase 6 P1 intelligence services.

All endpoints enforce strict per-user ownership and log sanitized events to
`agent_activity_events` (zero credentials, JWTs, or confirmation tokens).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AgentActivityEvent
from app.db.session import get_db_session
from app.security import AuthenticatedUser, get_current_user
from app.services.intelligence.comparison import compare_dishes, compare_restaurants
from app.services.intelligence.memory import (
    clear_memory,
    delete_memory_field,
    get_memory,
    update_memory,
)
from app.services.intelligence.optimizer import optimize_budget_meals
from app.services.intelligence.recovery import suggest_safe_recovery

router = APIRouter(tags=["intelligence"])


class MemoryUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    personalization_enabled: bool | None = None
    favorite_cuisines: list[str] | None = Field(default=None, max_length=20)
    favorite_restaurant_ids: list[str] | None = Field(default=None, max_length=20)
    favorite_dish_ids: list[str] | None = Field(default=None, max_length=20)
    disliked_terms: list[str] | None = Field(default=None, max_length=20)
    preferred_spice_level: int | None = Field(default=None, ge=0, le=5)
    preferred_min_price: int | None = Field(default=None, gt=0)
    preferred_max_price: int | None = Field(default=None, gt=0)
    typical_notes: str | None = Field(default=None, max_length=300)


class BudgetOptimizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budget_inr: int = Field(..., gt=0, le=50000)
    max_items: int = Field(default=2, ge=1, le=3)
    city: str | None = Field(default=None, max_length=80)
    cuisine: str | None = Field(default=None, max_length=80)
    restaurant_id: str | None = Field(default=None, max_length=16)
    max_eta_minutes: int | None = Field(default=None, gt=0, le=180)
    preferred_spice_level: int | None = Field(default=None, ge=0, le=5)
    limit: int = Field(default=5, ge=1, le=10)


class CompareDishesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_ids: list[str] = Field(..., min_length=1, max_length=6)
    budget_inr: int | None = Field(default=None, gt=0, le=50000)


class CompareRestaurantsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    restaurant_ids: list[str] = Field(..., min_length=1, max_length=6)


class RecoverySuggestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    error_code: str = Field(..., min_length=2, max_length=80)
    restaurant_id: str | None = Field(default=None, max_length=16)
    budget_inr: int | None = Field(default=None, gt=0, le=50000)


async def _log(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    stage: str,
    event_type: str,
    payload: dict,
) -> None:
    session.add(
        AgentActivityEvent(
            id=uuid.uuid4(),
            user_id=user_id,
            conversation_id=None,
            request_id=uuid.uuid4().hex[:12],
            stage=stage,
            event_type=event_type,
            payload_json=payload,
        )
    )
    await session.commit()


# ---------------------------------------------------------------------------
# Genie Memory
# ---------------------------------------------------------------------------


@router.get("/api/memory")
async def api_get_memory(
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    data = await get_memory(session, current_user.id)
    await _log(
        session,
        user_id=current_user.id,
        stage="Memory retrieved",
        event_type="memory_read",
        payload={"personalization_enabled": data["explicit_preferences"]["personalization_enabled"]},
    )
    return data


@router.patch("/api/memory")
async def api_update_memory(
    payload: MemoryUpdateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    updates = {k: getattr(payload, k) for k in payload.model_fields_set}
    data = await update_memory(session, current_user.id, updates)
    ev_type = (
        "personalization_disabled"
        if updates.get("personalization_enabled") is False
        else "preference_updated"
    )
    await _log(
        session,
        user_id=current_user.id,
        stage="Personalization disabled" if ev_type == "personalization_disabled" else "Preference saved",
        event_type=ev_type,
        payload={"fields": sorted(updates.keys())},
    )
    return data


@router.delete("/api/memory/{field_name}")
async def api_delete_memory_field(
    field_name: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    data = await delete_memory_field(session, current_user.id, field_name)
    await _log(
        session,
        user_id=current_user.id,
        stage="Preference deleted",
        event_type="preference_deleted",
        payload={"field": field_name},
    )
    return data


@router.delete("/api/memory")
async def api_clear_memory(
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    data = await clear_memory(session, current_user.id)
    await _log(
        session,
        user_id=current_user.id,
        stage="Preference deleted",
        event_type="memory_cleared",
        payload={"order_history_retained": True},
    )
    return data


# ---------------------------------------------------------------------------
# AI Budget Optimizer
# ---------------------------------------------------------------------------


@router.post("/api/optimizer/budget")
async def api_optimize_budget(
    payload: BudgetOptimizeRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    await _log(
        session,
        user_id=current_user.id,
        stage="Budget optimization started",
        event_type="budget_optimization_started",
        payload={"budget_inr": payload.budget_inr, "max_items": payload.max_items},
    )
    result = await optimize_budget_meals(
        session,
        user_id=current_user.id,
        budget_inr=payload.budget_inr,
        max_items=payload.max_items,
        city=payload.city,
        cuisine=payload.cuisine,
        restaurant_id=payload.restaurant_id,
        max_eta_minutes=payload.max_eta_minutes,
        preferred_spice_level=payload.preferred_spice_level,
        limit=payload.limit,
    )
    await _log(
        session,
        user_id=current_user.id,
        stage="Budget optimization completed",
        event_type="budget_optimization_completed",
        payload={
            "budget_inr": payload.budget_inr,
            "combinations_evaluated": result["combinations_evaluated"],
            "results_count": len(result["results"]),
            "duration_ms": result["duration_ms"],
        },
    )
    return result


# ---------------------------------------------------------------------------
# Intelligent Food Comparison
# ---------------------------------------------------------------------------


@router.post("/api/compare/dishes")
async def api_compare_dishes(
    payload: CompareDishesRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    result = await compare_dishes(
        session,
        user_id=current_user.id,
        dish_ids=payload.dish_ids,
        budget_inr=payload.budget_inr,
    )
    await _log(
        session,
        user_id=current_user.id,
        stage="Comparison completed",
        event_type="comparison_completed",
        payload={"kind": "dishes", "count": len(result["items"])},
    )
    return result


@router.post("/api/compare/restaurants")
async def api_compare_restaurants(
    payload: CompareRestaurantsRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    result = await compare_restaurants(
        session,
        user_id=current_user.id,
        restaurant_ids=payload.restaurant_ids,
    )
    await _log(
        session,
        user_id=current_user.id,
        stage="Comparison completed",
        event_type="comparison_completed",
        payload={"kind": "restaurants", "count": len(result["items"])},
    )
    return result


# ---------------------------------------------------------------------------
# Genie Recovery (Self-Healing Order Agent)
# ---------------------------------------------------------------------------


@router.post("/api/recovery/suggest")
async def api_recovery_suggest(
    payload: RecoverySuggestRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    await _log(
        session,
        user_id=current_user.id,
        stage="Recovery initiated",
        event_type="recovery_initiated",
        payload={"error_code": payload.error_code},
    )
    result = await suggest_safe_recovery(
        session,
        user_id=current_user.id,
        error_code=payload.error_code,
        restaurant_id=payload.restaurant_id,
        budget_inr=payload.budget_inr,
    )
    await _log(
        session,
        user_id=current_user.id,
        stage="Alternative identified" if result["alternatives"] else "Recovery completed",
        event_type="alternative_identified" if result["alternatives"] else "recovery_completed",
        payload={
            "category": result["category"],
            "alternatives_count": len(result["alternatives"]),
        },
    )
    return result


# ---------------------------------------------------------------------------
# Real per-user Activity Metrics (never fabricated; None when unavailable)
# ---------------------------------------------------------------------------


@router.get("/api/activity/metrics")
async def api_activity_metrics(
    conversation_id: uuid.UUID | None = Query(default=None),
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    conds = [AgentActivityEvent.user_id == current_user.id]
    if conversation_id is not None:
        conds.append(AgentActivityEvent.conversation_id == conversation_id)

    events = list(
        (await session.execute(select(AgentActivityEvent).where(*conds))).scalars().all()
    )
    tool_durations: list[float] = []
    opt_durations: list[float] = []
    counts = {
        "total_events": len(events),
        "tool_executions": 0,
        "guardrail_rejections": 0,
        "recovery_attempts": 0,
        "recoveries_with_alternatives": 0,
        "budget_optimizations": 0,
        "comparisons": 0,
        "memory_reads": 0,
        "provider_fallbacks": 0,
        "approvals_requested": 0,
    }
    for ev in events:
        p = ev.payload_json or {}
        if ev.event_type == "tool_result":
            counts["tool_executions"] += 1
            if isinstance(p.get("duration_ms"), (int, float)):
                tool_durations.append(float(p["duration_ms"]))
        elif ev.event_type == "validation_result" and p.get("passed") is False:
            counts["guardrail_rejections"] += 1
        elif ev.event_type == "recovery_initiated":
            counts["recovery_attempts"] += 1
        elif ev.event_type == "alternative_identified":
            counts["recoveries_with_alternatives"] += 1
        elif ev.event_type == "budget_optimization_completed":
            counts["budget_optimizations"] += 1
            if isinstance(p.get("duration_ms"), (int, float)):
                opt_durations.append(float(p["duration_ms"]))
        elif ev.event_type == "comparison_completed":
            counts["comparisons"] += 1
        elif ev.event_type == "memory_read":
            counts["memory_reads"] += 1
        elif ev.event_type == "provider_fallback":
            counts["provider_fallbacks"] += 1
        elif ev.event_type == "approval_required":
            counts["approvals_requested"] += 1

    return {
        **counts,
        "avg_tool_duration_ms": (
            round(sum(tool_durations) / len(tool_durations), 2) if tool_durations else None
        ),
        "avg_optimization_duration_ms": (
            round(sum(opt_durations) / len(opt_durations), 2) if opt_durations else None
        ),
    }
