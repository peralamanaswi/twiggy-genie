"""Typed Server-Sent Events (SSE) contract shared between backend and frontend."""

from __future__ import annotations

import json
from typing import Any, Literal

EventType = Literal[
    "message_start",
    "message_delta",
    "tool_start",
    "tool_result",
    "validation_result",
    "provider_fallback",
    "cart_updated",
    "order_preview",
    "approval_required",
    "order_placed",
    "order_status",
    "error",
    "message_end",
]


def format_sse(event_type: EventType, data: dict[str, Any]) -> str:
    """Format a typed SSE frame with JSON-encoded payload."""
    encoded = json.dumps(data, ensure_ascii=False, default=str)
    return f"event: {event_type}\ndata: {encoded}\n\n"
