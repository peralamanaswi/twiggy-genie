"""Trusted human-in-the-loop approval REST endpoints.

These endpoints are strictly for authenticated human actions (clicking Confirm /
Reject in the UI or direct REST confirmation). They are NEVER exposed as MCP
tools to the LLM.
"""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db_session
from app.security import AuthenticatedUser, get_current_user
from app.services.approvals import (
    approval_to_public_dict,
    create_cancel_order_approval,
    decide_approval,
    list_pending_approvals,
)

router = APIRouter(tags=["approvals"])


class ApprovalDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject"]
    confirm_high_value: bool = False


class CreateCancelApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: uuid.UUID
    reason: str | None = Field(default=None, max_length=300)


@router.get("/api/approvals/pending")
async def api_list_pending_approvals(
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    items = await list_pending_approvals(session, user_id=current_user.id)
    return {"approvals": items}


@router.post("/api/approvals/cancel-order")
async def api_create_cancel_approval(
    payload: CreateCancelApprovalRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    approval = await create_cancel_order_approval(
        session,
        user_id=current_user.id,
        conversation_id=None,
        order_id=payload.order_id,
        reason=payload.reason,
    )
    return {"approval": approval_to_public_dict(approval)}


@router.post("/api/approvals/{approval_id}/decide")
async def api_decide_approval(
    approval_id: uuid.UUID,
    payload: ApprovalDecisionRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    return await decide_approval(
        session,
        user_id=current_user.id,
        approval_id=approval_id,
        decision=payload.decision,
        confirm_high_value=payload.confirm_high_value,
    )
