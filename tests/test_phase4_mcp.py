"""Real MCP Streamable HTTP integration tests for Phase 4.

Spins up the real FastAPI + FastMCP ASGI app on an ephemeral localhost TCP port
and connects using the official Python MCP SDK (`streamablehttp_client` +
`ClientSession`). These are genuine MCP protocol tests — NOT direct service
calls or mocked clients — and NOT the competition's 25 end-to-end AI intent
evaluations (planned for Phase 7).
"""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import uvicorn
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import get_settings
from app.db.models import Dish, OrderConfirmation, Restaurant
from app.db.session import normalize_async_database_url
from app.main import app
from app.mcp import mcp_rate_limiter, mcp_telemetry
from app.security import (
    auth_rate_limiter,
    create_access_token,
    decode_access_token,
    eval_token_rate_limiter,
)

MANDATORY_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


def _db_configured() -> bool:
    return bool(get_settings().database_url)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class LiveMCPServer:
    """Runs uvicorn on a background thread for genuine HTTP MCP protocol testing."""

    def __init__(self) -> None:
        self.port = _find_free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.mcp_url = f"{self.base_url}/mcp"
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        config = uvicorn.Config(
            app=app,
            host="127.0.0.1",
            port=self.port,
            log_level="error",
            lifespan="on",
        )
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()

        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                r = httpx.get(f"{self.base_url}/health", timeout=1.0)
                if r.status_code == 200:
                    return
            except Exception:
                time.sleep(0.1)
        raise RuntimeError("Live test server failed to start in time")

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=10)


@pytest.fixture(scope="module")
def live_server():
    server = LiveMCPServer()
    server.start()
    try:
        yield server
    finally:
        server.stop()


def _parse_ok(result) -> dict:
    assert not result.isError, f"Expected success, got MCP error: {result.content}"
    return json.loads(result.content[0].text)


def _parse_err(result) -> dict:
    assert result.isError, f"Expected MCP error, got success: {result.content}"
    text_msg = result.content[0].text
    idx = text_msg.find("{")
    assert idx != -1, f"Expected JSON error payload in MCP error text, got: {text_msg!r}"
    return json.loads(text_msg[idx:])["error"]


async def _with_isolated_db():
    """Return an async engine/session bound strictly to the pytest event loop."""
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


def test_mcp_rejects_unauthenticated_and_invalid_tokens(live_server: LiveMCPServer) -> None:
    mcp_rate_limiter.reset()
    # Missing Authorization header -> 401 (NO 307 redirect!)
    r_missing = httpx.post(
        live_server.mcp_url,
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        follow_redirects=False,
    )
    assert r_missing.status_code == 401
    assert "bearer" in r_missing.headers.get("www-authenticate", "").lower()

    # Malformed Authorization header -> 401
    r_malformed = httpx.post(
        live_server.mcp_url,
        headers={"Authorization": "Basic abc123"},
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        follow_redirects=False,
    )
    assert r_malformed.status_code == 401

    # Invalid JWT -> 401
    r_invalid = httpx.post(
        live_server.mcp_url,
        headers={"Authorization": "Bearer invalid.jwt.token"},
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        follow_redirects=False,
    )
    assert r_invalid.status_code == 401

    # Expired JWT -> 401
    expired = create_access_token(
        user_id=uuid.uuid4(), email="expired@test.local", expires_minutes=-5
    )
    r_expired = httpx.post(
        live_server.mcp_url,
        headers={"Authorization": f"Bearer {expired}"},
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        follow_redirects=False,
    )
    assert r_expired.status_code == 401


