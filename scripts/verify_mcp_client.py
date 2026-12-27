"""Real MCP Streamable HTTP client verification script for Twiggy Genie.

Connects to a running Twiggy Genie server (default: http://127.0.0.1:8000) using
the official Python MCP SDK (`streamablehttp_client` + `ClientSession`), verifies:
1. Unauthenticated `/mcp` returns HTTP 401.
2. `POST /api/eval/token` issues a fresh Bearer token.
3. MCP initialize + list_tools discovers all 8 mandatory tools.
4. All 8 tools execute cleanly end-to-end (simulated order is cancelled at the end).

Usage:
    .\.venv\Scripts\python.exe scripts\verify_mcp_client.py --base-url http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from pathlib import Path

import httpx
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from sqlalchemy import text

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db.session import dispose_engine, get_session_factory  # noqa: E402
from app.security import decode_access_token  # noqa: E402

EXPECTED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


def _parse_tool_json(result) -> dict:
    assert not result.isError, f"Tool returned error: {result.content}"
    assert result.content, "Empty tool content"
    return json.loads(result.content[0].text)


async def verify(base_url: str, *, cleanup: bool = True) -> None:
    base_url = base_url.rstrip("/")
    mcp_url = f"{base_url}/mcp"
    eval_uid: uuid.UUID | None = None

    async with httpx.AsyncClient(timeout=30.0) as http:
        # 1. Confirm unauthenticated /mcp is rejected with 401 (no redirect)
        unauth = await http.post(mcp_url, json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        assert unauth.status_code == 401, f"Expected 401, got {unauth.status_code}"
        print("[OK] Unauthenticated /mcp rejected with HTTP 401")

        # 2. Issue fresh evaluation token
        r_tok = await http.post(
            f"{base_url}/api/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 1000},
        )
        r_tok.raise_for_status()
        token = r_tok.json()["token"]
        eval_uid = uuid.UUID(decode_access_token(token)["sub"])
        print("[OK] Fresh evaluation token issued via POST /api/eval/token")

    try:
        headers = {"Authorization": f"Bearer {token}"}
        async with streamablehttp_client(mcp_url, headers=headers) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                init_res = await session.initialize()
                print(
                    f"[OK] MCP initialized: server={init_res.serverInfo.name}, "
                    f"protocol={init_res.protocolVersion}"
                )

                listed = await session.list_tools()
                names = {t.name for t in listed.tools}
                missing = EXPECTED_TOOLS - names
                assert not missing, f"Missing mandatory tools: {missing}"
                print(f"[OK] Discovered {len(names)} tools: {sorted(names)}")

                # 1. search_restaurants
                restaurants = _parse_tool_json(
                    await session.call_tool("search_restaurants", {"city": "Bengaluru", "diet": "veg"})
                )
                assert restaurants["total"] > 0
                print(f"[OK] search_restaurants -> {restaurants['total']} open matches")

                # 2. get_menu
                menu = _parse_tool_json(
                    await session.call_tool("get_menu", {"restaurant_id": "R001"})
                )
                assert any(d["id"] == "D0001" for d in menu["dishes"])
                print(f"[OK] get_menu(R001) -> {len(menu['dishes'])} dishes (D0001 present)")

                # 3. add_to_cart
                cart_after_add = _parse_tool_json(
                    await session.call_tool(
                        "add_to_cart",
                        {
                            "dish_id": "D0001",
                            "quantity": 1,
                            "idempotency_key": f"verify-{uuid.uuid4().hex}",
                        },
                    )
                )
                assert cart_after_add["items"][0]["dish_id"] == "D0001"
                print(f"[OK] add_to_cart(D0001) -> total INR {cart_after_add['total_inr']}")

                # 4. view_cart
                cart = _parse_tool_json(await session.call_tool("view_cart", {}))
                assert cart["version"] == cart_after_add["version"]
                print(f"[OK] view_cart -> version {cart['version']}, total INR {cart['total_inr']}")

                # 5. preview_order
                preview = _parse_tool_json(await session.call_tool("preview_order", {}))
                assert preview["confirmation_id"]
                print(
                    f"[OK] preview_order -> high_value={preview['requires_high_value_confirmation']}"
                )

                # 6. place_order
                order = _parse_tool_json(
                    await session.call_tool(
                        "place_order",
                        {
                            "confirmation_id": preview["confirmation_id"],
                            "idempotency_key": f"verify-order-{uuid.uuid4().hex}",
                        },
                    )
                )
                order_id = order["order_id"]
                print(f"[OK] place_order -> {order_id} ({order['status']})")

                # 7. track_order
                tracked = _parse_tool_json(
                    await session.call_tool("track_order", {"order_id": order_id})
                )
                assert tracked["status"] == "PLACED"
                print(f"[OK] track_order -> {tracked['status']}, can_cancel={tracked['can_cancel']}")

                # 8. cancel_order
                cancelled = _parse_tool_json(
                    await session.call_tool(
                        "cancel_order", {"order_id": order_id, "reason": "MCP verification cleanup"}
                    )
                )
                assert cancelled["status"] == "CANCELLED"
                print(f"[OK] cancel_order -> {cancelled['status']}")
    finally:
        if cleanup and eval_uid is not None:
            factory = get_session_factory()
            async with factory() as s:
                await s.execute(text("DELETE FROM orders WHERE user_id = :uid"), {"uid": eval_uid})
                await s.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": eval_uid})
                await s.commit()
            await dispose_engine()
            print("[OK] Cleaned up temporary eval user")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Verify Twiggy Genie /mcp over Streamable HTTP")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--no-cleanup", action="store_true")
    args = parser.parse_args()
    asyncio.run(verify(args.base_url, cleanup=not args.no_cleanup))
