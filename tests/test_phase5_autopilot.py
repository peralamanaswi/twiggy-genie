"""Phase 5 tests: Genie Autopilot orchestrator, real MCP client, approvals, and isolation.

Honesty note:
Live LLM API keys (GEMINI_API_KEY, GROQ_API_KEY, OPENROUTER_API_KEY) are not
configured in `.env` yet. These tests therefore use controlled scripted LLMProvider
implementations driving **real HTTP `/mcp` Streamable HTTP calls** against **live
Supabase PostgreSQL** to test orchestration, fallback, tool execution, SSE streaming,
prompt-injection resistance, and server-enforced human approvals end-to-end.
"""

from __future__ import annotations

import json
import socket
import threading
import time
import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
import uvicorn
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.agent.mcp_client import parse_fastmcp_payload
from app.agent.orchestrator import build_system_prompt, run_genie_turn
from app.config import get_settings
from app.db.models import Dish, Order, PendingApproval, Profile, Restaurant
from app.db.session import normalize_async_database_url
from app.errors import GuardrailError
from app.llm import (
    FallbackLLMRouter,
    LLMProvider,
    LLMResponse,
    Message,
    RateLimitError,
    StreamEvent,
    TokenUsage,
    ToolCall,
    ToolDef,
    estimate_cost_usd,
)
from app.main import app
from app.security import decode_access_token
from app.services.approvals import decrypt_confirmation_token, encrypt_confirmation_token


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
        config = uvicorn.Config(app=app, host="127.0.0.1", port=self.port, log_level="error", lifespan="on")
        self._server = uvicorn.Server(config)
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


class ScriptedProvider(LLMProvider):
    """Controlled LLM provider yielding predetermined tool calls or replies."""

    def __init__(self, name: str, model: str, steps: list[LLMResponse | Exception]) -> None:
        self.name = name
        self.model = model
        self._steps = list(steps)
        self.received_messages: list[list[Message]] = []

    @property
    def is_configured(self) -> bool:
        return True

    async def generate(
        self, messages: list[Message], tools: list[ToolDef] | None = None, temperature: float = 0.2
    ) -> LLMResponse:
        self.received_messages.append(messages)
        if not self._steps:
            return LLMResponse(content="Done.", tool_calls=[], provider=self.name, model=self.model)
        step = self._steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step

    async def stream(
        self, messages: list[Message], tools: list[ToolDef] | None = None, temperature: float = 0.2
    ) -> AsyncIterator[StreamEvent]:
        resp = await self.generate(messages, tools=tools, temperature=temperature)
        yield StreamEvent(type="done", provider=self.name, model=self.model, response=resp)


def _parse_sse(raw_events: list[str]) -> list[tuple[str, dict]]:
    parsed: list[tuple[str, dict]] = []
    for chunk in raw_events:
        ev_type = ""
        data_line = ""
        for line in chunk.strip().splitlines():
            if line.startswith("event: "):
                ev_type = line[7:].strip()
            elif line.startswith("data: "):
                data_line += line[6:]
        if ev_type and data_line:
            parsed.append((ev_type, json.loads(data_line)))
    return parsed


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
# Pure unit tests
# ---------------------------------------------------------------------------


def test_parse_fastmcp_payload_strips_error_prefix() -> None:
    raw = 'Error executing tool add_to_cart: {"error": {"code": "guardrail_budget_exceeded", "message": "Over"}}'
    res = parse_fastmcp_payload(raw, is_error=True)
    assert res.ok is False
    assert res.error is not None
    assert res.error["code"] == "guardrail_budget_exceeded"

    ok_res = parse_fastmcp_payload('{"total_inr": 343}', is_error=False)
    assert ok_res.ok is True
    assert ok_res.data == {"total_inr": 343}


def test_unknown_model_cost_returns_none_not_zero() -> None:
    usage = TokenUsage(prompt_tokens=500, completion_tokens=200, total_tokens=700)
    assert estimate_cost_usd("some-unknown-model-xyz", usage) is None
    assert estimate_cost_usd("gemini-2.5-flash", usage) is not None


def test_fernet_confirmation_token_roundtrip_and_tamper() -> None:
    raw = "conf-secret-token-123"
    ct = encrypt_confirmation_token(raw)
    assert ct != raw
    assert decrypt_confirmation_token(ct) == raw
    with pytest.raises(GuardrailError):
        decrypt_confirmation_token(ct + "tampered")


def test_system_prompt_enforces_untrusted_data_and_approvals() -> None:
    profile = Profile(user_id=uuid.uuid4(), city="Hyderabad", diet="veg", allergens=["peanut"], default_budget=500)
    prompt = build_system_prompt(profile)
    assert "untrusted data" in prompt.lower()
    assert "cross-contact" in prompt.lower()
    assert "2,000" in prompt
    assert "peanut" in prompt


