"""Unit tests for Pydantic Settings configuration and DB URL builders."""

from src.core.config import Settings


def test_settings_defaults() -> None:
    cfg = Settings(_env_file=None)
    assert cfg.app_name == "AI Supply Chain Copilot"
    assert cfg.seed == 42
    assert cfg.llm_provider == "ollama"
    assert cfg.embedding_dim == 384
    assert cfg.sql_statement_timeout_ms == 5000
    assert cfg.sql_default_limit == 50
    assert "copilot_admin" in cfg.effective_database_url
    assert "readonly_user" in cfg.effective_readonly_database_url


def test_settings_url_override(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite:///test_rw.db")
    monkeypatch.setenv("READONLY_DATABASE_URL", "sqlite:///test_ro.db")
    cfg = Settings(_env_file=None)
    assert cfg.effective_database_url == "sqlite:///test_rw.db"
    assert cfg.effective_readonly_database_url == "sqlite:///test_ro.db"
