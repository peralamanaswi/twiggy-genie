"""Authentication, password hashing, JWT tokens, and rate limiting.

Security design:
- Passwords are pre-hashed with SHA-256 (base64) and then hashed with bcrypt
  (work factor 12) so arbitrary-length UTF-8 passwords never suffer bcrypt's
  silent 72-byte truncation.
- JWTs are signed with `settings.jwt_secret` (HS256), include `sub`, `iat`, `exp`,
  `jti`, and `scope` (compatible with both REST and future `/mcp` endpoint).
- Never logs or returns passwords, password hashes, or JWT secrets.
- `get_current_user` verifies the user actually exists and is active in DB;
  it never trusts client-supplied `user_id` fields.
"""

from __future__ import annotations

import base64
import hashlib
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import User
from app.db.session import get_db_session
from app.errors import AuthenticationError, RateLimitExceededError


# ---------------------------------------------------------------------------
# Password hashing (SHA-256 pre-hash + bcrypt)
# ---------------------------------------------------------------------------


def _normalize_password_bytes(password: str) -> bytes:
    digest = hashlib.sha256(password.encode("utf-8")).digest()
    return base64.b64encode(digest)


def hash_password(password: str) -> str:
    """Hash a plaintext password using SHA-256 pre-hash + salted bcrypt."""
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(_normalize_password_bytes(password), salt).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    """Constant-time verification of a plaintext password against its stored hash."""
    try:
        return bcrypt.checkpw(_normalize_password_bytes(password), password_hash.encode("ascii"))
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------------------
# JWT creation & verification
# ---------------------------------------------------------------------------


def _require_jwt_secret() -> str:
    secret = get_settings().jwt_secret
    if not secret or len(secret) < 16 or secret.startswith("replace-with-"):
        raise RuntimeError("JWT_SECRET is missing or insecurely configured.")
    return secret


def create_access_token(
    *,
    user_id: uuid.UUID,
    email: str,
    is_eval: bool = False,
    expires_minutes: int | None = None,
) -> str:
    """Create a signed, expiring JWT bearer token compatible with REST and /mcp."""
    settings = get_settings()
    secret = _require_jwt_secret()
    now = datetime.now(timezone.utc)
    ttl = expires_minutes if expires_minutes is not None else settings.jwt_expire_minutes
    payload = {
        "sub": str(user_id),
        "email": email,
        "scope": "mcp:commerce eval" if is_eval else "mcp:commerce user",
        "is_eval": is_eval,
        "jti": uuid.uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ttl)).timestamp()),
    }
    return jwt.encode(payload, secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    """Decode and strictly verify signature, algorithm, and expiration."""
    settings = get_settings()
    secret = _require_jwt_secret()
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "iat"]},
        )
        # Validate UUID subject eagerly
        uuid.UUID(str(payload["sub"]))
        return payload
    except (jwt.PyJWTError, ValueError, TypeError) as exc:
        raise AuthenticationError("Invalid or expired authentication token.") from exc


# ---------------------------------------------------------------------------
# Lightweight in-memory sliding-window rate limiter
# ---------------------------------------------------------------------------


class SlidingWindowRateLimiter:
    """Simple per-key rate limiter for auth and eval endpoints.

    Note: In-memory per worker process. Suitable for single-instance deployment
    and competition walkthroughs; replace with Redis/gateway limiter for multi-node scale.
    """

    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        bucket = self._hits[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            raise RateLimitExceededError(
                "Too many requests from this client. Please wait and try again."
            )
        bucket.append(now)

    def reset(self) -> None:
        self._hits.clear()


auth_rate_limiter = SlidingWindowRateLimiter(max_requests=30, window_seconds=60)
eval_token_rate_limiter = SlidingWindowRateLimiter(max_requests=120, window_seconds=60)


def rate_limit_auth(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    auth_rate_limiter.check(f"auth:{client_ip}")


def rate_limit_eval(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    eval_token_rate_limiter.check(f"eval:{client_ip}")


# ---------------------------------------------------------------------------
# FastAPI authentication dependency
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AuthenticatedUser:
    id: uuid.UUID
    email: str
    is_eval_user: bool


async def get_current_user(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_db_session),
) -> AuthenticatedUser:
    """Verify `Authorization: Bearer <token>` and confirm the user exists and is active."""
    if not authorization:
        raise AuthenticationError("Missing Authorization header.")
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise AuthenticationError("Authorization header must use Bearer token format.")

    payload = decode_access_token(parts[1].strip())
    user_id = uuid.UUID(str(payload["sub"]))
    user = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None or not user.is_active:
        raise AuthenticationError("Account not found or inactive.")
    return AuthenticatedUser(id=user.id, email=user.email, is_eval_user=user.is_eval_user)