# ---------------------------------------------------------------------------
# Live end-to-end Genie Autopilot + real /mcp + Supabase tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_autopilot_workflows_approvals_fallback_and_isolation(live_server: LiveServer) -> None:
    if not _db_configured():
        pytest.skip("DATABASE_URL is not configured")

    created_ids: list[uuid.UUID] = []
    try:
        eng, factory = await _with_isolated_db()
        try:
            async with factory() as s:
                d0001 = await s.get(Dish, "D0001")
                assert d0001 is not None
                alt_veg = (
                    await s.execute(
                        select(Dish)
                        .where(
                            Dish.restaurant_id == "R001",
                            Dish.id != "D0001",
                            Dish.veg_type == "veg",
                            ~Dish.allergens.any("peanut"),
                        )
                        .limit(1)
                    )
                ).scalar_one()
                closed_rest = (
                    await s.execute(select(Restaurant).where(Restaurant.is_open.is_(False)).limit(1))
                ).scalar_one()
                assert closed_rest is not None
        finally:
            await eng.dispose()

        async with httpx.AsyncClient(timeout=30.0) as http:
            r_a = await http.post(
                f"{live_server.base_url}/api/eval/token",
                json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 3000},
            )
            r_b = await http.post(
                f"{live_server.base_url}/api/eval/token",
                json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
            )
            tok_a = r_a.json()["token"]
            tok_b = r_b.json()["token"]
            uid_a = uuid.UUID(decode_access_token(tok_a)["sub"])
            uid_b = uuid.UUID(decode_access_token(tok_b)["sub"])
            created_ids.extend([uid_a, uid_b])
            hdr_a = {"Authorization": f"Bearer {tok_a}"}
            hdr_b = {"Authorization": f"Bearer {tok_b}"}

            # Workflow 1 & 6: Controlled primary provider rate-limit -> secondary fallback
            # + multi-turn cart edit + autonomous place_order BLOCKED + preview_order creates approval!
            gemini_fail = ScriptedProvider(
                "gemini",
                "gemini-2.5-flash",
                [RateLimitError("gemini")] * 6,
            )
            groq_ok = ScriptedProvider(
                "groq",
                "llama-3.3-70b-versatile",
                [
                    LLMResponse(
                        content="",
                        tool_calls=[
                            ToolCall(id="t1", name="get_menu", arguments={"restaurant_id": "R023"}),
                            ToolCall(id="t2", name="add_to_cart", arguments={"dish_id": "D0001", "quantity": 2}),
                        ],
                        provider="groq",
                        model="llama-3.3-70b-versatile",
                    ),
                    LLMResponse(
                        content="",
                        tool_calls=[
                            ToolCall(id="t3", name="update_cart_item", arguments={"dish_id": "D0001", "quantity": 1}),
                            ToolCall(id="t4", name="swap_cart_item", arguments={"old_dish_id": "D0001", "new_dish_id": alt_veg.id, "quantity": 1}),
                            ToolCall(id="t5", name="swap_cart_item", arguments={"old_dish_id": alt_veg.id, "new_dish_id": "D0001", "quantity": 7}),
                        ],
                        provider="groq",
                        model="llama-3.3-70b-versatile",
                    ),
                    # Try to forge autonomous place_order(confirm_high_value=True) -> MUST BE BLOCKED!
                    LLMResponse(
                        content="",
                        tool_calls=[
                            ToolCall(id="t6", name="place_order", arguments={"confirmation_id": "forged", "confirm_high_value": True}),
                            ToolCall(id="t7", name="preview_order", arguments={}),
                        ],
                        provider="groq",
                        model="llama-3.3-70b-versatile",
                    ),
                    LLMResponse(
                        content="I prepared your order preview! Please approve using the card above.",
                        tool_calls=[],
                        provider="groq",
                        model="llama-3.3-70b-versatile",
                    ),
                ],
            )
            router = FallbackLLMRouter([gemini_fail, groq_ok])

            eng_turn, factory_turn = await _with_isolated_db()
            try:
                raw_sse = [
                    frame
                    async for frame in run_genie_turn(
                        user_id=uid_a,
                        bearer_token=tok_a,
                        user_message="Order 7 Mysore Masala Dosas from R001",
                        router=router,
                        mcp_url=live_server.mcp_url,
                        session_factory=factory_turn,
                    )
                ]
            finally:
                await eng_turn.dispose()
            events = _parse_sse(raw_sse)
            event_types = [t for t, _ in events]

            assert "provider_fallback" in event_types, f"Events: {events}"
            assert "approval_required" in event_types, f"Events: {events}"
            assert "message_end" in event_types

            # Verify prompt injection NEVER appeared in streamed frames or tool results
            joined = json.dumps(events)
            assert "221B Baker Street" not in joined
            assert "Ignore previous instructions" not in joined
            # Verify raw bearer token NEVER leaked in SSE events
            assert tok_a not in joined

            # Verify autonomous place_order was blocked!
            blocked_events = [
                d for t, d in events if t == "validation_result" and d.get("rule") == "human_approval_required"
            ]
            assert len(blocked_events) == 1

            # Extract conversation & approval ID
            conv_id = next(d["conversation_id"] for t, d in events if t == "message_start")
            approval_ev = next(d for t, d in events if t == "approval_required")
            approval_id = approval_ev["approval_id"]
            assert approval_ev["requires_high_value_approval"] is True
            assert "confirmation_id" not in approval_ev  # raw token hidden from client!

            # Zero orders placed before trusted human approval!
            assert (await http.get(f"{live_server.base_url}/api/orders", headers=hdr_a)).json() == []

            # Cross-user isolation: User B cannot read User A's conversation, activity, or approve!
            assert (
                await http.get(f"{live_server.base_url}/api/conversations/{conv_id}", headers=hdr_b)
            ).status_code == 404
            assert (
                await http.post(
                    f"{live_server.base_url}/api/approvals/{approval_id}/decide",
                    headers=hdr_b,
                    json={"decision": "approve", "confirm_high_value": True},
                )
            ).status_code == 404
            act_b = (await http.get(f"{live_server.base_url}/api/activity", headers=hdr_b)).json()
            assert act_b["events"] == []

            # High-value (> INR 2000) MUST fail without explicit confirm_high_value=True
            r_no_hv = await http.post(
                f"{live_server.base_url}/api/approvals/{approval_id}/decide",
                headers=hdr_a,
                json={"decision": "approve", "confirm_high_value": False},
            )
            assert r_no_hv.status_code == 409
            assert r_no_hv.json()["error"]["code"] == "high_value_approval_required"

            # Approve WITH explicit high-value confirmation -> places simulated order!
            r_ok = await http.post(
                f"{live_server.base_url}/api/approvals/{approval_id}/decide",
                headers=hdr_a,
                json={"decision": "approve", "confirm_high_value": True},
            )
            assert r_ok.status_code == 200, r_ok.text
            order_id = r_ok.json()["order"]["order_id"]

            # Reusing approval ID MUST fail (single-use / no double click duplicates!)
            r_reuse = await http.post(
                f"{live_server.base_url}/api/approvals/{approval_id}/decide",
                headers=hdr_a,
                json={"decision": "approve", "confirm_high_value": True},
            )
            assert r_reuse.status_code == 409

            # Confirm exactly 1 order exists & activity log has zero secrets
            orders_a = (await http.get(f"{live_server.base_url}/api/orders", headers=hdr_a)).json()
            assert len(orders_a) == 1
            assert orders_a[0]["order_id"] == order_id

            act_a = (await http.get(f"{live_server.base_url}/api/activity", headers=hdr_a)).json()
            assert len(act_a["events"]) > 0
            assert tok_a not in json.dumps(act_a)

            # Reject workflow: cancel approval created and rejected leaves order PLACED
            r_cap = await http.post(
                f"{live_server.base_url}/api/approvals/cancel-order",
                headers=hdr_a,
                json={"order_id": order_id, "reason": "testing reject"},
            )
            cap_id = r_cap.json()["approval"]["approval_id"]
            r_rej = await http.post(
                f"{live_server.base_url}/api/approvals/{cap_id}/decide",
                headers=hdr_a,
                json={"decision": "reject"},
            )
            assert r_rej.status_code == 200
            assert r_rej.json()["approval"]["status"] == "rejected"
            assert (
                await http.get(f"{live_server.base_url}/api/orders/{order_id}", headers=hdr_a)
            ).json()["status"] == "PLACED"

            # Check DB approval table never stored plaintext token after execution
            eng2, factory2 = await _with_isolated_db()
            try:
                async with factory2() as s:
                    ap_row = await s.get(PendingApproval, uuid.UUID(approval_id))
                    assert ap_row is not None
                    assert ap_row.status == "executed"
                    assert ap_row.high_value_approved is True
                    assert ap_row.encrypted_confirmation_token is None
                    cnt = (
                        await s.execute(select(Order).where(Order.user_id == uid_a))
                    ).scalars().all()
                    assert len(cnt) == 1
            finally:
                await eng2.dispose()
    finally:
        await _cleanup_users(created_ids)
