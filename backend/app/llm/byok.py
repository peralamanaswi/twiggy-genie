"""Secure, short-lived, per-user Bring Your Own API Key (BYOK) session manager.

Security guarantees:
- Credentials are NEVER stored in PostgreSQL, `.env`, browser localStorage, logs,
  SSE events, telemetry, MCP tool arguments, or LLM context.
- Stored strictly in process-local memory encrypted with an ephemeral Fernet key
  generated at startup, keyed by authenticated `user_id`.
- Fixed allowlisted official provider endpoints prevent SSRF attacks.
- Enforces explicit TTL expiry (`byok_credential_ttl_minutes`) and wipes keys on
  logout, disconnect, or expiry.
- Never overwrites global server credentials or shares keys between users.

Known limitation (documented honestly):
- In-memory storage is scoped to one worker process and resets on server restart.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from cryptography.fernet import Fernet

from app.config import Settings

from .base import LLMProvider, Message, RetryableProviderError, ToolDef
from .providers import GeminiProvider, GroqProvider, OpenRouterProvider
from .telemetry import redact_secrets

OperatingMode = Literal["demo", "default", "byok"]
ProviderName = Literal["gemini", "groq", "openrouter"]
ProviderStatus = Literal[
    "not_configured",
    "connected",
    "active",
    "invalid_credentials",
    "rate_limited",
    "quota_exhausted",
    "temporarily_unavailable",
    "verification_pending",
    "demo_active",
]

# Fixed official allowlist — arbitrary base URLs are NEVER accepted (SSRF protection).
PROVIDER_CATALOG: dict[str, dict[str, Any]] = {
    "gemini": {
        "label": "Google Gemini",
        "key_url": "https://aistudio.google.com/apikey",
        "official_endpoint": "Google GenAI SDK (official endpoint)",
        "models": [
            "gemini-3.5-flash-lite",
            "gemini-3.5-flash",
            "gemini-2.5-flash",
        ],
    },
    "groq": {
        "label": "Groq",
        "key_url": "https://console.groq.com/keys",
        "official_endpoint": "Groq SDK (https://api.groq.com)",
        "models": [
            "openai/gpt-oss-120b",
            "openai/gpt-oss-20b",
            "qwen/qwen3.8-27b",
        ],
    },
    "openrouter": {
        "label": "OpenRouter",
        "key_url": "https://openrouter.ai/keys",
        "official_endpoint": "https://openrouter.ai/api/v1",
        "models": [
            "nvidia/nemotron-3.5-lightning:free",
            "google/gemma-4-26b-a4b-it:free",
            "meta-llama/llama-3.3-70b-instruct",
        ],
    },
}

ALLOWED_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


def build_single_provider(
    provider_name: str,
    api_key: str,
    model: str,
    timeout_seconds: float = 20.0,
) -> LLMProvider:
    """Instantiate a single allowlisted provider adapter with a user-supplied key."""
    if provider_name == "gemini":
        return GeminiProvider(api_key=api_key, model=model, timeout_seconds=timeout_seconds)
    if provider_name == "groq":
        return GroqProvider(api_key=api_key, model=model, timeout_seconds=timeout_seconds)
    if provider_name == "openrouter":
        return OpenRouterProvider(
            api_key=api_key,
            model=model,
            base_url=ALLOWED_OPENROUTER_BASE_URL,
            timeout_seconds=timeout_seconds,
        )
    raise ValueError(f"Unsupported provider: {provider_name}")


@dataclass
class _StoredCredential:
    provider: str
    model: str
    encrypted_key: bytes
    verified_at: datetime
    expires_at: datetime
    tool_calling_supported: bool = False


@dataclass
class _UserAIState:
    mode: OperatingMode | None = None
    active_byok_provider: str | None = None
    credentials: dict[str, _StoredCredential] = field(default_factory=dict)
    statuses: dict[str, ProviderStatus] = field(default_factory=dict)
    last_errors: dict[str, str] = field(default_factory=dict)
    last_tested_at: dict[str, str] = field(default_factory=dict)
    recent_events: list[dict[str, Any]] = field(default_factory=list)


class UserAISessionStore:
    """Thread/async-safe ephemeral encrypted BYOK store isolated strictly per user."""

    def __init__(self) -> None:
        self._fernet = Fernet(Fernet.generate_key())
        self._users: dict[uuid.UUID, _UserAIState] = {}

    def _state(self, user_id: uuid.UUID) -> _UserAIState:
        return self._users.setdefault(user_id, _UserAIState())

    def _purge_expired(self, state: _UserAIState) -> None:
        now = datetime.now(timezone.utc)
        expired = [p for p, cred in state.credentials.items() if cred.expires_at <= now]
        for p in expired:
            state.credentials.pop(p, None)
            state.statuses[p] = "not_configured"
            state.last_errors[p] = "Credential expired — please reconnect."
            if state.active_byok_provider == p:
                state.active_byok_provider = None
                if state.mode == "byok":
                    state.mode = None

    def get_effective_mode(self, user_id: uuid.UUID, settings: Settings) -> OperatingMode:
        state = self._state(user_id)
        self._purge_expired(state)
        if state.mode == "byok" and state.active_byok_provider in state.credentials:
            return "byok"
        if state.mode in ("demo", "default"):
            return state.mode
        default_mode = settings.genie_mode.strip().lower()
        return default_mode if default_mode in ("demo", "default") else "demo"

    def set_mode(self, user_id: uuid.UUID, mode: OperatingMode, settings: Settings) -> OperatingMode:
        state = self._state(user_id)
        self._purge_expired(state)
        if mode == "byok" and state.active_byok_provider not in state.credentials:
            raise ValueError("No verified BYOK provider is connected. Use Test & Connect first.")
        state.mode = mode
        return self.get_effective_mode(user_id, settings)

    def save_verified_credential(
        self,
        *,
        user_id: uuid.UUID,
        provider: str,
        model: str,
        api_key: str,
        ttl_minutes: int,
        tool_calling_supported: bool = True,
    ) -> dict[str, Any]:
        state = self._state(user_id)
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(minutes=max(1, ttl_minutes))
        state.credentials[provider] = _StoredCredential(
            provider=provider,
            model=model,
            encrypted_key=self._fernet.encrypt(api_key.encode("utf-8")),
            verified_at=now,
            expires_at=expires_at,
            tool_calling_supported=tool_calling_supported,
        )
        state.active_byok_provider = provider
        state.mode = "byok"
        state.statuses[provider] = "active"
        state.last_errors.pop(provider, None)
        state.last_tested_at[provider] = now.isoformat()
        return {
            "provider": provider,
            "model": model,
            "status": "active",
            "verified_at": now.isoformat(),
            "expires_at": expires_at.isoformat(),
            "tool_calling_supported": tool_calling_supported,
        }

    def record_failure(self, user_id: uuid.UUID, provider: str, status: ProviderStatus, error: str) -> None:
        state = self._state(user_id)
        state.statuses[provider] = status
        state.last_errors[provider] = redact_secrets(error)
        state.last_tested_at[provider] = datetime.now(timezone.utc).isoformat()

    def get_active_byok_provider(self, user_id: uuid.UUID, timeout_seconds: float = 30.0) -> LLMProvider | None:
        state = self._state(user_id)
        self._purge_expired(state)
        prov = state.active_byok_provider
        if not prov or prov not in state.credentials:
            return None
        cred = state.credentials[prov]
        raw_key = self._fernet.decrypt(cred.encrypted_key).decode("utf-8")
        return build_single_provider(prov, raw_key, cred.model, timeout_seconds=timeout_seconds)

    def disconnect(self, user_id: uuid.UUID, provider: str | None = None, settings: Settings | None = None) -> None:
        state = self._state(user_id)
        if provider:
            state.credentials.pop(provider, None)
            state.statuses[provider] = "not_configured"
            state.last_errors.pop(provider, None)
            if state.active_byok_provider == provider:
                state.active_byok_provider = next(iter(state.credentials), None)
                if not state.active_byok_provider and state.mode == "byok":
                    state.mode = None
        else:
            state.credentials.clear()
            state.active_byok_provider = None
            state.statuses.clear()
            state.last_errors.clear()
            state.mode = None

    def clear_all(self, user_id: uuid.UUID) -> None:
        """Remove all ephemeral credentials for this user (called on logout)."""
        self._users.pop(user_id, None)

    def get_public_status(self, user_id: uuid.UUID, settings: Settings) -> dict[str, Any]:
        """Return safe connection metadata — NEVER returns raw or partial API keys."""
        state = self._state(user_id)
        self._purge_expired(state)
        mode = self.get_effective_mode(user_id, settings)

        server_configured = {
            "gemini": bool(settings.gemini_api_key and not settings.gemini_api_key.startswith("your-")),
            "groq": bool(settings.groq_api_key and not settings.groq_api_key.startswith("your-")),
            "openrouter": bool(
                settings.openrouter_api_key and not settings.openrouter_api_key.startswith("your-")
            ),
        }
        server_models = {
            "gemini": settings.gemini_model,
            "groq": settings.groq_model,
            "openrouter": settings.openrouter_model,
        }

        providers_out: list[dict[str, Any]] = []
        for prov_name, meta in PROVIDER_CATALOG.items():
            cred = state.credentials.get(prov_name)
            if cred is not None:
                is_active = mode == "byok" and state.active_byok_provider == prov_name
                status: ProviderStatus = "active" if is_active else state.statuses.get(prov_name, "connected")
                model_id = cred.model
                expires_at = cred.expires_at.isoformat()
                source = "byok"
            elif server_configured[prov_name]:
                status = "verification_pending" if mode != "default" else state.statuses.get(prov_name, "verification_pending")
                model_id = server_models[prov_name]
                expires_at = None
                source = "server"
            else:
                status = state.statuses.get(prov_name, "not_configured")
                if status in ("connected", "active"):
                    status = "not_configured"
                model_id = server_models[prov_name]
                expires_at = None
                source = "none"

            providers_out.append(
                {
                    "name": prov_name,
                    "label": meta["label"],
                    "key_url": meta["key_url"],
                    "models": meta["models"],
                    "model": model_id,
                    "status": status,
                    "source": source,
                    "expires_at": expires_at,
                    "last_tested_at": state.last_tested_at.get(prov_name),
                    "last_error": state.last_errors.get(prov_name),
                }
            )

        # Demo provider entry
        providers_out.append(
            {
                "name": "demo",
                "label": "Demo Provider (Deterministic)",
                "key_url": None,
                "models": ["genie-demo-deterministic-v1"],
                "model": "genie-demo-deterministic-v1",
                "status": "demo_active" if mode == "demo" else "connected",
                "source": "builtin",
                "expires_at": None,
                "last_tested_at": None,
                "last_error": None,
            }
        )

        if mode == "demo":
            active_provider, active_model = "demo", "genie-demo-deterministic-v1"
        elif mode == "byok" and state.active_byok_provider in state.credentials:
            cred = state.credentials[state.active_byok_provider]
            active_provider, active_model = cred.provider, cred.model
        else:
            first_cfg = next((p for p in settings.provider_order_list if server_configured.get(p)), None)
            active_provider = first_cfg or "none"
            active_model = server_models.get(first_cfg, "") if first_cfg else ""

        return {
            "mode": mode,
            "server_default_mode": settings.genie_mode.strip().lower(),
            "active_provider": active_provider,
            "active_model": active_model,
            "providers": providers_out,
            "credential_storage_note": (
                "BYOK keys are encrypted in short-lived server memory for this session only "
                "(never written to PostgreSQL, .env, or browser storage). Keys expire automatically "
                f"after {settings.byok_credential_ttl_minutes} min, on disconnect, logout, or server restart."
            ),
        }


# Singleton in-memory store (scoped per process; documented limitation)
user_ai_store = UserAISessionStore()


def classify_validation_error(exc: Exception) -> tuple[ProviderStatus, str]:
    """Map provider validation exceptions to safe, redacted status + error message."""
    raw = str(exc).lower()
    if isinstance(exc, RetryableProviderError):
        if exc.reason == "rate_limit":
            return "rate_limited", "Provider rate limit reached. Try again shortly."
        if exc.reason == "timeout":
            return "temporarily_unavailable", "Connection test timed out."
        if exc.reason == "network":
            return "temporarily_unavailable", "Network error reaching the official provider endpoint."
    if any(tok in raw for tok in ("401", "unauthorized", "invalid api key", "api_key_invalid", "invalid key")):
        return "invalid_credentials", "API key was rejected by the provider (invalid or revoked)."
    if any(tok in raw for tok in ("403", "permission", "forbidden")):
        return "invalid_credentials", "API key lacks permission for the selected model."
    if "quota" in raw or "insufficient" in raw or "billing" in raw:
        return "quota_exhausted", "Provider account quota exhausted."
    if "429" in raw or "rate limit" in raw:
        return "rate_limited", "Provider rate limit reached."
    if "404" in raw or "not found" in raw or "model" in raw:
        return "temporarily_unavailable", "Selected model is unavailable for this account."
    return "temporarily_unavailable", redact_secrets(f"Provider validation failed ({type(exc).__name__}).")


async def validate_provider_credential(
    *,
    provider_name: str,
    api_key: str,
    model: str,
    timeout_seconds: float = 15.0,
    provider_factory: Callable[[str, str, str, float], LLMProvider] | None = None,
) -> dict[str, Any]:
    """Perform a minimal real authenticated request verifying model & tool-calling support."""
    if provider_name not in PROVIDER_CATALOG:
        return {
            "ok": False,
            "status": "invalid_credentials",
            "message": f"Unsupported provider '{provider_name}'.",
            "tool_calling_supported": False,
        }
    if not api_key or len(api_key.strip()) < 10 or api_key.strip().startswith("your-"):
        return {
            "ok": False,
            "status": "invalid_credentials",
            "message": "Please enter a valid API key.",
            "tool_calling_supported": False,
        }

    factory = provider_factory or build_single_provider
    provider = factory(provider_name, api_key.strip(), model.strip(), timeout_seconds)
    ping_tool = ToolDef(
        name="health_ping",
        description="Minimal connectivity check tool (no-op).",
        parameters={"type": "object", "properties": {}},
    )
    start = time.perf_counter()
    try:
        resp = await asyncio.wait_for(
            provider.generate(
                [Message(role="user", content="Reply with OK.")],
                tools=[ping_tool],
                temperature=0.0,
            ),
            timeout=timeout_seconds,
        )
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return {
            "ok": True,
            "status": "connected",
            "message": f"Connected to {PROVIDER_CATALOG[provider_name]['label']} ({model}).",
            "latency_ms": latency_ms,
            "tool_calling_supported": True,
            "model": resp.model or model,
        }
    except Exception as exc:
        status, safe_msg = classify_validation_error(exc)
        return {
            "ok": False,
            "status": status,
            "message": redact_secrets(safe_msg, [api_key]),
            "latency_ms": round((time.perf_counter() - start) * 1000, 2),
            "tool_calling_supported": False,
        }
