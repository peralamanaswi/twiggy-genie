"""Core data models, error types, and abstract interface for LLM providers.

All providers (Gemini, Groq, OpenRouter) speak this single canonical format so
conversation history and tool results are preserved verbatim during fallback.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal

Role = Literal["system", "user", "assistant", "tool"]
FallbackReason = Literal["rate_limit", "timeout", "network", "unavailable", "unconfigured"]


@dataclass
class ToolDef:
    """Provider-agnostic definition of an MCP tool."""

    name: str
    description: str
    parameters: dict[str, Any]


@dataclass
class ToolCall:
    """Structured tool call returned by any LLM provider."""

    id: str
    name: str
    arguments: dict[str, Any]
    idempotency_key: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class Message:
    """Canonical conversation message shared across all providers."""

    role: Role
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_call_id: str | None = None
    name: str | None = None


@dataclass
class TokenUsage:
    """Normalized token usage counts."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


@dataclass
class LLMResponse:
    """Normalized non-streaming response from an LLM provider."""

    content: str
    tool_calls: list[ToolCall]
    provider: str
    model: str
    usage: TokenUsage = field(default_factory=TokenUsage)
    latency_ms: float = 0.0
    estimated_cost_usd: float | None = None
    finish_reason: str = "stop"


@dataclass
class StreamEvent:
    """Normalized event yielded while streaming from an LLM provider."""

    type: Literal["text", "tool_call", "done"]
    provider: str
    model: str
    text: str = ""
    tool_call: ToolCall | None = None
    response: LLMResponse | None = None


# ---------------------------------------------------------------------------
# Error hierarchy
# ---------------------------------------------------------------------------


class LLMError(Exception):
    """Base exception for the LLM routing layer."""


class RetryableProviderError(LLMError):
    """Transient provider failure that justifies switching to the next provider."""

    def __init__(self, provider: str, reason: FallbackReason, message: str) -> None:
        super().__init__(message)
        self.provider = provider
        self.reason = reason


class RateLimitError(RetryableProviderError):
    def __init__(self, provider: str, message: str = "Rate limit exceeded") -> None:
        super().__init__(provider, "rate_limit", message)


class ProviderTimeoutError(RetryableProviderError):
    def __init__(self, provider: str, message: str = "Provider request timed out") -> None:
        super().__init__(provider, "timeout", message)


class NetworkFailureError(RetryableProviderError):
    def __init__(self, provider: str, message: str = "Network failure reaching provider") -> None:
        super().__init__(provider, "network", message)


class ProviderUnavailableError(RetryableProviderError):
    def __init__(self, provider: str, message: str = "Provider unavailable") -> None:
        super().__init__(provider, "unavailable", message)


class GuardrailRejectionError(LLMError):
    """NON-RETRYABLE safety/policy rejection (allergy, diet, budget, confirmation).

    The FallbackLLMRouter must NEVER switch providers when this error is raised.
    """

    def __init__(self, rule: str, message: str) -> None:
        super().__init__(message)
        self.rule = rule


class AllProvidersFailedError(LLMError):
    """Raised when every configured provider fails with a retryable error."""

    def __init__(
        self,
        attempts: list[dict[str, str]],
        friendly_message: str = (
            "Sorry, all AI assistants are temporarily unavailable right now. "
            "No order has been placed and your cart was not changed. "
            "Please try again in a moment."
        ),
    ) -> None:
        super().__init__(friendly_message)
        self.attempts = attempts
        self.friendly_message = friendly_message


# ---------------------------------------------------------------------------
# Unified provider interface
# ---------------------------------------------------------------------------


class LLMProvider(ABC):
    """Abstract interface implemented by Gemini, Groq, and OpenRouter adapters."""

    name: str
    model: str

    @property
    @abstractmethod
    def is_configured(self) -> bool:
        """Return True if the provider has the required API key configured."""

    @abstractmethod
    async def generate(
        self,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        temperature: float = 0.2,
    ) -> LLMResponse:
        """Generate a complete response, possibly containing structured tool calls."""

    @abstractmethod
    async def stream(
        self,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        temperature: float = 0.2,
    ) -> AsyncIterator[StreamEvent]:
        """Yield incremental text deltas, tool calls, and a final 'done' event."""
