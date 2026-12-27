"""Streaming chat (SSE), conversation management, and user-scoped activity API."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.orchestrator import run_genie_turn
from app.db.models import AgentActivityEvent, Conversation, ConversationMessage
from app.db.session import get_db_session
from app.errors import AuthenticationError, NotFoundError
from app.security import AuthenticatedUser, get_current_user

router = APIRouter(tags=["chat"])


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(..., min_length=1, max_length=2000)
    conversation_id: uuid.UUID | None = None


class CreateConversationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(default="New conversation", min_length=1, max_length=200)


@router.post("/api/chat")
async def api_chat_stream(
    payload: ChatRequest,
    authorization: str | None = Header(default=None),
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> StreamingResponse:
    if not authorization:
        raise AuthenticationError("Missing Authorization header.")
    bearer_token = authorization.split(" ", 1)[1].strip()

    return StreamingResponse(
        run_genie_turn(
            user_id=current_user.id,
            bearer_token=bearer_token,
            user_message=payload.message,
            conversation_id=payload.conversation_id,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/api/conversations")
async def api_list_conversations(
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    rows = list(
        (
            await session.execute(
                select(Conversation)
                .where(Conversation.user_id == current_user.id)
                .order_by(Conversation.updated_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .all()
    )
    return {
        "conversations": [
            {
                "id": str(c.id),
                "title": c.title,
                "created_at": c.created_at.isoformat(),
                "updated_at": c.updated_at.isoformat(),
            }
            for c in rows
        ]
    }


@router.post("/api/conversations", status_code=status.HTTP_201_CREATED)
async def api_create_conversation(
    payload: CreateConversationRequest | None = None,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    conv = Conversation(
        id=uuid.uuid4(),
        user_id=current_user.id,
        title=(payload.title if payload else "New conversation"),
        state_json={},
    )
    session.add(conv)
    await session.commit()
    return {
        "id": str(conv.id),
        "title": conv.title,
        "created_at": conv.created_at.isoformat(),
        "updated_at": conv.updated_at.isoformat(),
    }


@router.get("/api/conversations/{conversation_id}")
async def api_get_conversation(
    conversation_id: uuid.UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    conv = (
        await session.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if conv is None:
        raise NotFoundError("Conversation not found.")

    msgs = list(
        (
            await session.execute(
                select(ConversationMessage)
                .where(
                    ConversationMessage.conversation_id == conv.id,
                    ConversationMessage.user_id == current_user.id,
                )
                .order_by(ConversationMessage.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    return {
        "id": str(conv.id),
        "title": conv.title,
        "messages": [
            {
                "id": str(m.id),
                "role": m.role,
                "content": m.content,
                "cards": m.cards_json or [],
                "provider": m.provider,
                "model": m.model,
                "created_at": m.created_at.isoformat(),
            }
            for m in msgs
        ],
    }


@router.delete("/api/conversations/{conversation_id}")
async def api_delete_conversation(
    conversation_id: uuid.UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    conv = (
        await session.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if conv is None:
        raise NotFoundError("Conversation not found.")
    await session.execute(
        delete(Conversation).where(
            Conversation.id == conv.id, Conversation.user_id == current_user.id
        )
    )
    await session.commit()
    return {"deleted": True, "id": str(conversation_id)}


@router.get("/api/activity")
async def api_list_activity(
    conversation_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    conditions = [AgentActivityEvent.user_id == current_user.id]
    if conversation_id is not None:
        conditions.append(AgentActivityEvent.conversation_id == conversation_id)

    rows = list(
        (
            await session.execute(
                select(AgentActivityEvent)
                .where(*conditions)
                .order_by(AgentActivityEvent.created_at.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return {
        "events": [
            {
                "id": str(ev.id),
                "conversation_id": str(ev.conversation_id) if ev.conversation_id else None,
                "request_id": ev.request_id,
                "stage": ev.stage,
                "event_type": ev.event_type,
                "payload": ev.payload_json,
                "created_at": ev.created_at.isoformat(),
            }
            for ev in rows
        ]
    }
