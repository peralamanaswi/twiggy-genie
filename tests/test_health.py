"""Basic tests for the FastAPI health endpoint, provider metadata, and dataset presence."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_endpoint_ok() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "twiggy-genie-backend"
    assert data["llm_provider_order"] == ["gemini", "groq", "openrouter"]
    # Flags must be booleans only — never raw API keys.
    for provider, configured in data["llm_providers_configured"].items():
        assert isinstance(provider, str)
        assert isinstance(configured, bool)


def test_list_llm_providers_hides_credentials() -> None:
    response = client.get("/api/llm/providers")
    assert response.status_code == 200
    body = response.json()
    providers = body["providers"]
    assert [p["name"] for p in providers] == ["gemini", "groq", "openrouter"]
    assert [p["rank"] for p in providers] == [1, 2, 3]
    for p in providers:
        assert set(p.keys()) == {"rank", "name", "model", "configured"}
        assert "api_key" not in p


def test_official_dataset_intact() -> None:
    dataset_dir = Path(__file__).resolve().parent.parent / "twiggy_genie_v1"
    if not dataset_dir.is_dir():
        pytest.skip(
            "twiggy_genie_v1/ is excluded from the public repo — obtain the official dataset "
            "from the authorized India AI Open source and place it in twiggy_genie_v1/ to verify."
        )
    for filename in (
        "restaurants.json",
        "restaurants.csv",
        "dishes.json",
        "dishes.csv",
        "intents.json",
        "README.md",
    ):
        assert (dataset_dir / filename).is_file(), f"Missing dataset file: {filename}"