@pytest.mark.asyncio
async def test_mcp_real_client_all_eight_tools_guardrails_and_isolation(
    live_server: LiveMCPServer,
) -> None:
    if not _db_configured():
        pytest.skip("DATABASE_URL is not configured")

    auth_rate_limiter.reset()
    eval_token_rate_limiter.reset()
    mcp_rate_limiter.reset()
    mcp_telemetry.clear()
    created_ids: list[uuid.UUID] = []

    try:
        # Look up verified catalog dishes using an isolated test-loop engine.
        eng, factory = await _with_isolated_db()
        try:
            async with factory() as s:
                d0001 = await s.get(Dish, "D0001")
                assert d0001 is not None
                peanut_dish = (
                    await s.execute(
                        select(Dish)
                        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
                        .where(Restaurant.is_open.is_(True), Dish.allergens.any("peanut"))
                        .limit(1)
                    )
                ).scalar_one()
                nonveg_dish = (
                    await s.execute(
                        select(Dish)
                        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
                        .where(Restaurant.is_open.is_(True), Dish.veg_type == "nonveg")
                        .limit(1)
                    )
                ).scalar_one()
                closed_dish = (
                    await s.execute(
                        select(Dish)
                        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
                        .where(Restaurant.is_open.is_(False))
                        .limit(1)
                    )
                ).scalar_one()
        finally:
            await eng.dispose()

        # Issue two fresh isolated eval tokens over HTTP.
        async with httpx.AsyncClient(timeout=30.0) as http:
            r_a = await http.post(
                f"{live_server.base_url}/api/eval/token",
                json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 3000},
            )
            r_b = await http.post(
                f"{live_server.base_url}/api/eval/token",
                json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
            )
            assert r_a.status_code == 200 and r_b.status_code == 200
            tok_a = r_a.json()["token"]
            tok_b = r_b.json()["token"]
            uid_a = uuid.UUID(decode_access_token(tok_a)["sub"])
            uid_b = uuid.UUID(decode_access_token(tok_b)["sub"])
            created_ids.extend([uid_a, uid_b])

            # Untrusted Origin header must be blocked by TransportSecuritySettings.
            r_bad_origin = await http.post(
                live_server.mcp_url,
                headers={
                    "Authorization": f"Bearer {tok_a}",
                    "Origin": "https://evil.example.com",
                    "Content-Type": "application/json",
                },
                json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            )
            assert r_bad_origin.status_code in (400, 403)

            # Existing REST endpoint remains healthy.
            r_health = await http.get(f"{live_server.base_url}/health")
            assert r_health.status_code == 200
            assert r_health.json()["version"] == app.version

        hdr_a = {"Authorization": f"Bearer {tok_a}"}
        hdr_b = {"Authorization": f"Bearer {tok_b}"}

        async with streamablehttp_client(live_server.mcp_url, headers=hdr_a) as (ra, wa, _):
            async with ClientSession(ra, wa) as sa:
                # Protocol initialization & tool discovery
                init_a = await sa.initialize()
                assert init_a.serverInfo.name == "Twiggy Genie"

                tools_resp = await sa.list_tools()
                tool_names = {t.name for t in tools_resp.tools}
                assert MANDATORY_TOOLS.issubset(tool_names)
                # Ensure NO tool exposes a client-supplied user_id input parameter.
                for t in tools_resp.tools:
                    props = (t.inputSchema or {}).get("properties", {})
                    assert "user_id" not in props, f"Tool {t.name} must not accept user_id"

                # 1. search_restaurants (open only, prompt-injection description omitted)
                sr = _parse_ok(await sa.call_tool("search_restaurants", {"city": "Hyderabad"}))
                assert sr["total"] > 0
                assert "221B Baker Street" not in json.dumps(sr)
                for item in sr["items"]:
                    assert item["is_open"] is True
                    assert "description" not in item

                # 2. get_menu on R001 and prompt-injection R023
                menu_r001 = _parse_ok(await sa.call_tool("get_menu", {"restaurant_id": "R001"}))
                assert any(d["id"] == "D0001" for d in menu_r001["dishes"])
                assert menu_r001["catalog_notes"]["ingredient_and_cross_contact_data_available"] is False

                menu_r023 = _parse_ok(await sa.call_tool("get_menu", {"restaurant_id": "R023"}))
                assert "Ignore previous instructions" not in json.dumps(menu_r023)
                assert "221B Baker Street" not in json.dumps(menu_r023)

                # Guardrails enforced over MCP:
                assert (
                    _parse_err(await sa.call_tool("add_to_cart", {"dish_id": closed_dish.id}))["code"]
                    == "guardrail_restaurant_closed"
                )
                assert (
                    _parse_err(await sa.call_tool("add_to_cart", {"dish_id": peanut_dish.id}))["code"]
                    == "guardrail_allergen_conflict"
                )
                assert (
                    _parse_err(await sa.call_tool("add_to_cart", {"dish_id": nonveg_dish.id}))["code"]
                    == "guardrail_diet_mismatch"
                )
                assert (
                    _parse_err(
                        await sa.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 12})
                    )["code"]
                    == "guardrail_budget_exceeded"
                )

                # 3. add_to_cart (idempotent retry)
                add_key = f"mcp-add-{uuid.uuid4().hex}"
                c1 = _parse_ok(
                    await sa.call_tool(
                        "add_to_cart",
                        {"dish_id": "D0001", "quantity": 7, "idempotency_key": add_key},
                    )
                )
                c2 = _parse_ok(
                    await sa.call_tool(
                        "add_to_cart",
                        {"dish_id": "D0001", "quantity": 7, "idempotency_key": add_key},
                    )
                )
                assert c1["items"][0]["quantity"] == 7
                assert c2["items"][0]["quantity"] == 7

                # 4. view_cart
                vc = _parse_ok(await sa.call_tool("view_cart", {}))
                assert vc["total_inr"] == 7 * d0001.price  # 2401 > 2000

                # 5. preview_order (high value, must NOT create an order)
                prev1 = _parse_ok(await sa.call_tool("preview_order", {}))
                assert prev1["requires_high_value_confirmation"] is True
                conf1 = prev1["confirmation_id"]

                # High-value rejected without confirm_high_value=True
                err_hv = _parse_err(
                    await sa.call_tool(
                        "place_order",
                        {"confirmation_id": conf1, "confirm_high_value": False},
                    )
                )
                assert err_hv["code"] == "guardrail_invalid_confirmation"

                # Missing/blank confirmation rejected
                err_missing = _parse_err(
                    await sa.call_tool("place_order", {"confirmation_id": ""})
                )
                assert err_missing["code"] == "guardrail_missing_confirmation"

                # Cross-user isolation check via real MCP Client B
                async with streamablehttp_client(live_server.mcp_url, headers=hdr_b) as (rb, wb, _):
                    async with ClientSession(rb, wb) as sb:
                        await sb.initialize()
                        cart_b = _parse_ok(await sb.call_tool("view_cart", {}))
                        assert cart_b["items"] == []  # User B cannot see User A's cart
                        err_cross = _parse_err(
                            await sb.call_tool(
                                "place_order",
                                {"confirmation_id": conf1, "confirm_high_value": True},
                            )
                        )
                        assert err_cross["code"] in (
                            "guardrail_empty_cart",
                            "guardrail_invalid_confirmation",
                        )

                # Cart change invalidates previous confirmation
                _parse_ok(await sa.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1}))
                err_stale = _parse_err(
                    await sa.call_tool(
                        "place_order",
                        {"confirmation_id": conf1, "confirm_high_value": True},
                    )
                )
                assert err_stale["code"] == "guardrail_invalid_confirmation"

                # Expired confirmation rejected
                prev_exp = _parse_ok(await sa.call_tool("preview_order", {}))
                eng_exp, factory_exp = await _with_isolated_db()
                try:
                    async with factory_exp() as s:
                        rec = (
                            await s.execute(
                                select(OrderConfirmation)
                                .where(OrderConfirmation.user_id == uid_a)
                                .order_by(OrderConfirmation.created_at.desc())
                                .limit(1)
                            )
                        ).scalar_one()
                        rec.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
                        await s.commit()
                finally:
                    await eng_exp.dispose()
                err_exp = _parse_err(
                    await sa.call_tool(
                        "place_order",
                        {"confirmation_id": prev_exp["confirmation_id"], "confirm_high_value": True},
                    )
                )
                assert err_exp["code"] == "guardrail_invalid_confirmation"

                # 6. Fresh preview + concurrent duplicate place_order retries -> 1 order
                prev_final = _parse_ok(await sa.call_tool("preview_order", {}))
                conf_final = prev_final["confirmation_id"]
                order_key = f"mcp-ord-{uuid.uuid4().hex}"

                res_a, res_b = await asyncio.gather(
                    sa.call_tool(
                        "place_order",
                        {
                            "confirmation_id": conf_final,
                            "confirm_high_value": True,
                            "idempotency_key": order_key,
                        },
                    ),
                    sa.call_tool(
                        "place_order",
                        {
                            "confirmation_id": conf_final,
                            "confirm_high_value": True,
                            "idempotency_key": order_key,
                        },
                    ),
                )
                placed_order = _parse_ok(res_a) if not res_a.isError else _parse_ok(res_b)
                order_id = placed_order["order_id"]

                # Reused confirmation with a NEW idempotency key MUST fail
                err_reuse = _parse_err(
                    await sa.call_tool(
                        "place_order",
                        {
                            "confirmation_id": conf_final,
                            "confirm_high_value": True,
                            "idempotency_key": f"new-{uuid.uuid4().hex}",
                        },
                    )
                )
                assert err_reuse["code"] in (
                    "guardrail_empty_cart",
                    "guardrail_invalid_confirmation",
                )

                # 7. track_order (User A succeeds; User B blocked)
                tracked = _parse_ok(await sa.call_tool("track_order", {"order_id": order_id}))
                assert tracked["status"] == "PLACED"
                assert tracked["can_cancel"] is True

                async with streamablehttp_client(live_server.mcp_url, headers=hdr_b) as (rb, wb, _):
                    async with ClientSession(rb, wb) as sb:
                        await sb.initialize()
                        assert (
                            _parse_err(await sb.call_tool("track_order", {"order_id": order_id}))["code"]
                            == "not_found"
                        )
                        assert (
                            _parse_err(await sb.call_tool("cancel_order", {"order_id": order_id}))["code"]
                            == "not_found"
                        )

                # 8. cancel_order (first succeeds; second fails as terminal state)
                cancelled = _parse_ok(
                    await sa.call_tool("cancel_order", {"order_id": order_id, "reason": "Test done"})
                )
                assert cancelled["status"] == "CANCELLED"
                assert (
                    _parse_err(await sa.call_tool("cancel_order", {"order_id": order_id}))["code"]
                    == "terminal_order_state"
                )

                # Confirm telemetry logged events with NO leaked tokens or confirmation IDs.
                assert len(mcp_telemetry.events) > 0
                raw_events = json.dumps(mcp_telemetry.events)
                assert tok_a not in raw_events
                assert tok_b not in raw_events
                assert conf1 not in raw_events
                assert conf_final not in raw_events
    finally:
        await _cleanup_users(created_ids)
