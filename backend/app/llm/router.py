"""Automatic multi-provider fallback router with strict guardrail enforcement.

Key guarantees:
1. Tries providers in configured order: Gemini -> Groq -> OpenRouter.
2. Switches ONLY on retryable provider failures (rate limit, timeout, network,
   unavailable, unconfigured).
3. NEVER switches providers on a GuardrailRejectionError (allergy, diet, budget,
   or order confirmation check).
4. Passes the exact same conversation history, tool results, and MCP tool
   definitions to every fallback provider.
5. Attaches deterministic idempotency keys to stateful tool calls (cart edits
   and order placement) so retries never duplicate mutations.
6. If every provider fails, raises AllProvidersFailedError with a friendly
   message without placing an order.
"""

from __future__ import annotations

import copy
import time
import uuid
from collections.abc import AsyncIterator, Callable

from .base import (
    AllProvidersFailedError,
    GuardrailRejectionError,
    LLMProvider,
    LLMResponse,
    Message,
    RetryableProviderError,
    StreamEvent,
    ToolCall,
    ToolDef,
)
from .idempotency import STATEFUL_ORDER_TOOLS, make_idempotency_key
from .telemetry import LLMTelemetryLogger

GuardrailCheck = Callable[[list[Message]], None]


class FallbackLLMRouter:
    """Routes LLM calls across ordered providers with safe automatic fallback."""

    def __init__(
        self,
        providers: list[LLMProvider],
        telemetry: LLMTelemetryLogger | None = None,
    ) -> None:
        if not providers:
            raise ValueError("FallbackLLMRouter requires at least one LLMProvider")
        self.providers = providers
        self.telemetry = telemetry or LLMTelemetryLogger()

    def _attach_idempotency_keys(
        self, tool_calls: list[ToolCall], session_id: str, turn_id: str
    ) -> None:
        for tc in tool_calls:
            if tc.name in STATEFUL_ORDER_TOOLS and not tc.idempotency_key:
                tc.idempotency_key = make_idempotency_key(
                    session_id=session_id,
                    turn_id=turn_id,
                    tool_name=tc.name,
                    arguments=tc.arguments,
                )

    async def generate(
        self,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        temperature: float = 0.2,
        *,
        session_id: str = "default",
        turn_id: str | None = None,
        request_id: str | None = None,
        pre_check: GuardrailCheck | None = None,
        post_check: Callable[[LLMResponse], None] | None = None,
    ) -> LLMResponse:
        request_id = request_id or uuid.uuid4().hex[:12]
        turn_id = turn_id or request_id

        # Run backend policy checks BEFORE contacting any provider.
        if pre_check is not None:
            try:
                pre_check(messages)
            except GuardrailRejectionError as exc:
                self.telemetry.record(
                    event="guardrail_blocked",
                    provider="backend_guardrail",
                    model="n/a",
                    request_id=request_id,
                    fallback_reason=None,
                    detail=f"{exc.rule}: {exc}",
                )
                raise

        attempts: list[dict[str, str]] = []
        # Snapshot canonical history so provider adapters can never mutate it.
        history_snapshot = copy.deepcopy(messages)

        for provider in self.providers:
            attempt_start = time.perf_counter()
            try:
                response = await provider.generate(
                    copy.deepcopy(history_snapshot),
                    tools=tools,
                    temperature=temperature,
                )
                self._attach_idempotency_keys(response.tool_calls, session_id, turn_id)

                # Backend post-check: if a safety check rejects the output, STOP immediately.
                if post_check is not None:
                    post_check(response)

                self.telemetry.record(
                    event="success",
                    provider=response.provider,
                    model=response.model,
                    request_id=request_id,
                    fallback_reason=attempts[-1]["reason"] if attempts else None,
                    latency_ms=response.latency_ms,
                    usage=response.usage,
                    estimated_cost_usd=response.estimated_cost_usd,
                )
                return response

            except GuardrailRejectionError as exc:
                # CRITICAL: Never try another provider to bypass a rejected safety check.
                self.telemetry.record(
                    event="guardrail_blocked",
                    provider=provider.name,
                    model=provider.model,
                    request_id=request_id,
                    latency_ms=(time.perf_counter() - attempt_start) * 1000,
                    detail=f"{exc.rule}: {exc}",
                )
                raise

            except RetryableProviderError as exc:
                latency_ms = (time.perf_counter() - attempt_start) * 1000
                attempts.append({"provider": provider.name, "reason": exc.reason})
                self.telemetry.record(
                    event="fallback",
                    provider=provider.name,
                    model=provider.model,
                    request_id=request_id,
                    fallback_reason=exc.reason,
                    latency_ms=latency_ms,
                    detail=str(exc),
                )

        self.telemetry.record(
            event="all_failed",
            provider="none",
            model="none",
            request_id=request_id,
            fallback_reason="all_providers_failed",
            detail=f"Exhausted providers: {attempts}",
        )
        raise AllProvidersFailedError(attempts=attempts)

    async def stream(
        self,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        temperature: float = 0.2,
        *,
        session_id: str = "default",
        turn_id: str | None = None,
        request_id: str | None = None,
        pre_check: GuardrailCheck | None = None,
    ) -> AsyncIterator[StreamEvent]:
        request_id = request_id or uuid.uuid4().hex[:12]
        turn_id = turn_id or request_id

        if pre_check is not None:
            try:
                pre_check(messages)
            except GuardrailRejectionError as exc:
                self.telemetry.record(
                    event="guardrail_blocked",
                    provider="backend_guardrail",
                    model="n/a",
                    request_id=request_id,
                    detail=f"{exc.rule}: {exc}",
                )
                raise

        attempts: list[dict[str, str]] = []
        history_snapshot = copy.deepcopy(messages)

        for provider in self.providers:
            attempt_start = time.perf_counter()
            emitted_any = False
            try:
                async for event in provider.stream(
                    copy.deepcopy(history_snapshot),
                    tools=tools,
                    temperature=temperature,
                ):
                    if event.type == "tool_call" and event.tool_call is not None:
                        self._attach_idempotency_keys([event.tool_call], session_id, turn_id)
                    if event.type == "done" and event.response is not None:
                        self._attach_idempotency_keys(event.response.tool_calls, session_id, turn_id)
                        self.telemetry.record(
                            event="success",
                            provider=event.response.provider,
                            model=event.response.model,
                            request_id=request_id,
                            fallback_reason=attempts[-1]["reason"] if attempts else None,
                            latency_ms=event.response.latency_ms,
                            usage=event.response.usage,
                            estimated_cost_usd=event.response.estimated_cost_usd,
                        )
                    emitted_any = True
                    yield event
                return

            except GuardrailRejectionError as exc:
                self.telemetry.record(
                    event="guardrail_blocked",
                    provider=provider.name,
                    model=provider.model,
                    request_id=request_id,
                    latency_ms=(time.perf_counter() - attempt_start) * 1000,
                    detail=f"{exc.rule}: {exc}",
                )
                raise

            except RetryableProviderError as exc:
                attempts.append({"provider": provider.name, "reason": exc.reason})
                self.telemetry.record(
                    event="fallback",
                    provider=provider.name,
                    model=provider.model,
                    request_id=request_id,
                    fallback_reason=exc.reason,
                    latency_ms=(time.perf_counter() - attempt_start) * 1000,
                    detail=str(exc),
                )
                if emitted_any:
                    # Avoid splicing two different models' half-sentences together.
                    break

        self.telemetry.record(
            event="all_failed",
            provider="none",
            model="none",
            request_id=request_id,
            fallback_reason="all_providers_failed",
            detail=f"Exhausted providers: {attempts}",
        )
        raise AllProvidersFailedError(attempts=attempts)
