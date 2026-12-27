"""Request-scoped JWT authentication middleware for the `/mcp` Streamable HTTP endpoint.

Security properties:
- Every single HTTP request to `/mcp` must present a valid `Authorization: Bearer <token>`.
- Reuses `app.security.decode_access_token` and validates the user exists and is active in DB.
- Supports both regular login tokens (`POST /api/auth/login`) and competition eval tokens
  (`POST /api/eval/token`).
- Stores the authenticated user in a `ContextVar` strictly scoped to the current request
  and resets it in a `finally:` block — zero cross-user leakage.
- Never accepts client-supplied `user_id` parameters.
"""

from __future__ import annotations

import json
import uuid
from contextvars import ContextVar

from sqlalchemy import select
from starlette.types import ASGIApp, Receive, Scope, Send

from app.db.models import User
from app.db.session import get_session_factory
from app.errors import AuthenticationError, RateLimitExceededError
from app.security import AuthenticatedUser, SlidingWindowRateLimiter, decode_access_token

_mcp_user_ctx: ContextVar[AuthenticatedUser | None] = ContextVar("_mcp_user_ctx", default=None)
_mcp_request_id_ctx: ContextVar[str] = ContextVar("_mcp_request_id_ctx", default="")

mcp_rate_limiter = SlidingWindowRateLimiter(max_requests=300, window_seconds=60)


def current_mcp_user() -> AuthenticatedUser:
    """Return the authenticated user for the current MCP request."""
    user = _mcp_user_ctx.get()
    if user is None:
        raise AuthenticationError("Unauthenticated MCP tool invocation.")
    return user


def current_mcp_request_id() -> str:
    return _mcp_request_id_ctx.get() or uuid.uuid4().hex[:12]


async def _send_json_error(
    send: Send,
    status_code: int,
    code: str,
    message: str,
    *,
    www_authenticate: bool = False,
) -> None:
    body = json.dumps({"error": {"code": code, "message": message}}).encode("utf-8")
    headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode("ascii")),
    ]
    if www_authenticate:
        headers.append((b"www-authenticate", b"Bearer"))
    await send({"type": "http.response.start", "status": status_code, "headers": headers})
    await send({"type": "http.response.body", "body": body})


class MCPBearerAuthASGI:
    """ASGI wrapper authenticating every `/mcp` HTTP request before invoking FastMCP."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        # Rate limit by client IP to protect against abuse while allowing judge tests.
        client = scope.get("client")
        client_ip = client[0] if client else "unknown"
        try:
            mcp_rate_limiter.check(f"mcp:{client_ip}")
        except RateLimitExceededError as exc:
            await _send_json_error(send, 429, exc.code, exc.message)
            return

        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        auth_bytes = headers.get(b"authorization")
        if not auth_bytes:
            await _send_json_error(
                send,
                401,
                "authentication_error",
                "Missing Authorization header.",
                www_authenticate=True,
            )
            return

        auth_header = auth_bytes.decode("latin-1")
        parts = auth_header.split(" ", 1)
        if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
            await _send_json_error(
                send,
                401,
                "authentication_error",
                "Authorization header must use Bearer token format.",
                www_authenticate=True,
            )
            return

        try:
            payload = decode_access_token(parts[1].strip())
            user_id = uuid.UUID(str(payload["sub"]))
        except (AuthenticationError, ValueError, TypeError):
            await _send_json_error(
                send,
                401,
                "authentication_error",
                "Invalid or expired authentication token.",
                www_authenticate=True,
            )
            return

        try:
            factory = get_session_factory()
            async with factory() as session:
                user = (
                    await session.execute(select(User).where(User.id == user_id))
                ).scalar_one_or_none()
        except Exception:
            await _send_json_error(
                send,
                503,
                "database_unavailable",
                "Authentication service temporarily unavailable.",
            )
            return

        if user is None or not user.is_active:
            await _send_json_error(
                send,
                401,
                "authentication_error",
                "Account not found or inactive.",
                www_authenticate=True,
            )
            return

        req_id_bytes = headers.get(b"x-request-id")
        request_id = (
            req_id_bytes.decode("latin-1")[:64] if req_id_bytes else uuid.uuid4().hex[:12]
        )

        auth_user = AuthenticatedUser(
            id=user.id,
            email=user.email,
            is_eval_user=user.is_eval_user,
        )
        user_token = _mcp_user_ctx.set(auth_user)
        req_token = _mcp_request_id_ctx.set(request_id)
        try:
            await self._app(scope, receive, send)
        finally:
            _mcp_user_ctx.reset(user_token)
            _mcp_request_id_ctx.reset(req_token)
