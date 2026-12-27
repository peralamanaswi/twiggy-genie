"""Structured logging, cost estimation, and secret redaction for LLM calls."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from .base import TokenUsage

logger = logging.getLogger("twiggy_genie.llm")

# Approximate public list prices (USD per 1M tokens) for rough cost tracking.
# Replace or override as model pricing changes.
MODEL_PRICING_USD_PER_1M: dict[str, tuple[float, float]] = {
    "gemini-2.5-flash": (0.15, 0.60),
    "google/gemini-2.5-flash": (0.15, 0.60),
    "llama-3.3-70b-versatile": (0.59, 0.79),
    "llama-3.1-8b-instant": (0.05, 0.08),
    # Verified $0/token free tier from OpenRouter /api/v1/models (Dec 2026)
    "nvidia/nemotron-3.5-lightning:free": (0.0, 0.0),
    # Note: gemini-3.5-flash-lite, gemini-3.5-flash, openai/gpt-oss-120b, openai/gpt-oss-20b,
    # qwen/qwen3.8-27b intentionally omitted until official per-token billing rates are pinned.
}

_SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"gsk_[0-9A-Za-z_\-]{20,}"),
    re.compile(r"sk-or-[0-9A-Za-z_\-]{16,}"),
    re.compile(r"sk-[0-9A-Za-z_\-]{20,}"),
    re.compile(r"(?i)(bearer\s+)[0-9A-Za-z._\-]+"),
    re.compile(r"(?i)(api[_\-]?key[\"']?\s*[:=]\s*[\"']?)[^\"'\s&,}]+"),
]


def redact_secrets(text: str, extra_secrets: list[str] | None = None) -> str:
    """Remove likely API keys, bearer tokens, and explicit secrets from log strings."""
    cleaned = text
    for secret in extra_secrets or []:
        if secret and len(secret) >= 6:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    for pattern in _SECRET_PATTERNS:
        cleaned = pattern.sub(lambda m: f"{m.group(1)}[REDACTED]" if m.lastindex else "[REDACTED]", cleaned)
    return cleaned


def estimate_cost_usd(model: str, usage: TokenUsage) -> float | None:
    """Estimate request cost in USD when reliable pricing is known.

    Returns `None` (never `0.0`) when pricing data for the model is unavailable.
    """
    pricing = MODEL_PRICING_USD_PER_1M.get(model)
    if not pricing:
        return None
    input_rate, output_rate = pricing
    cost = (usage.prompt_tokens / 1_000_000) * input_rate + (
        usage.completion_tokens / 1_000_000
    ) * output_rate
    return round(cost, 6)


class LLMTelemetryLogger:
    """Emits clean structured JSON logs for provider routing decisions."""

    def __init__(self, extra_secrets: list[str] | None = None) -> None:
        self._extra_secrets = [s for s in (extra_secrets or []) if s]
        self.events: list[dict[str, Any]] = []

    def record(
        self,
        *,
        event: str,
        provider: str,
        model: str,
        request_id: str | None = None,
        fallback_reason: str | None = None,
        latency_ms: float = 0.0,
        usage: TokenUsage | None = None,
        estimated_cost_usd: float | None = None,
        detail: str | None = None,
    ) -> dict[str, Any]:
        usage = usage or TokenUsage()
        payload: dict[str, Any] = {
            "event": event,
            "request_id": request_id,
            "provider": provider,
            "model": model,
            "fallback_reason": fallback_reason,
            "latency_ms": round(latency_ms, 2),
            "prompt_tokens": usage.prompt_tokens,
            "completion_tokens": usage.completion_tokens,
            "total_tokens": usage.total_tokens,
            "estimated_cost_usd": estimated_cost_usd,
        }
        if detail:
            payload["detail"] = redact_secrets(detail, self._extra_secrets)

        self.events.append(payload)
        logger.info(json.dumps(payload, ensure_ascii=False))
        return payload
