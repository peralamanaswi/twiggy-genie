"""Tests for Demo Mode (real MCP + Supabase) and Genie AI Connect (BYOK security).

Honesty note:
Live external LLM API keys are not populated in `.env`. Provider validation tests
use controlled mock providers. Demo Mode tests run end-to-end against **real HTTP
`/mcp` Streamable HTTP** and **live Supabase PostgreSQL**.
"""

from __future__ import annotations

import json
import socket
import threading
import time
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import uvicorn
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.agent.orchestrator import run_genie_turn
from app.config import get_settings
from app.db.session import normalize_async_database_url
from app.llm import (
    DemoLLMProvider,
    LLMProvider,
    LLMResponse,
    Message,
    RateLimitError,
    StreamEvent,
    ToolDef,
    UserAISessionStore,
    user_ai_store,
    validate_provider_credential,
)
from app.main import app
from app.security import decode_access_token


def _db_configured() -> bool:
    return bool(get_settings().database_url)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class LiveServer:
    def __init__(self) -> None:
        self.port = _find_free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.mcp_url = f"{self.base_url}/mcp"
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        cfg = uvicorn.Config(app=app, host="127.0.0.1", port=self.port, log_level="error", lifespan="on")
        self._server = uvicorn.Server(cfg)
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                if httpx.get(f"{self.base_url}/health", timeout=1.0).status_code == 200:
                    return
            except Exception:
                time.sleep(0.1)
        raise RuntimeError("Live server failed to start")

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=10)


@pytest.fixture(scope="module")
def live_server():
    srv = LiveServer()
    srv.start()
    try:
        yield srv
    finally:
        srv.stop()


class MockValidationProvider(LLMProvider):
    name = "gemini"

    def __init__(self, model: str, *, error: Exception | None = None) -> None:
        self.model = model
        self._error = error

    @property
    def is_configured(self) -> bool:
        return True

    async def generate(self, messages: list[Message], tools: list[ToolDef] | None = None, temperature: float = 0.0) -> LLMResponse:
        if self._error:
            raise self._error
        return LLMResponse(content="OK", tool_calls=[], provider=self.name, model=self.model)

    async def stream(self, messages: list[Message], tools: list[ToolDef] | None = None, temperature: float = 0.0) -> AsyncIterator[StreamEvent]:
        resp = await self.generate(messages, tools=tools)
        yield StreamEvent(type="done", provider=self.name, model=self.model, response=resp)


def _parse_sse(raw_events: list[str]) -> list[tuple[str, dict]]:
    out: list[tuple[str, dict]] = []
    for chunk in raw_events:
        ev, data = "", ""
        for line in chunk.strip().splitlines():
            if line.startswith("event: "):
                ev = line[7:].strip()
            elif line.startswith("data: "):
                data += line[6:]
        if ev and data:
            out.append((ev, json.loads(data)))
    return out


async def _with_isolated_db():
    url, args = normalize_async_database_url(get_settings().database_url)
    eng = create_async_engine(url, connect_args=args, poolclass=NullPool)
    return eng, async_sessionmaker(eng, class_=AsyncSession, expire_on_commit=False)


async def _cleanup_users(user_ids: list[uuid.UUID]) -> None:
    if not user_ids:
        return
    eng, factory = await _with_isolated_db()
    try:
        async with factory() as s:
            await s.execute(text("DELETE FROM orders WHERE user_id = ANY(:uids)"), {"uids": user_ids})
            await s.execute(text("DELETE FROM users WHERE id = ANY(:uids)"), {"uids": user_ids})
            await s.commit()
    finally:
        await eng.dispose()


# ---------------------------------------------------------------------------
# DemoLLMProvider unit tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_demo_provider_intents_and_reference_resolution() -> None:
    demo = DemoLLMProvider()
    sys_msg = Message(role="system", content="city=Hyderabad, diet=veg, allergens=peanut, default_budget=500.")

    # 1. Veg under 500 without peanuts in Hyderabad
    r1 = await demo.generate([sys_msg, Message(role="user", content="Find vegetarian food under ₹500 without peanuts in Hyderabad")])
    assert r1.tool_calls[0].name == "search_restaurants"
    assert r1.tool_calls[0].arguments["city"] == "Hyderabad"
    assert r1.tool_calls[0].arguments["diet"] == "veg"
    assert r1.tool_calls[0].arguments["max_price"] == 500
    assert "peanut" in r1.tool_calls[0].arguments["exclude_allergens"]

    # 2. Highly rated + ETA
    r2 = await demo.generate([sys_msg, Message(role="user", content="Show highly rated restaurants within 30 minutes")])
    assert r2.tool_calls[0].arguments["min_rating"] == 4.5
    assert r2.tool_calls[0].arguments["max_eta_minutes"] == 30

    # 3. Jain + spicy
    r3 = await demo.generate([sys_msg, Message(role="user", content="Find spicy Jain food")])
    assert r3.tool_calls[0].arguments["jain_friendly"] is True
    assert r3.tool_calls[0].arguments["diet"] == "jain"

    # 4. Reference resolution: menu -> add two of the first dish
    hist = [
        sys_msg,
        Message(role="user", content="show menu for R001"),
        Message(role="tool", name="get_menu", tool_call_id="1", content=json.dumps({
            "restaurant": {"id": "R001", "name": "Chaat Hub 1", "is_open": True},
            "dishes": [
                {"id": "D0001", "name": "Mysore Masala Dosa", "price": 343},
                {"id": "D0002", "name": "Idli", "price": 120},
            ],
        })),
        Message(role="user", content="Add two of the first dish to my cart"),
    ]
    r4 = await demo.generate(hist)
    assert r4.tool_calls[0].name == "add_to_cart"
    assert r4.tool_calls[0].arguments == {"dish_id": "D0001", "quantity": 2}

    # 5. Preview order & honest unsupported request
    r5 = await demo.generate([sys_msg, Message(role="user", content="preview my order")])
    assert r5.tool_calls[0].name == "preview_order"

    r6 = await demo.generate([sys_msg, Message(role="user", content="write me a poem about rain")])
    assert r6.tool_calls == []
    assert "Demo Mode" in r6.content


