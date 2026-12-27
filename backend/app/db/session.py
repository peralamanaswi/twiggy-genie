"""SQLAlchemy async engine, session factory, and safe Supabase URL handling.

Credentials and full DATABASE_URL values are NEVER logged or returned.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
import os
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy import text
from sqlalchemy.pool import NullPool
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings


class Base(DeclarativeBase):
    """Shared declarative base for all ORM models."""


def normalize_async_database_url(raw_url: str) -> tuple[str, dict[str, Any]]:
    """Convert a Postgres connection string to `postgresql+asyncpg://` safely.

    Returns `(async_url, connect_args)`. Strips libpq-only params (like
    `sslmode` or `pgbouncer`) that `asyncpg` rejects and maps them to
    `connect_args` instead.
    """
    if not raw_url:
        raise ValueError("DATABASE_URL is not configured")

    parsed = urlparse(raw_url.strip())
    scheme = parsed.scheme.lower()
    if scheme in ("postgres", "postgresql"):
        scheme = "postgresql+asyncpg"
    elif scheme != "postgresql+asyncpg":
        raise ValueError("Unsupported DATABASE_URL scheme; expected PostgreSQL")

    query_params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    connect_args: dict[str, Any] = {}

    sslmode = query_params.pop("sslmode", None)
    query_params.pop("pgbouncer", None)
    query_params.pop("channel_binding", None)

    host = (parsed.hostname or "").lower()
    is_supabase = "supabase.co" in host or "supabase.com" in host
    if sslmode in ("require", "verify-ca", "verify-full") or (is_supabase and sslmode != "disable"):
        connect_args["ssl"] = "require"

    # Supabase Transaction Pooler (port 6543) does not support prepared statements.
    if parsed.port == 6543 or "pooler.supabase.com" in host:
        connect_args["statement_cache_size"] = 0

    clean_query = urlencode(query_params)
    normalized = urlunparse(parsed._replace(scheme=scheme, query=clean_query))
    return normalized, connect_args


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    """Return the lazily created async SQLAlchemy engine."""
    global _engine, _session_factory
    if _engine is None:
        settings = get_settings()
        url, connect_args = normalize_async_database_url(settings.database_url)
        engine_kwargs: dict[str, Any] = {
            "connect_args": connect_args,
            "pool_pre_ping": True,
            "future": True,
        }
        # On Vercel serverless, use NullPool so ephemeral containers don't exhaust
        # Supabase transaction-pooler connection limits.
        if os.getenv("VERCEL"):
            engine_kwargs["poolclass"] = NullPool
        _engine = create_async_engine(url, **engine_kwargs)
        _session_factory = async_sessionmaker(
            bind=_engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the lazily created async session factory."""
    if _session_factory is None:
        get_engine()
    assert _session_factory is not None
    return _session_factory


async def dispose_engine() -> None:
    """Dispose the engine cleanly (useful between test event loops)."""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None


async def get_db_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding an async database session."""
    factory = get_session_factory()
    async with factory() as session:
        yield session


async def check_database_health() -> dict[str, Any]:
    """Run a lightweight `SELECT 1` probe against PostgreSQL without leaking details."""
    settings = get_settings()
    if not settings.database_url:
        return {"status": "unconfigured", "connected": False}

    try:
        engine = get_engine()
        async with engine.connect() as conn:
            result = await conn.execute(text("SELECT 1"))
            ok = result.scalar() == 1
        return {"status": "ok" if ok else "error", "connected": ok}
    except Exception as exc:
        # Expose only exception class name — never raw DSN or credentials.
        return {
            "status": "error",
            "connected": False,
            "error_type": type(exc).__name__,
        }
