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


def test_settings_normalizes_standard_postgres_uris(monkeypatch) -> None:
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql://user:pass@aws-0-eu-west-1.pooler.supabase.com:5432/postgres"
    )
    monkeypatch.setenv(
        "READONLY_DATABASE_URL",
        "postgres://user:pass@aws-0-eu-west-1.pooler.supabase.com:6543/postgres",
    )
    cfg = Settings(_env_file=None)
    assert cfg.effective_database_url == (
        "postgresql+psycopg://user:pass@aws-0-eu-west-1.pooler.supabase.com:5432/postgres"
    )
    assert cfg.effective_readonly_database_url == (
        "postgresql+psycopg://user:pass@aws-0-eu-west-1.pooler.supabase.com:6543/postgres"
    )


def test_build_engine_supabase_pooler_connect_args() -> None:
    from src.core.db import build_engine

    txn_engine = build_engine(
        "postgresql+psycopg://u:p@aws-0-eu-west-1.pooler.supabase.com:6543/postgres",
        readonly=True,
    )
    try:
        assert txn_engine.dialect.name == "postgresql"
    finally:
        txn_engine.dispose()

    session_engine = build_engine(
        "postgresql+psycopg://u:p@aws-0-eu-west-1.pooler.supabase.com:5432/postgres",
        readonly=True,
    )
    try:
        assert session_engine.dialect.name == "postgresql"
    finally:
        session_engine.dispose()