# ---------------------------------------------------------------------------
# BYOK credential store & validator security tests
# ---------------------------------------------------------------------------


def test_byok_store_isolation_expiry_and_no_key_leak() -> None:
    store = UserAISessionStore()
    settings = get_settings()
    u_a, u_b = uuid.uuid4(), uuid.uuid4()
    secret_a = "mock-gemini-fixture-key-a-000000000000001"

    # Save verified key for User A
    store.save_verified_credential(
        user_id=u_a, provider="gemini", model="gemini-2.5-flash", api_key=secret_a, ttl_minutes=30
    )
    assert store.get_effective_mode(u_a, settings) == "byok"
    assert store.get_effective_mode(u_b, settings) == "demo"  # isolated!
    assert store.get_active_byok_provider(u_b) is None

    # Public status MUST NOT leak raw key
    pub = json.dumps(store.get_public_status(u_a, settings))
    assert secret_a not in pub

    # Force expiry -> key purged & mode reverted
    store._users[u_a].credentials["gemini"].expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    assert store.get_active_byok_provider(u_a) is None
    assert store.get_effective_mode(u_a, settings) == "demo"

    # Re-add and clear on logout
    store.save_verified_credential(
        user_id=u_a, provider="gemini", model="gemini-2.5-flash", api_key=secret_a, ttl_minutes=30
    )
    store.clear_all(u_a)
    assert store.get_active_byok_provider(u_a) is None


@pytest.mark.asyncio
async def test_byok_validator_handles_success_invalid_rate_limit_and_ssrf() -> None:
    bad_key = "mock-invalid-fixture-key-0001"
    ok_res = await validate_provider_credential(
        provider_name="gemini",
        api_key="mock-valid-fixture-key-0001",
        model="gemini-2.5-flash",
        provider_factory=lambda p, k, m, t: MockValidationProvider(m),
    )
    assert ok_res["ok"] is True
    assert ok_res["status"] == "connected"

    inv_res = await validate_provider_credential(
        provider_name="gemini",
        api_key=bad_key,
        model="gemini-2.5-flash",
        provider_factory=lambda p, k, m, t: MockValidationProvider(m, error=Exception("401 unauthorized invalid api key " + bad_key)),
    )
    assert inv_res["ok"] is False
    assert inv_res["status"] == "invalid_credentials"
    assert bad_key not in inv_res["message"]

    rl_res = await validate_provider_credential(
        provider_name="gemini",
        api_key="mock-ratelimit-fixture-key-0001",
        model="gemini-2.5-flash",
        provider_factory=lambda p, k, m, t: MockValidationProvider(m, error=RateLimitError("gemini")),
    )
    assert rl_res["ok"] is False
    assert rl_res["status"] == "rate_limited"

    ssrf_res = await validate_provider_credential(
        provider_name="evil_custom_host",
        api_key="key-1234567890123",
        model="m",
    )
    assert ssrf_res["ok"] is False


