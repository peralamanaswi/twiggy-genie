"""Tests for multi-provider LLM fallback, guardrails, streaming, idempotency, and logging."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from app.llm import (
    AllProvidersFailedError,
    FallbackLLMRouter,
    GuardrailRejectionError,
    IdempotencyStore,
    LLMProvider,
    LLMResponse,
    LLMTelemetryLogger,
    Message,
    NetworkFailureError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    RateLimitError,
    StreamEvent,
    TokenUsage,
    ToolCall,
    ToolDef,
    estimate_cost_usd,
    make_idempotency_key,
    redact_secrets,
)


class FakeProvider(LLMProvider):
    """Simple test double that records calls and returns or raises configured outcomes."""

    def __init__(
        self,
        name: str,
        model: str,
        *,
        error: Exception | None = None,
        response_text: str = "ok",
        tool_calls: list[ToolCall] | None = None,
        stream_chunks: list[str] | None = None,
        fail_after_chunks: int | None = None,
    ) -> None:
        self.name = name
        self.model = model
        self._error = error
        self._response_text = response_text
        self._tool_calls = tool_calls or []
        self._stream_chunks = stream_chunks if stream_chunks is not None else [response_text]
        self._fail_after_chunks = fail_after_chunks
        self.calls: list[tuple[list[Message], list[ToolDef] | None]] = []

    @property
    def is_configured(self) -> bool:
        return True

    async def generate(
        self,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        temperature: float = 0.2,
    ) -> LLMResponse:
        self.calls.append((messages, tools))
        if self._error is not None:
            raise self._error
        usage = TokenUsage(prompt_tokens=100, completion_tokens=50, total_tokens=150)
        return LLMResponse(
            content=self._response_text,
            tool_calls=[ToolCall(id=tc.id, name=tc.name, arguments=dict(tc.arguments)) for tc in self._tool_calls],
            provider=self.name,
            model=self.model,
            usage=usage,
            latency_ms=12.5,
            estimated_cost_usd=estimate_cost_usd(self.model, usage),
        )

    async def stream(
        self,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        temperature: float = 0.2,
    ) -> AsyncIterator[StreamEvent]:
        self.calls.append((messages, tools))
        if self._error is not None and self._fail_after_chunks is None:
            raise self._error
        for idx, chunk in enumerate(self._stream_chunks):
            yield StreamEvent(type="text", provider=self.name, model=self.model, text=chunk)
            if self._fail_after_chunks is not None and idx + 1 >= self._fail_after_chunks:
                raise self._error or NetworkFailureError(self.name, "Stream dropped mid-response")
        resp = LLMResponse(
            content="".join(self._stream_chunks),
            tool_calls=[],
            provider=self.name,
            model=self.model,
            latency_ms=15.0,
        )
        yield StreamEvent(type="done", provider=self.name, model=self.model, response=resp)


@pytest.mark.asyncio
async def test_primary_provider_succeeds_without_fallback() -> None:
    gemini = FakeProvider("gemini", "gemini-2.5-flash", response_text="Here are veg dishes.")
    groq = FakeProvider("groq", "llama-3.3-70b-versatile")
    openrouter = FakeProvider("openrouter", "google/gemini-2.5-flash")
    telemetry = LLMTelemetryLogger()
    router = FallbackLLMRouter([gemini, groq, openrouter], telemetry=telemetry)

    resp = await router.generate([Message(role="user", content="Find veg dishes")])
    assert resp.provider == "gemini"
    assert resp.content == "Here are veg dishes."
    assert len(gemini.calls) == 1
    assert len(groq.calls) == 0
    assert len(openrouter.calls) == 0
    assert telemetry.events[-1]["event"] == "success"
    assert telemetry.events[-1]["total_tokens"] == 150
    assert telemetry.events[-1]["estimated_cost_usd"] > 0


@pytest.mark.asyncio
async def test_fallback_on_rate_limit_to_groq() -> None:
    gemini = FakeProvider("gemini", "gemini-2.5-flash", error=RateLimitError("gemini"))
    groq = FakeProvider("groq", "llama-3.3-70b-versatile", response_text="Answered by Groq")
    openrouter = FakeProvider("openrouter", "google/gemini-2.5-flash")
    telemetry = LLMTelemetryLogger()
    router = FallbackLLMRouter([gemini, groq, openrouter], telemetry=telemetry)

    resp = await router.generate([Message(role="user", content="Veg lunch under 300")])
    assert resp.provider == "groq"
    assert resp.content == "Answered by Groq"
    assert len(openrouter.calls) == 0
    assert telemetry.events[0]["event"] == "fallback"
    assert telemetry.events[0]["fallback_reason"] == "rate_limit"
    assert telemetry.events[1]["event"] == "success"
    assert telemetry.events[1]["provider"] == "groq"


@pytest.mark.asyncio
async def test_fallback_on_timeout_and_network_to_openrouter() -> None:
    gemini = FakeProvider("gemini", "gemini-2.5-flash", error=ProviderTimeoutError("gemini"))
    groq = FakeProvider("groq", "llama-3.3-70b-versatile", error=NetworkFailureError("groq"))
    openrouter = FakeProvider(
        "openrouter", "google/gemini-2.5-flash", response_text="Answered by OpenRouter"
    )
    telemetry = LLMTelemetryLogger()
    router = FallbackLLMRouter([gemini, groq, openrouter], telemetry=telemetry)

    resp = await router.generate([Message(role="user", content="Order masala dosa")])
    assert resp.provider == "openrouter"
    assert [e["fallback_reason"] for e in telemetry.events[:2]] == ["timeout", "network"]


@pytest.mark.asyncio
async def test_fallback_preserves_history_tool_results_and_tools() -> None:
    sample_tools = [
        ToolDef(
            name="search_dishes",
            description="Search dishes by city, diet, and allergens",
            parameters={"type": "object", "properties": {"city": {"type": "string"}}},
        )
    ]
    history = [
        Message(role="system", content="Respect user diet and allergens."),
        Message(role="user", content="No peanuts, vegetarian in Bengaluru."),
        Message(
            role="assistant",
            tool_calls=[ToolCall(id="call_1", name="search_dishes", arguments={"city": "Bengaluru"})],
        ),
        Message(
            role="tool",
            tool_call_id="call_1",
            name="search_dishes",
            content='[{"id":"D0001","name":"Mysore Masala Dosa","allergens":[]}]',
        ),
    ]
    gemini = FakeProvider("gemini", "gemini-2.5-flash", error=ProviderUnavailableError("gemini"))
    groq = FakeProvider("groq", "llama-3.3-70b-versatile", response_text="Mysore Masala Dosa is safe.")
    router = FallbackLLMRouter([gemini, groq])

    resp = await router.generate(history, tools=sample_tools)
    assert resp.provider == "groq"

    received_messages, received_tools = groq.calls[0]
    assert received_tools == sample_tools
    assert len(received_messages) == 4
    assert received_messages[2].tool_calls[0].id == "call_1"
    assert received_messages[3].role == "tool"
    assert "D0001" in received_messages[3].content


@pytest.mark.asyncio
async def test_guardrail_rejection_never_switches_providers() -> None:
    gemini = FakeProvider(
        "gemini",
        "gemini-2.5-flash",
        error=GuardrailRejectionError("allergy", "Dish contains peanut"),
    )
    groq = FakeProvider("groq", "llama-3.3-70b-versatile", response_text="Should never run")
    openrouter = FakeProvider("openrouter", "google/gemini-2.5-flash")
    telemetry = LLMTelemetryLogger()
    router = FallbackLLMRouter([gemini, groq, openrouter], telemetry=telemetry)

    with pytest.raises(GuardrailRejectionError, match="peanut"):
        await router.generate([Message(role="user", content="Add peanut chutney")])

    assert len(gemini.calls) == 1
    assert len(groq.calls) == 0
    assert len(openrouter.calls) == 0
    assert telemetry.events[-1]["event"] == "guardrail_blocked"


@pytest.mark.asyncio
async def test_post_check_guardrail_blocks_without_fallback() -> None:
    gemini = FakeProvider(
        "gemini",
        "gemini-2.5-flash",
        tool_calls=[ToolCall(id="c1", name="place_order", arguments={"confirm": False})],
    )
    groq = FakeProvider("groq", "llama-3.3-70b-versatile")
    router = FallbackLLMRouter([gemini, groq])

    def require_confirmation(resp: LLMResponse) -> None:
        for tc in resp.tool_calls:
            if tc.name == "place_order" and not tc.arguments.get("confirm"):
                raise GuardrailRejectionError("confirmation", "Order requires explicit confirmation")

    with pytest.raises(GuardrailRejectionError, match="confirmation"):
        await router.generate(
            [Message(role="user", content="Buy now")],
            post_check=require_confirmation,
        )
    assert len(groq.calls) == 0


@pytest.mark.asyncio
async def test_all_providers_fail_raises_friendly_error() -> None:
    gemini = FakeProvider("gemini", "gemini-2.5-flash", error=RateLimitError("gemini"))
    groq = FakeProvider("groq", "llama-3.3-70b-versatile", error=ProviderTimeoutError("groq"))
    openrouter = FakeProvider(
        "openrouter", "google/gemini-2.5-flash", error=ProviderUnavailableError("openrouter")
    )
    router = FallbackLLMRouter([gemini, groq, openrouter])

    with pytest.raises(AllProvidersFailedError) as exc_info:
        await router.generate([Message(role="user", content="Place my order")])

    err = exc_info.value
    assert "no order has been placed" in err.friendly_message.lower()
    assert len(err.attempts) == 3
    assert [a["provider"] for a in err.attempts] == ["gemini", "groq", "openrouter"]


@pytest.mark.asyncio
async def test_streaming_fallback_before_first_chunk() -> None:
    gemini = FakeProvider("gemini", "gemini-2.5-flash", error=RateLimitError("gemini"))
    groq = FakeProvider(
        "groq", "llama-3.3-70b-versatile", stream_chunks=["Hello ", "from Groq!"]
    )
    router = FallbackLLMRouter([gemini, groq])

    events = [event async for event in router.stream([Message(role="user", content="Hi")])]
    text = "".join(e.text for e in events if e.type == "text")
    assert text == "Hello from Groq!"
    assert events[-1].type == "done"
    assert events[-1].provider == "groq"


@pytest.mark.asyncio
async def test_streaming_does_not_splice_after_partial_output() -> None:
    gemini = FakeProvider(
        "gemini",
        "gemini-2.5-flash",
        stream_chunks=["Partial ", "answer"],
        fail_after_chunks=1,
        error=NetworkFailureError("gemini"),
    )
    groq = FakeProvider("groq", "llama-3.3-70b-versatile", stream_chunks=["Should not splice"])
    router = FallbackLLMRouter([gemini, groq])

    with pytest.raises(AllProvidersFailedError):
        _ = [event async for event in router.stream([Message(role="user", content="Hi")])]

    assert len(groq.calls) == 0


@pytest.mark.asyncio
async def test_idempotency_keys_and_store_prevent_duplicate_cart_or_order() -> None:
    gemini = FakeProvider(
        "gemini",
        "gemini-2.5-flash",
        tool_calls=[
            ToolCall(id="c1", name="add_to_cart", arguments={"dish_id": "D0001", "qty": 1}),
            ToolCall(id="c2", name="place_order", arguments={"confirm": True}),
        ],
    )
    router = FallbackLLMRouter([gemini])
    resp1 = await router.generate(
        [Message(role="user", content="Add D0001")],
        session_id="sess_1",
        turn_id="turn_1",
    )
    resp2 = await router.generate(
        [Message(role="user", content="Add D0001")],
        session_id="sess_1",
        turn_id="turn_1",
    )
    # Same turn + args produce identical deterministic idempotency keys.
    assert resp1.tool_calls[0].idempotency_key == resp2.tool_calls[0].idempotency_key
    assert resp1.tool_calls[1].idempotency_key == resp2.tool_calls[1].idempotency_key

    store = IdempotencyStore()
    executions = 0

    async def fake_place_order() -> dict[str, str]:
        nonlocal executions
        executions += 1
        return {"order_id": "ORD-001"}

    key = make_idempotency_key(
        session_id="sess_1",
        turn_id="turn_1",
        tool_name="place_order",
        arguments={"confirm": True},
    )
    first_result, first_replayed = await store.run_once(key, fake_place_order)
    second_result, second_replayed = await store.run_once(key, fake_place_order)

    assert executions == 1
    assert first_result == second_result == {"order_id": "ORD-001"}
    assert first_replayed is False
    assert second_replayed is True


def test_secret_redaction_strips_api_keys_from_logs() -> None:
    fake_gemini = "AIza" + "A" * 35
    fake_groq = "gsk_" + "B" * 35
    fake_or = "sk-or-v1-" + "C" * 35
    raw = f"Error calling with {fake_gemini}, {fake_groq}, {fake_or}, Bearer my.jwt.token"
    cleaned = redact_secrets(raw)
    assert fake_gemini not in cleaned
    assert fake_groq not in cleaned
    assert fake_or not in cleaned
    assert "my.jwt.token" not in cleaned
    assert "[REDACTED]" in cleaned
