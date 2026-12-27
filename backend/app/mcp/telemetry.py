"""Safe, credential-free structured telemetry for MCP tool executions.

Designed to power Phase 5's Agent Activity Dashboard and P1 observability
without ever recording raw JWTs, confirmation tokens, passwords, or PII.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from app.llm.telemetry import redact_secrets

logger = logging.getLogger("twiggy_genie.mcp")


class MCPToolTelemetry:
    """Records sanitized MCP tool-call execution events."""

    def __init__(self, max_events: int = 500) -> None:
        self._max_events = max_events
        self.events: list[dict[str, Any]] = []

    def record(
        self,
        *,
        tool_name: str,
        request_id: str,
        status: str,
        duration_ms: float,
        validation_outcome: str,
        error_category: str | None = None,
        retryable: bool = False,
        retry_or_recovery: str | None = None,
        detail: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "tool_name": tool_name,
            "request_id": request_id,
            "status": status,
            "duration_ms": round(duration_ms, 2),
            "validation_outcome": validation_outcome,
            "error_category": error_category,
            "retryable": retryable,
            "retry_or_recovery": retry_or_recovery,
        }
        if detail:
            payload["detail"] = redact_secrets(detail)

        self.events.append(payload)
        if len(self.events) > self._max_events:
            self.events = self.events[-self._max_events :]
        logger.info(json.dumps(payload, ensure_ascii=False))
        return payload

    def clear(self) -> None:
        self.events.clear()


mcp_telemetry = MCPToolTelemetry()
