"""Official Python MCP SDK client adapter for Genie Autopilot.

Connects to Twiggy Genie's authenticated `/mcp` Streamable HTTP endpoint using
the authenticated user's Bearer token, normalizes FastMCP's error prefix,
enforces timeouts, and never logs tokens or secrets.
"""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from app.llm.base import ToolDef


@dataclass
class MCPCallResult:
    ok: bool
    data: dict[str, Any] | None = None
    error: dict[str, Any] | None = None


def parse_fastmcp_payload(raw_text: str, *, is_error: bool) -> MCPCallResult:
    """Normalize FastMCP success or `"Error executing tool <name>: {...}"` responses."""
    if not raw_text:
        return (
            MCPCallResult(ok=False, error={"code": "empty_response", "message": "Empty MCP response", "retryable": True})
            if is_error
            else MCPCallResult(ok=True, data={})
        )

    text = raw_text.strip()
    if is_error:
        idx = text.find("{")
        if idx != -1:
            try:
                parsed = json.loads(text[idx:])
                if isinstance(parsed, dict) and "error" in parsed:
                    return MCPCallResult(ok=False, error=parsed["error"])
                return MCPCallResult(ok=False, error={"code": "tool_error", "message": text, "retryable": False})
            except json.JSONDecodeError:
                pass
        return MCPCallResult(
            ok=False,
            error={"code": "tool_error", "message": text, "category": "validation_error", "retryable": False},
        )

    try:
        parsed_ok = json.loads(text)
        return MCPCallResult(ok=True, data=parsed_ok if isinstance(parsed_ok, dict) else {"result": parsed_ok})
    except json.JSONDecodeError:
        return MCPCallResult(ok=True, data={"text": text})


class GenieMCPClient:
    """Thin authenticated Streamable HTTP wrapper around the official MCP SDK client."""

    def __init__(self, mcp_url: str, bearer_token: str, *, tool_timeout_seconds: float = 25.0) -> None:
        self._mcp_url = mcp_url
        self._headers = {"Authorization": f"Bearer {bearer_token}"}
        # On protected Vercel Preview deployments, forward the automation bypass header
        # strictly for same-deployment self-calls (never to external hosts, never logged).
        bypass_secret = (os.getenv("VERCEL_AUTOMATION_BYPASS_SECRET") or "").strip()
        if bypass_secret:
            target_host = (urlparse(mcp_url).hostname or "").lower()
            own_hosts = {
                h.strip().lower()
                for h in (os.getenv("VERCEL_URL"), os.getenv("VERCEL_PROJECT_PRODUCTION_URL"))
                if h and h.strip()
            }
            if target_host and target_host in own_hosts:
                self._headers["x-vercel-protection-bypass"] = bypass_secret
        self._timeout = tool_timeout_seconds

    @asynccontextmanager
    async def session(self) -> AsyncIterator[ClientSession]:
        """Open one authenticated MCP Streamable HTTP session for a full turn."""
        async with streamablehttp_client(self._mcp_url, headers=self._headers, timeout=self._timeout) as (
            read_stream,
            write_stream,
            _,
        ):
            async with ClientSession(read_stream, write_stream) as client_session:
                await client_session.initialize()
                yield client_session

    async def list_tool_defs_on(self, session: ClientSession) -> list[ToolDef]:
        resp = await asyncio.wait_for(session.list_tools(), timeout=self._timeout)
        return [
            ToolDef(
                name=tool.name,
                description=tool.description or "",
                parameters=tool.inputSchema or {"type": "object", "properties": {}},
            )
            for tool in resp.tools
        ]

    async def call_tool_on(
        self, session: ClientSession, tool_name: str, arguments: dict[str, Any]
    ) -> MCPCallResult:
        try:
            res = await asyncio.wait_for(
                session.call_tool(tool_name, arguments),
                timeout=self._timeout,
            )
            raw_text = res.content[0].text if res.content else ""
            return parse_fastmcp_payload(raw_text, is_error=bool(res.isError))
        except TimeoutError:
            return MCPCallResult(
                ok=False,
                error={
                    "code": "tool_timeout",
                    "message": f"Tool '{tool_name}' timed out.",
                    "category": "timeout",
                    "retryable": tool_name != "place_order",
                },
            )
        except Exception as exc:
            return MCPCallResult(
                ok=False,
                error={
                    "code": "mcp_transport_error",
                    "message": f"Unable to reach MCP server ({type(exc).__name__}).",
                    "category": "network",
                    "retryable": tool_name != "place_order",
                },
            )

    async def list_tool_defs(self) -> list[ToolDef]:
        """Discover live tools from `/mcp` and convert schemas to canonical `ToolDef`."""
        async with self.session() as client_session:
            return await self.list_tool_defs_on(client_session)

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> MCPCallResult:
        """Execute one tool call on `/mcp` under the user's Bearer JWT with timeout."""
        try:
            async with self.session() as client_session:
                return await self.call_tool_on(client_session, tool_name, arguments)
        except TimeoutError:
            return MCPCallResult(
                ok=False,
                error={
                    "code": "tool_timeout",
                    "message": f"Tool '{tool_name}' timed out.",
                    "category": "timeout",
                    "retryable": tool_name != "place_order",
                },
            )
        except Exception as exc:
            return MCPCallResult(
                ok=False,
                error={
                    "code": "mcp_transport_error",
                    "message": f"Unable to reach MCP server ({type(exc).__name__}).",
                    "category": "network",
                    "retryable": tool_name != "place_order",
                },
            )
