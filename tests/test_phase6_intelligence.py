"""Phase 6 tests: Genie Memory, Budget Optimizer, Comparison, Recovery, Explainability & MCP session reuse.

Honesty note:
Live external LLM API keys are still empty in `.env`. Orchestrator recovery tests
use a controlled scripted LLMProvider driving **real HTTP `/mcp`** and **live Supabase PostgreSQL**.
Demo Mode Phase 6 tests use zero external LLM calls and real DB services.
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

from app.agent.orchestrator import run_genie_turn
from app.config import get_settings
from app.db.models import Dish, Order, Restaurant
from app.db.session import normalize_async_database_url
from app.errors import GuardrailError
from app.llm import (
    FallbackLLMRouter,
    LLMProvider,
    LLMResponse,
    Message,
    StreamEvent,
    ToolCall,
    ToolDef,
)
from app.main import app
from app.security import decode_access_token
from app.services.intelligence.explain import build_dish_explanation
from app.services.intelligence.memory import get_active_preferences, update_memory
from app.services.intelligence.recovery import classify_failure, suggest_safe_recovery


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


class ScriptedProvider(LLMProvider):
    name = "mock"

    def __init__(self, model: str, steps: list[LLMResponse]) -> None:
        self.model = model
        self._steps = list(steps)

    @property
    def is_configured(self) -> bool:
        return True

    async def generate(
        self, messages: list[Message], tools: list[ToolDef] | None = None, temperature: float = 0.2
    ) -> LLMResponse:
        if not self._steps:
            return LLMResponse(content="Done.", tool_calls=[], provider=self.name, model=self.model)
        return self._steps.pop(0)

    async def stream(
        self, messages: list[Message], tools: list[ToolDef] | None = None, temperature: float = 0.2
    ) -> AsyncIterator[StreamEvent]:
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
# Pure unit tests
# ---------------------------------------------------------------------------


def test_classify_failure_all_five_classes() -> None:
    assert classify_failure("tool_timeout") == "retryable_transient"
    assert classify_failure("guardrail_restaurant_closed") == "recoverable_business_rule"
    assert classify_failure("guardrail_allergen_conflict") == "recoverable_business_rule"
    assert classify_failure("approval_expired") == "requires_user_approval"
    assert classify_failure("ambiguous_outcome") == "ambiguous_outcome"
    assert classify_failure("unknown_fatal_code") == "permanent"


def test_build_dish_explanation_separates_facts_and_missing_data() -> None:
    exp = build_dish_explanation(
        dish={"id": "D0001", "price": 240, "rating": 4.6, "veg_type": "veg", "jain_friendly": True, "spice_level": 2, "allergens": []},
        restaurant={"id": "R001", "name": "Test Kitchen", "is_open": True},
        user_diet="jain",
        user_allergens=["peanut"],
        budget_inr=300,
        eta_minutes=28,
        max_eta_minutes=35,
        matched_preferences=["Favorite cuisine: South Indian"],
    )
    assert "D0001" in " ".join(exp["verified_facts"])
    assert "₹60 remaining" in " ".join(exp["calculations"])
    assert "Favorite cuisine: South Indian" in exp["user_preferences"]
    joined_missing = " ".join(exp["missing_information"]).lower()
    assert "cross-contact" in joined_missing
    assert "guaranteed" not in joined_missing


# ---------------------------------------------------------------------------
# Live Supabase + API + real /mcp Phase 6 tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_phase6_memory_optimizer_comparison_recovery_and_rls(live_server: LiveServer) -> None:
    if not _db_configured():
        pytest.skip("DATABASE_URL is not configured")

    created_ids: list[uuid.UUID] = []
    try:
        # Locate real unsafe/closed dishes & restaurants in Supabase
        eng, factory = await _with_isolated_db()
        try:
            async with factory() as s:
                # Verify RLS enabled on user_memories
                rls = (
                    await s.execute(
                        text(
                            "SELECT relrowsecurity FROM pg_class c "
                            "JOIN pg_namespace n ON n.oid = c.relnamespace "
                            "WHERE n.nspname = 'public' AND c.relname = 'user_memories'"
                        )
                    )
                ).scalar_one_or_none()
                assert rls is True, "RLS must be enabled on user_memories"

                peanut_dish = (
                    await s.execute(select(Dish).where(Dish.allergens.any("peanut")).limit(1))
                ).scalar_one()
                nonveg_dish = (
                    await s.execute(select(Dish).where(Dish.veg_type == "nonveg").limit(1))
                ).scalar_one()
                safe_veg_dish = (
                    await s.execute(
                        select(Dish)
                        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
                        .where(
                            Restaurant.is_open.is_(True),
                            Dish.veg_type == "veg",
                            ~Dish.allergens.any("peanut"),
                            Dish.price <= 500,
                        )
                        .limit(1)
                    )
                ).scalar_one()
                closed_dish = (
                    await s.execute(select(Dish).where(Dish.restaurant_id == "R013").limit(1))
                ).scalar_one()
        finally:
            await eng.dispose()

        async with httpx.AsyncClient(timeout=30.0) as http:
            # Create isolated User A (veg, peanut allergy, Bengaluru, budget 600) & User B
            r_a = await http.post(
                f"{live_server.base_url}/api/eval/token",
                json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 600},
            )
            r_b = await http.post(
                f"{live_server.base_url}/api/eval/token",
                json={"diet": "nonveg", "allergens": [], "city": "Hyderabad", "budget": 800},
            )
            tok_a, tok_b = r_a.json()["token"], r_b.json()["token"]
            uid_a = uuid.UUID(decode_access_token(tok_a)["sub"])
            uid_b = uuid.UUID(decode_access_token(tok_b)["sub"])
            created_ids.extend([uid_a, uid_b])
            hdr_a = {"Authorization": f"Bearer {tok_a}"}
            hdr_b = {"Authorization": f"Bearer {tok_b}"}

            # 1. Activity metrics before any tool calls -> avg durations must be None (never 0/fake)
            m0 = (await http.get(f"{live_server.base_url}/api/activity/metrics", headers=hdr_a)).json()
            assert m0["avg_tool_duration_ms"] is None
            assert m0["avg_optimization_duration_ms"] is None

            # 2. Genie Memory CRUD, credential rejection, personalization toggle & isolation
            r_cred = await http.patch(
                f"{live_server.base_url}/api/memory",
                headers=hdr_a,
                json={"typical_notes": "my key is AIzaSyDummyFakeKeyValue1234567890"},
            )
            assert r_cred.status_code == 400 or r_cred.status_code == 422

            r_save = await http.patch(
                f"{live_server.base_url}/api/memory",
                headers=hdr_a,
                json={
                    "favorite_cuisines": ["South Indian"],
                    "disliked_terms": ["mushroom"],
                    "preferred_spice_level": 4,
                    "preferred_max_price": 450,
                },
            )
            assert r_save.status_code == 200
            assert r_save.json()["explicit_preferences"]["favorite_cuisines"] == ["South Indian"]

            # User B cannot see User A's memory
            mem_b = (await http.get(f"{live_server.base_url}/api/memory", headers=hdr_b)).json()
            assert mem_b["explicit_preferences"]["favorite_cuisines"] == []

            # Disable personalization -> get_active_preferences returns enabled=False / empty lists
            r_off = await http.patch(
                f"{live_server.base_url}/api/memory",
                headers=hdr_a,
                json={"personalization_enabled": False},
            )
            assert r_off.status_code == 200
            eng2, factory2 = await _with_isolated_db()
            try:
                async with factory2() as s:
                    ap = await get_active_preferences(s, uid_a)
                    assert ap["enabled"] is False
                    assert ap["favorite_cuisines"] == []
            finally:
                await eng2.dispose()

            # Re-enable, place 1 simulated order, then clear memory -> order MUST remain!
            await http.patch(
                f"{live_server.base_url}/api/memory",
                headers=hdr_a,
                json={"personalization_enabled": True},
            )
            await http.post(
                f"{live_server.base_url}/api/cart/items",
                headers={**hdr_a, "Idempotency-Key": "p6-ord-1"},
                json={"dish_id": safe_veg_dish.id, "quantity": 1},
            )
            prev = (await http.post(f"{live_server.base_url}/api/orders/preview", headers=hdr_a, json={})).json()
            ord_res = await http.post(
                f"{live_server.base_url}/api/orders",
                headers={**hdr_a, "Idempotency-Key": "p6-place-1"},
                json={"confirmation_id": prev["confirmation_id"], "confirm_high_value": False},
            )
            assert ord_res.status_code in (200, 201)

            r_clr = await http.delete(f"{live_server.base_url}/api/memory", headers=hdr_a)
            assert r_clr.status_code == 200
            assert r_clr.json()["explicit_preferences"]["favorite_cuisines"] == []
            assert r_clr.json()["observed_order_history"]["order_count"] == 1
            assert len((await http.get(f"{live_server.base_url}/api/orders", headers=hdr_a)).json()) == 1

            # 3. AI Budget Optimizer: bounded search, real prices, single-restaurant, closed & impossible cases
            r_opt = await http.post(
                f"{live_server.base_url}/api/optimizer/budget",
                headers=hdr_a,
                json={"budget_inr": 500, "max_items": 2, "limit": 5},
            )
            assert r_opt.status_code == 200
            opt_data = r_opt.json()
            assert opt_data["combinations_evaluated"] <= 2000
            assert len(opt_data["results"]) > 0
            for combo in opt_data["results"]:
                assert combo["total_inr"] <= 500
                assert combo["restaurant"]["is_open"] is True
                assert combo["total_inr"] + combo["remaining_budget_inr"] == 500
                for it in combo["items"]:
                    assert it["veg_type"] == "veg"
                    assert "peanut" not in it["allergens"]
                    assert "explanation" in it

            r_opt_closed = await http.post(
                f"{live_server.base_url}/api/optimizer/budget",
                headers=hdr_a,
                json={"budget_inr": 500, "max_items": 1, "restaurant_id": "R013"},
            )
            assert r_opt_closed.json()["results"] == []
            assert "closed" in r_opt_closed.json()["message"].lower()

            r_opt_impossible = await http.post(
                f"{live_server.base_url}/api/optimizer/budget",
                headers=hdr_a,
                json={"budget_inr": 1, "max_items": 1},
            )
            assert r_opt_impossible.json()["results"] == []

            # 4. Intelligent Food Comparison: safety gate FIRST + documented weights + no untrusted descriptions
            r_cd = await http.post(
                f"{live_server.base_url}/api/compare/dishes",
                headers=hdr_a,
                json={"dish_ids": [safe_veg_dish.id, peanut_dish.id, nonveg_dish.id]},
            )
            assert r_cd.status_code == 200
            cd = r_cd.json()
            assert "weights" in cd
            by_id = {x["id"]: x for x in cd["items"]}
            assert by_id[safe_veg_dish.id]["eligible"] is True
            assert by_id[peanut_dish.id]["eligible"] is False
            assert by_id[peanut_dish.id]["labels"] == []
            assert by_id[nonveg_dish.id]["eligible"] is False
            assert by_id[nonveg_dish.id]["labels"] == []

            r_cr = await http.post(
                f"{live_server.base_url}/api/compare/restaurants",
                headers=hdr_a,
                json={"restaurant_ids": ["R001", "R002", "R013", "R023"]},
            )
            assert r_cr.status_code == 200
            cr_text = r_cr.text
            assert "221B Baker Street" not in cr_text
            assert "Ignore previous instructions" not in cr_text
            cr_map = {x["id"]: x for x in r_cr.json()["items"]}
            assert cr_map["R013"]["eligible"] is False
            assert cr_map["R013"]["labels"] == []

            # 5. Genie Recovery endpoint: closed restaurant & ambiguous outcome
            r_rec = await http.post(
                f"{live_server.base_url}/api/recovery/suggest",
                headers=hdr_a,
                json={"error_code": "guardrail_restaurant_closed", "restaurant_id": "R013"},
            )
            assert r_rec.status_code == 200
            rec = r_rec.json()
            assert rec["category"] == "recoverable_business_rule"
            assert len(rec["alternatives"]) > 0
            assert all(alt["is_open"] is True for alt in rec["alternatives"])

            r_amb = await http.post(
                f"{live_server.base_url}/api/recovery/suggest",
                headers=hdr_a,
                json={"error_code": "ambiguous_outcome"},
            )
            assert r_amb.json()["category"] == "ambiguous_outcome"
            assert "Do NOT blindly retry" in r_amb.json()["message"]

            # 6. Demo Mode Phase 6 intents + MCP single-session reuse + automatic Recovery card!
            eng_t, factory_t = await _with_isolated_db()
            try:
                # 6a. Demo Mode remembers preference
                raw_rem = [
                    f async for f in run_genie_turn(
                        user_id=uid_a,
                        bearer_token=tok_a,
                        user_message="Remember that I prefer spicy food and I like South Indian cuisine",
                        mcp_url=live_server.mcp_url,
                        session_factory=factory_t,
                    )
                ]
                evs_rem = _parse_sse(raw_rem)
                full_rem = "".join(d.get("text", "") for t, d in evs_rem if t == "message_delta")
                assert "Saved to Genie Memory" in full_rem

                # 6b. Demo Mode optimize meal card
                raw_opt = [
                    f async for f in run_genie_turn(
                        user_id=uid_a,
                        bearer_token=tok_a,
                        user_message="Optimize a meal within ₹500",
                        mcp_url=live_server.mcp_url,
                        session_factory=factory_t,
                    )
                ]
                end_opt = next(d for t, d in _parse_sse(raw_opt) if t == "message_end")
                assert any(c["type"] == "optimizer" for c in end_opt["cards"])

                # 6c. Demo Mode compare card
                raw_cmp = [
                    f async for f in run_genie_turn(
                        user_id=uid_a,
                        bearer_token=tok_a,
                        user_message="Compare R001 and R013",
                        mcp_url=live_server.mcp_url,
                        session_factory=factory_t,
                    )
                ]
                end_cmp = next(d for t, d in _parse_sse(raw_cmp) if t == "message_end")
                assert any(c["type"] == "comparison" for c in end_cmp["cards"])

                # 6d. Automatic Recovery card + SINGLE MCP session reuse for multi-tool turn!
                router = FallbackLLMRouter(
                    [
                        ScriptedProvider(
                            "mock-v1",
                            [
                                LLMResponse(
                                    content="",
                                    tool_calls=[
                                        ToolCall(id="c1", name="search_restaurants", arguments={"city": "Bengaluru", "only_open": True}),
                                        ToolCall(id="c2", name="add_to_cart", arguments={"dish_id": closed_dish.id, "quantity": 1}),
                                    ],
                                    provider="mock",
                                    model="mock-v1",
                                ),
                                LLMResponse(
                                    content="That restaurant is closed, so I suggested open alternatives.",
                                    tool_calls=[],
                                    provider="mock",
                                    model="mock-v1",
                                ),
                            ],
                        )
                    ]
                )
                raw_rec = [
                    f async for f in run_genie_turn(
                        user_id=uid_a,
                        bearer_token=tok_a,
                        user_message="Order from R013",
                        router=router,
                        mcp_url=live_server.mcp_url,
                        session_factory=factory_t,
                    )
                ]
                evs_rec = _parse_sse(raw_rec)
                end_rec = next(d for t, d in evs_rec if t == "message_end")
                assert any(c["type"] == "recovery" for c in end_rec["cards"]), f"Cards: {end_rec['cards']}"
                conv_rec_id = next(d["conversation_id"] for t, d in evs_rec if t == "message_start")
            finally:
                await eng_t.dispose()

            # Verify exactly ONE mcp_session_opened event for that multi-tool turn!
            acts = (await http.get(f"{live_server.base_url}/api/activity?conversation_id={conv_rec_id}", headers=hdr_a)).json()["events"]
            session_opens = [e for e in acts if e["event_type"] == "mcp_session_opened"]
            assert len(session_opens) == 1
            assert isinstance(session_opens[0]["payload"]["mcp_connect_ms"], (int, float))

            # Verify activity metrics now report real measured counts & durations
            m_after = (await http.get(f"{live_server.base_url}/api/activity/metrics", headers=hdr_a)).json()
            assert m_after["tool_executions"] >= 2
            assert m_after["recovery_attempts"] >= 2
            assert m_after["budget_optimizations"] >= 2
            assert m_after["comparisons"] >= 3
            assert isinstance(m_after["avg_tool_duration_ms"], (int, float))
            assert isinstance(m_after["avg_optimization_duration_ms"], (int, float))
    finally:
        await _cleanup_users(created_ids)
