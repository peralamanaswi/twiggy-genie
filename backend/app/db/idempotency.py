"""Persistent, transaction-safe idempotency backed by PostgreSQL.

How it guarantees at-most-once execution even under concurrent retries:
1. Compute a canonical SHA-256 `request_hash` from the payload.
2. Insert an `in_progress` row with `ON CONFLICT (user_id, operation, idempotency_key) DO NOTHING`.
3. Lock the row with `SELECT ... FOR UPDATE` inside the transaction.
   - If the row already exists and `request_hash` differs -> raise `IdempotencyConflictError`.
   - If the row is `completed` (and not expired) -> return `(cached_response, True)`.
   - If we own the lock / it was `failed` or expired -> run `action()`, save `completed` + response, commit!
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from .models import IdempotencyRecord


class IdempotencyConflictError(Exception):
    """Raised when an idempotency key is reused with a different request payload."""


@dataclass
class IdempotentResult:
    status_code: int
    body: dict[str, Any]
    replayed: bool


def hash_request_payload(payload: dict[str, Any]) -> str:
    """Return a deterministic SHA-256 hex digest of a request payload."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def execute_idempotent(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    operation: str,
    idempotency_key: str,
    request_payload: dict[str, Any],
    action: Callable[[AsyncSession], Awaitable[tuple[int, dict[str, Any]]]],
    ttl_hours: int = 24,
) -> IdempotentResult:
    """Run `action(session)` at most once per `(user_id, operation, idempotency_key)`.

    Caller should manage an enclosing transaction or let this commit atomically.
    """
    if not idempotency_key or len(idempotency_key) > 128:
        raise ValueError("idempotency_key must be 1..128 characters")

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(hours=ttl_hours)
    req_hash = hash_request_payload(request_payload)

    # Atomic claim — safe under concurrent retries.
    insert_stmt = (
        pg_insert(IdempotencyRecord)
        .values(
            id=uuid.uuid4(),
            user_id=user_id,
            operation=operation,
            idempotency_key=idempotency_key,
            request_hash=req_hash,
            status="in_progress",
            expires_at=expires_at,
        )
        .on_conflict_do_nothing(
            index_elements=["user_id", "operation", "idempotency_key"]
        )
    )
    await session.execute(insert_stmt)

    # Lock the winning row for the duration of this transaction.
    select_stmt = (
        select(IdempotencyRecord)
        .where(
            IdempotencyRecord.user_id == user_id,
            IdempotencyRecord.operation == operation,
            IdempotencyRecord.idempotency_key == idempotency_key,
        )
        .with_for_update()
    )
    record = (await session.execute(select_stmt)).scalar_one()

    is_expired = record.expires_at <= now
    if not is_expired and record.request_hash != req_hash:
        raise IdempotencyConflictError(
            "Idempotency key was already used with different request parameters."
        )

    if not is_expired and record.status == "completed" and record.response_body is not None:
        return IdempotentResult(
            status_code=record.response_status_code or 200,
            body=record.response_body,
            replayed=True,
        )

    # Either freshly inserted, previously failed, or expired — execute action.
    if is_expired:
        record.request_hash = req_hash
        record.expires_at = expires_at
        record.status = "in_progress"
        record.response_body = None
        record.response_status_code = None

    try:
        status_code, body = await action(session)
    except Exception:
        record.status = "failed"
        record.updated_at = datetime.now(timezone.utc)
        raise

    record.status = "completed"
    record.response_status_code = status_code
    record.response_body = body
    record.updated_at = datetime.now(timezone.utc)
    return IdempotentResult(status_code=status_code, body=body, replayed=False)
