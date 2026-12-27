"""Authenticated REST endpoints for Genie AI Connect (Demo / Default / BYOK).

Security guarantees:
- All endpoints require a valid Bearer JWT.
- User-provided keys are NEVER stored in PostgreSQL, `.env`, logs, or responses.
- `POST /api/ai/connect` is rate-limited (`10/min` per user) and requires explicit
  `consent_test_request=True` before making a minimal official provider test call.
- Arbitrary base URLs are rejected (`extra="forbid"`) to prevent SSRF.
"""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import AgentActivityEvent
from app.db.session import get_db_session
from app.errors import CommerceError, GuardrailError
from app.llm import user_ai_store, validate_provider_credential
from app.llm.byok import PROVIDER_CATALOG
from app.security import AuthenticatedUser, SlidingWindowRateLimiter, get_current_user

router = APIRouter(tags=["ai-connect"])

_byok_rate_limiter = SlidingWindowRateLimiter(max_requests=10, window_seconds=60)


class SetModeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["demo", "default", "byok"]


class ConnectProviderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Literal["gemini", "groq", "openrouter"]
    model: str = Field(..., min_length=2, max_length=120)
    api_key: str = Field(..., min_length=10, max_length=512)
    consent_test_request: bool = False


class DisconnectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Literal["gemini", "groq", "openrouter"] | None = None


async def _record_ai_event(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    stage: str,
    event_type: str,
    payload: dict,
) -> None:
    """Persist safe provider lifecycle events (never includes raw API keys)."""
    ev = AgentActivityEvent(
        id=uuid.uuid4(),
        user_id=user_id,
        conversation_id=None,
        request_id=uuid.uuid4().hex[:12],
        stage=stage,
        event_type=event_type,
        payload_json=payload,
    )
    session.add(ev)
    await session.commit()


@router.get("/api/ai/status")
async def api_ai_status(
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    """Return user's active mode, provider statuses, and models (never exposes keys)."""
    return user_ai_store.get_public_status(current_user.id, get_settings())


@router.post("/api/ai/mode")
async def api_set_ai_mode(
    payload: SetModeRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    settings = get_settings()
    try:
        effective = user_ai_store.set_mode(current_user.id, payload.mode, settings)
    except ValueError as exc:
        raise GuardrailError("byok_not_connected", str(exc), status_code=409) from exc

    stage_label = {
        "demo": "Demo Mode activated",
        "default": "Default AI Mode activated",
        "byok": "BYOK Mode activated",
    }[effective]
    await _record_ai_event(
        session,
        user_id=current_user.id,
        stage=stage_label,
        event_type="mode_changed",
        payload={"mode": effective},
    )
    return user_ai_store.get_public_status(current_user.id, settings)


@router.post("/api/ai/connect")
async def api_connect_provider(
    payload: ConnectProviderRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    """Validate a user-supplied key against the official endpoint & activate BYOK on success."""
    _byok_rate_limiter.check(f"byok:{current_user.id}")

    if not payload.consent_test_request:
        raise GuardrailError(
            "consent_required",
            "Please confirm consent to send one minimal validation request to the selected provider.",
            status_code=400,
        )

    if payload.provider not in PROVIDER_CATALOG:
        raise GuardrailError("unsupported_provider", "Unsupported provider.", status_code=400)

    settings = get_settings()
    await _record_ai_event(
        session,
        user_id=current_user.id,
        stage="Provider connection test started",
        event_type="provider_test_started",
        payload={"provider": payload.provider, "model": payload.model},
    )

    result = await validate_provider_credential(
        provider_name=payload.provider,
        api_key=payload.api_key,
        model=payload.model,
        timeout_seconds=15.0,
    )

    if not result["ok"]:
        user_ai_store.record_failure(
            current_user.id,
            payload.provider,
            result["status"],
            result["message"],
        )
        await _record_ai_event(
            session,
            user_id=current_user.id,
            stage="Provider connection test failed",
            event_type="provider_test_failed",
            payload={
                "provider": payload.provider,
                "model": payload.model,
                "status": result["status"],
                "duration_ms": result.get("latency_ms"),
            },
        )
        raise CommerceError(
            result["message"],
            code=f"provider_{result['status']}",
            status_code=400 if result["status"] == "invalid_credentials" else 503,
            details={"provider": payload.provider, "status": result["status"]},
        )

    meta = user_ai_store.save_verified_credential(
        user_id=current_user.id,
        provider=payload.provider,
        model=result.get("model") or payload.model,
        api_key=payload.api_key,
        ttl_minutes=settings.byok_credential_ttl_minutes,
        tool_calling_supported=bool(result.get("tool_calling_supported", True)),
    )
    await _record_ai_event(
        session,
        user_id=current_user.id,
        stage="Provider connection test succeeded",
        event_type="provider_test_succeeded",
        payload={
            "provider": payload.provider,
            "model": meta["model"],
            "duration_ms": result.get("latency_ms"),
            "tool_calling_supported": meta["tool_calling_supported"],
        },
    )
    await _record_ai_event(
        session,
        user_id=current_user.id,
        stage="BYOK Mode activated",
        event_type="mode_changed",
        payload={"mode": "byok", "provider": payload.provider, "model": meta["model"]},
    )
    return {
        "connection": {
            "ok": True,
            "message": result["message"],
            "latency_ms": result.get("latency_ms"),
            **meta,
        },
        "state": user_ai_store.get_public_status(current_user.id, settings),
    }


@router.post("/api/ai/disconnect")
async def api_disconnect_provider(
    payload: DisconnectRequest | None = None,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    """Remove ephemeral BYOK credentials immediately for the current user."""
    provider = payload.provider if payload else None
    settings = get_settings()
    user_ai_store.disconnect(current_user.id, provider=provider, settings=settings)
    await _record_ai_event(
        session,
        user_id=current_user.id,
        stage="Provider disconnected",
        event_type="provider_disconnected",
        payload={"provider": provider or "all"},
    )
    return user_ai_store.get_public_status(current_user.id, settings)
