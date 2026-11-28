"""Tests for FastAPI /health endpoint."""

from fastapi.testclient import TestClient

from src.api.main import create_app
from src.core.config import Settings


def test_health_endpoint_returns_ok() -> None:
    app = create_app(Settings(_env_file=None))
    client = TestClient(app)

    response = client.get("/health")
    assert response.status_code == 200

    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "AI Supply Chain Copilot"
    assert payload["llm_provider"] == "ollama"
    assert payload["database_connected"] is False


def test_health_endpoint_with_sqlite_db_check(tmp_path) -> None:
    db_file = tmp_path / "health.db"
    cfg = Settings(_env_file=None, database_url=f"sqlite:///{db_file}")
    app = create_app(cfg)
    client = TestClient(app)

    response = client.get("/health?check_db=true")
    assert response.status_code == 200
    assert response.json()["database_connected"] is True
