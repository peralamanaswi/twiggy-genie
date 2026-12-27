"""FastAPI entrypoint for Twiggy Genie (Phase 4: Auth, Commerce API & MCP Server)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.routing import Route

from app.api.ai_connect import router as ai_connect_router
from app.api.approvals import router as approvals_router
from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.api.commerce import router as commerce_router
from app.api.intelligence import router as intelligence_router
from app.config import get_settings
from app.db.session import check_database_health, dispose_engine
from app.errors import CommerceError
from app.llm import build_default_providers
from app.mcp import create_mcp_asgi_app, mcp_lifespan

settings = get_settings()


@asynccontextmanager
async def app_lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Manage FastAPI, MCP Streamable HTTP session manager, and DB engine lifecycle."""
    async with mcp_lifespan():
        try:
            yield
        finally:
            await dispose_engine()


app = FastAPI(
    title="Twiggy Genie API",
    description="AI food-ordering assistant backend for India AI Open Round 2.",
    version="0.7.0",
    lifespan=app_lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(CommerceError)
async def commerce_error_handler(_request: Request, exc: CommerceError) -> JSONResponse:
    """Return structured, credential-free error responses for all domain errors."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "details": exc.details,
            }
        },
    )


app.include_router(auth_router)
app.include_router(commerce_router)
app.include_router(approvals_router)
app.include_router(chat_router)
app.include_router(ai_connect_router)
app.include_router(intelligence_router)

# Exact `/mcp` Streamable HTTP route (no trailing-slash redirect; JWT-authenticated).
app.router.routes.append(Route("/mcp", endpoint=create_mcp_asgi_app()))


@app.get("/health", tags=["system"])
async def health_check() -> dict:
    """Basic health endpoint exposing non-secret service and provider status."""
    providers = build_default_providers(settings)
    return {
        "status": "ok",
        "service": "twiggy-genie-backend",
        "version": app.version,
        "environment": settings.app_env,
        "default_genie_mode": settings.genie_mode,
        "llm_provider_order": [p.name for p in providers],
        "llm_providers_configured": {p.name: p.is_configured for p in providers},
    }


@app.get("/health/db", tags=["system"])
async def database_health_check(response: Response) -> dict:
    """Verify PostgreSQL connectivity with `SELECT 1` without exposing credentials."""
    db_status = await check_database_health()
    if not db_status["connected"]:
        response.status_code = 503
    return {
        "service": "twiggy-genie-database",
        **db_status,
    }


@app.get("/api/llm/providers", tags=["llm"])
async def list_llm_providers() -> dict:
    """Return configured fallback order and model IDs (never exposes API keys)."""
    providers = build_default_providers(settings)
    return {
        "providers": [
            {
                "rank": idx + 1,
                "name": p.name,
                "model": p.model,
                "configured": p.is_configured,
            }
            for idx, p in enumerate(providers)
        ]
    }
