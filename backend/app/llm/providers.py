"""Concrete adapters for Gemini (primary), Groq (secondary), and OpenRouter (tertiary).

Each adapter:
- Lazily initializes its client (missing API keys never crash startup).
- Translates canonical Message/ToolDef objects to the provider's format.
- Normalizes responses, tool calls, streaming chunks, and token usage.
- Classifies transient failures into RetryableProviderError subclasses.
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.config import Settings

from .base import (
    LLMProvider,
    LLMResponse,
    Message,
    NetworkFailureError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    RateLimitError,
    RetryableProviderError,
    StreamEvent,
    TokenUsage,
    ToolCall,
    ToolDef,
)
from .telemetry import estimate_cost_usd


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _classify_error(provider: str, exc: Exception) -> RetryableProviderError:
    """Map SDK or HTTP exceptions into typed retryable errors."""
    if isinstance(exc, RetryableProviderError):
        return exc

    status_code = getattr(exc, "status_code", None)
    if status_code is None and isinstance(exc, httpx.HTTPStatusError):
        status_code = exc.response.status_code

    message = f"{provider} error: {type(exc).__name__}"
    if status_code in (401, 403):
        return ProviderUnavailableError(provider, f"{provider} returned HTTP {status_code} (unauthorized)")
    if status_code == 404:
        return ProviderUnavailableError(provider, f"{provider} returned HTTP 404 (model not found)")
    if status_code == 429 or "rate limit" in str(exc).lower() or "quota" in str(exc).lower():
        return RateLimitError(provider, f"{provider} rate limit reached")
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)) or "timeout" in str(exc).lower():
        return ProviderTimeoutError(provider, f"{provider} request timed out")
    if isinstance(exc, (ConnectionError, httpx.NetworkError)):
        return NetworkFailureError(provider, f"{provider} network failure")
    if status_code in (500, 502, 503, 504):
        return ProviderUnavailableError(provider, f"{provider} returned HTTP {status_code}")
    return ProviderUnavailableError(provider, message)


def _to_openai_tools(tools: list[ToolDef] | None) -> list[dict[str, Any]] | None:
    if not tools:
        return None
    return [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description,
                "parameters": t.parameters,
            },
        }
        for t in tools
    ]


def _to_openai_messages(messages: list[Message]) -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    for msg in messages:
        if msg.role == "tool":
            payload.append(
                {
                    "role": "tool",
                    "tool_call_id": msg.tool_call_id or "call_unknown",
                    "content": msg.content,
                }
            )
        elif msg.role == "assistant" and msg.tool_calls:
            payload.append(
                {
                    "role": "assistant",
                    "content": msg.content or None,
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.name,
                                "arguments": json.dumps(tc.arguments),
                            },
                        }
                        for tc in msg.tool_calls
                    ],
                }
            )
        else:
            payload.append({"role": msg.role, "content": msg.content})
    return payload


# ---------------------------------------------------------------------------
# Primary Provider: Google Gemini
# ---------------------------------------------------------------------------


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str, timeout_seconds: float = 30.0) -> None:
        self._api_key = api_key
        self.model = model
        self._timeout = timeout_seconds

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key and not self._api_key.startswith("your-"))

    def _build_gemini_contents(self, messages: list[Message]) -> tuple[str | None, list[dict[str, Any]]]:
        system_parts: list[str] = []
        contents: list[dict[str, Any]] = []

        for msg in messages:
            if msg.role == "system":
                system_parts.append(msg.content)
            elif msg.role == "user":
                contents.append({"role": "user", "parts": [{"text": msg.content}]})
            elif msg.role == "assistant":
                parts: list[dict[str, Any]] = []
                if msg.content:
                    parts.append({"text": msg.content})
                for tc in msg.tool_calls:
                    fc_part: dict[str, Any] = {"function_call": {"name": tc.name, "args": tc.arguments}}
                    sig = tc.metadata.get("gemini_thought_signature") if tc.metadata else None
                    if sig:
                        fc_part["thought_signature"] = sig
                    parts.append(fc_part)
                contents.append({"role": "model", "parts": parts or [{"text": ""}]})
            elif msg.role == "tool":
                try:
                    parsed_response = json.loads(msg.content) if msg.content else {}
                except json.JSONDecodeError:
                    parsed_response = {"result": msg.content}
                contents.append(
                    {
                        "role": "user",
                        "parts": [
                            {
                                "function_response": {
                                    "name": msg.name or msg.tool_call_id or "tool",
                                    "response": parsed_response
                                    if isinstance(parsed_response, dict)
                                    else {"result": parsed_response},
                                }
                            }
                        ],
                    }
                )
        return ("\n\n".join(system_parts) if system_parts else None), contents

    def _build_gemini_config(
        self, system_instruction: str | None, tools: list[ToolDef] | None, temperature: float
    ) -> dict[str, Any]:
        config: dict[str, Any] = {"temperature": temperature}
        if system_instruction:
            config["system_instruction"] = system_instruction
        if tools:
            config["tools"] = [
                {
                    "function_declarations": [
                        {
                            "name": t.name,
                            "description": t.description,
                            "parameters": t.parameters,
                        }
                        for t in tools
                    ]
                }
            ]
        return config

    async def generate(
        self,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        temperature: float = 0.2,
    ) -> LLMResponse:
        if not self.is_configured:
            raise RetryableProviderError(self.name, "unconfigured", "GEMINI_API_KEY is not configured")

        from google import genai  # lazy import so tests run without SDK calls

        system_instruction, contents = self._build_gemini_contents(messages)
        config = self._build_gemini_config(system_instruction, tools, temperature)
        start = time.perf_counter()

        try:
            client = genai.Client(api_key=self._api_key)
            resp = await client.aio.models.generate_content(
                model=self.model,
                contents=contents,
                config=config,
            )
        except Exception as exc:
            raise _classify_error(self.name, exc) from exc

        latency_ms = (time.perf_counter() - start) * 1000
        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []

        for cand in getattr(resp, "candidates", []) or []:
            content_obj = getattr(cand, "content", None)
            for part in getattr(content_obj, "parts", []) or []:
                if getattr(part, "text", None):
                    text_parts.append(part.text)
                fc = getattr(part, "function_call", None)
                if fc:
                    sig = getattr(part, "thought_signature", None)
                    meta = {"gemini_thought_signature": sig} if sig else {}
                    tool_calls.append(
                        ToolCall(
                            id=f"call_{uuid.uuid4().hex[:12]}",
                            name=fc.name,
                            arguments=dict(fc.args or {}),
                            metadata=meta,
                        )
                    )

        usage_meta = getattr(resp, "usage_metadata", None)
        usage = TokenUsage(
            prompt_tokens=getattr(usage_meta, "prompt_token_count", 0) or 0,
            completion_tokens=getattr(usage_meta, "candidates_token_count", 0) or 0,
            total_tokens=getattr(usage_meta, "total_token_count", 0) or 0,
        )
        return LLMResponse(
            content="".join(text_parts),
            tool_calls=tool_calls,
            provider=self.name,
            model=self.model,
            usage=usage,
            latency_ms=latency_ms,
            estimated_cost_usd=estimate_cost_usd(self.model, usage),
            finish_reason="tool_calls" if tool_calls else "stop",
        )

    async def stream(
        self,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        temperature: float = 0.2,
    ) -> AsyncIterator[StreamEvent]:
        if not self.is_configured:
            raise RetryableProviderError(self.name, "unconfigured", "GEMINI_API_KEY is not configured")

        from google import genai

        system_instruction, contents = self._build_gemini_contents(messages)
        config = self._build_gemini_config(system_instruction, tools, temperature)
        start = time.perf_counter()
        full_text: list[str] = []
        tool_calls: list[ToolCall] = []
        usage = TokenUsage()

        try:
            client = genai.Client(api_key=self._api_key)
            stream_iter = await client.aio.models.generate_content_stream(
                model=self.model,
                contents=contents,
                config=config,
            )
            async for chunk in stream_iter:
                for cand in getattr(chunk, "candidates", []) or []:
                    content_obj = getattr(cand, "content", None)
                    for part in getattr(content_obj, "parts", []) or []:
                        if getattr(part, "text", None):
                            full_text.append(part.text)
                            yield StreamEvent(
                                type="text",
                                provider=self.name,
                                model=self.model,
                                text=part.text,
                            )
                        fc = getattr(part, "function_call", None)
                        if fc:
                            sig = getattr(part, "thought_signature", None)
                            meta = {"gemini_thought_signature": sig} if sig else {}
                            tc = ToolCall(
                                id=f"call_{uuid.uuid4().hex[:12]}",
                                name=fc.name,
                                arguments=dict(fc.args or {}),
                                metadata=meta,
                            )
                            tool_calls.append(tc)
                            yield StreamEvent(
                                type="tool_call",
                                provider=self.name,
                                model=self.model,
                                tool_call=tc,
                            )
                usage_meta = getattr(chunk, "usage_metadata", None)
                if usage_meta:
                    usage = TokenUsage(
                        prompt_tokens=getattr(usage_meta, "prompt_token_count", 0) or 0,
                        completion_tokens=getattr(usage_meta, "candidates_token_count", 0) or 0,
                        total_tokens=getattr(usage_meta, "total_token_count", 0) or 0,
                    )
        except Exception as exc:
            raise _classify_error(self.name, exc) from exc

        response = LLMResponse(
            content="".join(full_text),
            tool_calls=tool_calls,
            provider=self.name,
            model=self.model,
            usage=usage,
            latency_ms=(time.perf_counter() - start) * 1000,
            estimated_cost_usd=estimate_cost_usd(self.model, usage),
            finish_reason="tool_calls" if tool_calls else "stop",
        )
        yield StreamEvent(type="done", provider=self.name, model=self.model, response=response)


# ---------------------------------------------------------------------------
# Secondary Provider: Groq
# ---------------------------------------------------------------------------


class GroqProvider(LLMProvider):
    name = "groq"

    def __init__(self, api_key: str, model: str, timeout_seconds: float = 30.0) -> None:
        self._api_key = api_key
        self.model = model
        self._timeout = timeout_seconds

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key and not self._api_key.startswith("your-"))

    async def generate(
        self,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        temperature: float = 0.2,
    ) -> LLMResponse:
        if not self.is_configured:
            raise RetryableProviderError(self.name, "unconfigured", "GROQ_API_KEY is not configured")

        from groq import AsyncGroq

        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": _to_openai_messages(messages),
            "temperature": temperature,
        }
        openai_tools = _to_openai_tools(tools)
        if openai_tools:
            kwargs["tools"] = openai_tools
            kwargs["tool_choice"] = "auto"

        start = time.perf_counter()
        try:
            client = AsyncGroq(api_key=self._api_key, timeout=self._timeout)
            resp = await client.chat.completions.create(**kwargs)
        except Exception as exc:
            raise _classify_error(self.name, exc) from exc

        latency_ms = (time.perf_counter() - start) * 1000
        choice = resp.choices[0]
        msg = choice.message
        tool_calls = [
            ToolCall(
                id=tc.id,
                name=tc.function.name,
                arguments=json.loads(tc.function.arguments or "{}"),
            )
            for tc in (msg.tool_calls or [])
        ]
        usage_obj = getattr(resp, "usage", None)
        usage = TokenUsage(
            prompt_tokens=getattr(usage_obj, "prompt_tokens", 0) or 0,
            completion_tokens=getattr(usage_obj, "completion_tokens", 0) or 0,
            total_tokens=getattr(usage_obj, "total_tokens", 0) or 0,
        )
        return LLMResponse(
            content=msg.content or "",
            tool_calls=tool_calls,
            provider=self.name,
            model=self.model,
            usage=usage,
            latency_ms=latency_ms,
            estimated_cost_usd=estimate_cost_usd(self.model, usage),
            finish_reason=choice.finish_reason or "stop",
        )

    async def stream(
        self,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        temperature: float = 0.2,
    ) -> AsyncIterator[StreamEvent]:
        if not self.is_configured:
            raise RetryableProviderError(self.name, "unconfigured", "GROQ_API_KEY is not configured")

        from groq import AsyncGroq

        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": _to_openai_messages(messages),
            "temperature": temperature,
            "stream": True,
        }
        openai_tools = _to_openai_tools(tools)
        if openai_tools:
            kwargs["tools"] = openai_tools
            kwargs["tool_choice"] = "auto"

        start = time.perf_counter()
        full_text: list[str] = []
        partial_calls: dict[int, dict[str, str]] = {}

        try:
            client = AsyncGroq(api_key=self._api_key, timeout=self._timeout)
            stream_iter = await client.chat.completions.create(**kwargs)
            async for chunk in stream_iter:
                delta = chunk.choices[0].delta
                if getattr(delta, "content", None):
                    full_text.append(delta.content)
                    yield StreamEvent(
                        type="text",
                        provider=self.name,
                        model=self.model,
                        text=delta.content,
                    )
                for tc_delta in getattr(delta, "tool_calls", None) or []:
                    buf = partial_calls.setdefault(
                        tc_delta.index, {"id": "", "name": "", "arguments": ""}
                    )
                    if tc_delta.id:
                        buf["id"] = tc_delta.id
                    if tc_delta.function and tc_delta.function.name:
                        buf["name"] += tc_delta.function.name
                    if tc_delta.function and tc_delta.function.arguments:
                        buf["arguments"] += tc_delta.function.arguments
        except Exception as exc:
            raise _classify_error(self.name, exc) from exc

        tool_calls: list[ToolCall] = []
        for idx in sorted(partial_calls):
            raw = partial_calls[idx]
            tc = ToolCall(
                id=raw["id"] or f"call_{uuid.uuid4().hex[:12]}",
                name=raw["name"],
                arguments=json.loads(raw["arguments"] or "{}"),
            )
            tool_calls.append(tc)
            yield StreamEvent(type="tool_call", provider=self.name, model=self.model, tool_call=tc)

        response = LLMResponse(
            content="".join(full_text),
            tool_calls=tool_calls,
            provider=self.name,
            model=self.model,
            latency_ms=(time.perf_counter() - start) * 1000,
            finish_reason="tool_calls" if tool_calls else "stop",
        )
        yield StreamEvent(type="done", provider=self.name, model=self.model, response=response)


# ---------------------------------------------------------------------------
# Tertiary Provider: OpenRouter (OpenAI-compatible REST / SSE)
# ---------------------------------------------------------------------------


class OpenRouterProvider(LLMProvider):
    name = "openrouter"

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str = "https://openrouter.ai/api/v1",
        site_url: str = "",
        app_name: str = "Twiggy Genie",
        timeout_seconds: float = 30.0,
    ) -> None:
        self._api_key = api_key
        self.model = model
        self._base_url = base_url.rstrip("/")
        self._site_url = site_url
        self._app_name = app_name
        self._timeout = timeout_seconds

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key and not self._api_key.startswith("your-"))

    def _headers(self) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "X-Title": self._app_name,
        }
        if self._site_url:
            headers["HTTP-Referer"] = self._site_url
        return headers

    async def generate(
        self,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        temperature: float = 0.2,
    ) -> LLMResponse:
        if not self.is_configured:
            raise RetryableProviderError(
                self.name, "unconfigured", "OPENROUTER_API_KEY is not configured"
            )

        body: dict[str, Any] = {
            "model": self.model,
            "messages": _to_openai_messages(messages),
            "temperature": temperature,
        }
        openai_tools = _to_openai_tools(tools)
        if openai_tools:
            body["tools"] = openai_tools
            body["tool_choice"] = "auto"

        start = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(
                    f"{self._base_url}/chat/completions",
                    headers=self._headers(),
                    json=body,
                )
                resp.raise_for_status()
                data = resp.json()
        except Exception as exc:
            raise _classify_error(self.name, exc) from exc

        latency_ms = (time.perf_counter() - start) * 1000
        choice = data["choices"][0]
        msg = choice["message"]
        tool_calls = [
            ToolCall(
                id=tc["id"],
                name=tc["function"]["name"],
                arguments=json.loads(tc["function"].get("arguments") or "{}"),
            )
            for tc in (msg.get("tool_calls") or [])
        ]
        usage_raw = data.get("usage") or {}
        usage = TokenUsage(
            prompt_tokens=usage_raw.get("prompt_tokens", 0) or 0,
            completion_tokens=usage_raw.get("completion_tokens", 0) or 0,
            total_tokens=usage_raw.get("total_tokens", 0) or 0,
        )
        return LLMResponse(
            content=msg.get("content") or "",
            tool_calls=tool_calls,
            provider=self.name,
            model=self.model,
            usage=usage,
            latency_ms=latency_ms,
            estimated_cost_usd=estimate_cost_usd(self.model, usage),
            finish_reason=choice.get("finish_reason") or "stop",
        )

    async def stream(
        self,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        temperature: float = 0.2,
    ) -> AsyncIterator[StreamEvent]:
        if not self.is_configured:
            raise RetryableProviderError(
                self.name, "unconfigured", "OPENROUTER_API_KEY is not configured"
            )

        body: dict[str, Any] = {
            "model": self.model,
            "messages": _to_openai_messages(messages),
            "temperature": temperature,
            "stream": True,
        }
        openai_tools = _to_openai_tools(tools)
        if openai_tools:
            body["tools"] = openai_tools
            body["tool_choice"] = "auto"

        start = time.perf_counter()
        full_text: list[str] = []
        partial_calls: dict[int, dict[str, str]] = {}

        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                async with client.stream(
                    "POST",
                    f"{self._base_url}/chat/completions",
                    headers=self._headers(),
                    json=body,
                ) as resp:
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if not line.startswith("data: "):
                            continue
                        raw_data = line[6:].strip()
                        if raw_data == "[DONE]":
                            break
                        chunk = json.loads(raw_data)
                        delta = chunk["choices"][0].get("delta", {})
                        if delta.get("content"):
                            full_text.append(delta["content"])
                            yield StreamEvent(
                                type="text",
                                provider=self.name,
                                model=self.model,
                                text=delta["content"],
                            )
                        for tc_delta in delta.get("tool_calls") or []:
                            buf = partial_calls.setdefault(
                                tc_delta["index"], {"id": "", "name": "", "arguments": ""}
                            )
                            if tc_delta.get("id"):
                                buf["id"] = tc_delta["id"]
                            fn = tc_delta.get("function") or {}
                            if fn.get("name"):
                                buf["name"] += fn["name"]
                            if fn.get("arguments"):
                                buf["arguments"] += fn["arguments"]
        except Exception as exc:
            raise _classify_error(self.name, exc) from exc

        tool_calls: list[ToolCall] = []
        for idx in sorted(partial_calls):
            raw = partial_calls[idx]
            tc = ToolCall(
                id=raw["id"] or f"call_{uuid.uuid4().hex[:12]}",
                name=raw["name"],
                arguments=json.loads(raw["arguments"] or "{}"),
            )
            tool_calls.append(tc)
            yield StreamEvent(type="tool_call", provider=self.name, model=self.model, tool_call=tc)

        response = LLMResponse(
            content="".join(full_text),
            tool_calls=tool_calls,
            provider=self.name,
            model=self.model,
            latency_ms=(time.perf_counter() - start) * 1000,
            finish_reason="tool_calls" if tool_calls else "stop",
        )
        yield StreamEvent(type="done", provider=self.name, model=self.model, response=response)


# ---------------------------------------------------------------------------
# Factory helper
# ---------------------------------------------------------------------------


def build_default_providers(settings: Settings) -> list[LLMProvider]:
    """Instantiate providers in the exact order defined by LLM_PROVIDER_ORDER."""
    registry: dict[str, LLMProvider] = {
        "gemini": GeminiProvider(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
            timeout_seconds=settings.llm_timeout_seconds,
        ),
        "groq": GroqProvider(
            api_key=settings.groq_api_key,
            model=settings.groq_model,
            timeout_seconds=settings.llm_timeout_seconds,
        ),
        "openrouter": OpenRouterProvider(
            api_key=settings.openrouter_api_key,
            model=settings.openrouter_model,
            base_url=settings.openrouter_base_url,
            site_url=settings.openrouter_site_url,
            app_name=settings.openrouter_app_name,
            timeout_seconds=settings.llm_timeout_seconds,
        ),
    }
    return [registry[name] for name in settings.provider_order_list if name in registry]
