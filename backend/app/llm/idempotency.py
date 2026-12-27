"""Idempotency helpers to prevent duplicate cart edits and duplicate orders.

Phase 1 provides a simple in-memory store suitable for unit tests and local
walkthroughs. Phase 2 will back the same interface with a Supabase PostgreSQL
`idempotency_keys` table using a UNIQUE constraint.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

T = TypeVar("T")

STATEFUL_ORDER_TOOLS: frozenset[str] = frozenset(
    {
        "add_to_cart",
        "update_cart_item",
        "remove_from_cart",
        "clear_cart",
        "place_order",
    }
)


def make_idempotency_key(
    *,
    session_id: str,
    turn_id: str,
    tool_name: str,
    arguments: dict[str, Any],
) -> str:
    """Create a deterministic key for a tool invocation within a conversation turn."""
    canonical_args = json.dumps(arguments, sort_keys=True, separators=(",", ":"))
    raw = f"{session_id}:{turn_id}:{tool_name}:{canonical_args}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


class IdempotencyStore:
    """Ensures a keyed state-changing action runs at most once."""

    def __init__(self) -> None:
        self._results: dict[str, Any] = {}
        self._lock = asyncio.Lock()

    async def run_once(self, key: str, action: Callable[[], Awaitable[T]]) -> tuple[T, bool]:
        """Execute `action` only if `key` has not succeeded before.

        Returns `(result, was_replayed)`.
        """
        async with self._lock:
            if key in self._results:
                return self._results[key], True
            result = await action()
            self._results[key] = result
            return result, False

    def has_key(self, key: str) -> bool:
        return key in self._results