# ---------------------------------------------------------------------------
# Live end-to-end Demo Mode + BYOK API workflow tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_demo_mode_end_to_end_and_byok_api_isolation(live_server: LiveServer) -> None:
    if not _db_configured():
        pytest.skip("DATABASE_URL is not configured")

    created_ids: list[uuid.UUID] = []
    secret_key_a = "mock-byok-fixture-key-a-000000000000001"

    try:
        async with httpx.AsyncClient(timeout=30.0) as http:
            # Unauthenticated BYOK endpoints rejected
            assert (await http.get(f"{live_server.base_url}/api/ai/status")).status_code == 401
            assert (await http.post(f"{live_server.base_url}/api/ai/connect", json={})).status_code == 401

            r_a = await http.post(
                f"{live_server.base_url}/api/eval/token",
                json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
            )
            r_b = await http.post(
                f"{live_server.base_url}/api/eval/token",
                json={"diet": "veg", "allergens": [], "city": "Hyderabad", "budget": 500},
            )
            tok_a, tok_b = r_a.json()["token"], r_b.json()["token"]
            uid_a = uuid.UUID(decode_access_token(tok_a)["sub"])
            uid_b = uuid.UUID(decode_access_token(tok_b)["sub"])
            created_ids.extend([uid_a, uid_b])
            hdr_a = {"Authorization": f"Bearer {tok_a}"}
            hdr_b = {"Authorization": f"Bearer {tok_b}"}

            # Default mode is demo
            st_a = (await http.get(f"{live_server.base_url}/api/ai/status", headers=hdr_a)).json()
            assert st_a["mode"] == "demo"
            assert st_a["active_provider"] == "demo"

            # SSRF check: arbitrary base_url rejected by extra="forbid"
            assert (
                await http.post(
                    f"{live_server.base_url}/api/ai/connect",
                    headers=hdr_a,
                    json={
                        "provider": "openrouter",
                        "model": "google/gemini-2.5-flash",
                        "api_key": secret_key_a,
                        "consent_test_request": True,
                        "base_url": "https://attacker.example.com",
                    },
                )
            ).status_code == 422

            # Consent required
            assert (
                await http.post(
                    f"{live_server.base_url}/api/ai/connect",
                    headers=hdr_a,
                    json={
                        "provider": "gemini",
                        "model": "gemini-2.5-flash",
                        "api_key": secret_key_a,
                        "consent_test_request": False,
                    },
                )
            ).status_code == 400

            # Workflow 2 & 5: Controlled mock validation activates BYOK for User A ONLY
            with patch(
                "app.api.ai_connect.validate_provider_credential",
                new=AsyncMock(return_value={
                    "ok": True,
                    "status": "connected",
                    "message": "Connected to Google Gemini (gemini-2.5-flash).",
                    "latency_ms": 42.0,
                    "tool_calling_supported": True,
                    "model": "gemini-2.5-flash",
                }),
            ):
                r_conn = await http.post(
                    f"{live_server.base_url}/api/ai/connect",
                    headers=hdr_a,
                    json={
                        "provider": "gemini",
                        "model": "gemini-2.5-flash",
                        "api_key": secret_key_a,
                        "consent_test_request": True,
                    },
                )
                assert r_conn.status_code == 200, r_conn.text
                assert secret_key_a not in r_conn.text

            # Isolation: User A is BYOK, User B remains Demo Mode!
            assert (await http.get(f"{live_server.base_url}/api/ai/status", headers=hdr_a)).json()["mode"] == "byok"
            assert (await http.get(f"{live_server.base_url}/api/ai/status", headers=hdr_b)).json()["mode"] == "demo"

            # Mode switch preserves User A's session & switches explicitly to Demo Mode
            r_sw = await http.post(f"{live_server.base_url}/api/ai/mode", headers=hdr_a, json={"mode": "demo"})
            assert r_sw.status_code == 200 and r_sw.json()["mode"] == "demo"

            # Workflow 1: Real Demo Mode turn over live /mcp + Supabase!
            eng_t, factory_t = await _with_isolated_db()
            try:
                raw_add = [
                    f async for f in run_genie_turn(
                        user_id=uid_a,
                        bearer_token=tok_a,
                        user_message="Add D0001 to my cart",
                        mcp_url=live_server.mcp_url,
                        session_factory=factory_t,
                    )
                ]
                evs_add = _parse_sse(raw_add)
                assert any(t == "cart_updated" for t, _ in evs_add), f"Events: {evs_add}"
                conv_id = next(d["conversation_id"] for t, d in evs_add if t == "message_start")
                assert next(d["mode"] for t, d in evs_add if t == "message_start") == "demo"

                raw_prev = [
                    f async for f in run_genie_turn(
                        user_id=uid_a,
                        bearer_token=tok_a,
                        user_message="Preview my order",
                        conversation_id=uuid.UUID(conv_id),
                        mcp_url=live_server.mcp_url,
                        session_factory=factory_t,
                    )
                ]
                evs_prev = _parse_sse(raw_prev)
                approval = next(d for t, d in evs_prev if t == "approval_required")
            finally:
                await eng_t.dispose()

            # Zero orders placed before trusted human approval!
            assert (await http.get(f"{live_server.base_url}/api/orders", headers=hdr_a)).json() == []

            # Approve via trusted endpoint -> simulated order placed!
            r_ok = await http.post(
                f"{live_server.base_url}/api/approvals/{approval['approval_id']}/decide",
                headers=hdr_a,
                json={"decision": "approve", "confirm_high_value": False},
            )
            assert r_ok.status_code == 200 and r_ok.json()["order"]["status"] == "PLACED"

            # Activity events contain zero raw API keys
            act_text = (await http.get(f"{live_server.base_url}/api/activity", headers=hdr_a)).text
            assert secret_key_a not in act_text

            # Logout purges User A's ephemeral BYOK credential immediately
            assert (await http.post(f"{live_server.base_url}/api/auth/logout", headers=hdr_a)).status_code == 200
            assert user_ai_store.get_active_byok_provider(uid_a) is None
    finally:
        user_ai_store.clear_all(created_ids[0]) if created_ids else None
        user_ai_store.clear_all(created_ids[1]) if len(created_ids) > 1 else None
        await _cleanup_users(created_ids)
