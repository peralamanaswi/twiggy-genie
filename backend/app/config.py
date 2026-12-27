"""Application settings loaded from environment variables.

No API keys or secrets are hardcoded here. Copy `.env.example` to `.env`
for local development.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    """Typed configuration for Twiggy Genie."""

    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    app_env: str = "development"
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    cors_origins: str = "http://localhost:5173"
    log_level: str = "INFO"

    # Database & Auth
    database_url: str = ""
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60

    # MCP server (empty default -> auto-resolves VERCEL_URL on Vercel, 127.0.0.1:app_port locally)
    mcp_server_url: str = ""
    mcp_allowed_hosts: str = "localhost,localhost:*,127.0.0.1,127.0.0.1:*,testserver,test"
    mcp_allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000"
    mcp_enable_dns_rebinding_protection: bool = True

    # Primary provider: Google Gemini
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"

    # Secondary provider: Groq
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"

    # Tertiary provider: OpenRouter
    openrouter_api_key: str = ""
    openrouter_model: str = "nvidia/nemotron-3.5-lightning:free"
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_site_url: str = "http://localhost:5173"
    openrouter_app_name: str = "Twiggy Genie"

    # Genie operating mode (development default: demo — zero external API calls)
    genie_mode: str = "demo"
    byok_credential_ttl_minutes: int = 60

    # Fallback router settings
    llm_provider_order: str = "gemini,groq,openrouter"
    llm_timeout_seconds: float = 30.0
    llm_max_retries_per_provider: int = 0

    # Dataset (read-only)
    dataset_dir: str = "twiggy_genie_v1"

    @property
    def cors_origins_list(self) -> list[str]:
        items = [item.strip() for item in self.cors_origins.split(",") if item.strip()]
        for env_host in (os.getenv("VERCEL_URL"), os.getenv("VERCEL_PROJECT_PRODUCTION_URL")):
            if env_host:
                origin = f"https://{env_host.strip()}"
                if origin not in items:
                    items.append(origin)
        return items

    @property
    def provider_order_list(self) -> list[str]:
        return [item.strip().lower() for item in self.llm_provider_order.split(",") if item.strip()]

    @property
    def mcp_allowed_hosts_list(self) -> list[str]:
        items = [item.strip() for item in self.mcp_allowed_hosts.split(",") if item.strip()]
        for env_host in (os.getenv("VERCEL_URL"), os.getenv("VERCEL_PROJECT_PRODUCTION_URL")):
            if env_host:
                host = env_host.strip()
                if host not in items:
                    items.append(host)
        return items

    @property
    def mcp_allowed_origins_list(self) -> list[str]:
        items = [item.strip() for item in self.mcp_allowed_origins.split(",") if item.strip()]
        for env_host in (os.getenv("VERCEL_URL"), os.getenv("VERCEL_PROJECT_PRODUCTION_URL")):
            if env_host:
                origin = f"https://{env_host.strip()}"
                if origin not in items:
                    items.append(origin)
        return items


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
