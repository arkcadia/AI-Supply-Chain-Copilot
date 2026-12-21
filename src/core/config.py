"""Application settings loaded via Pydantic Settings v2."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _normalize_database_url(url: str) -> str:
    """Normalize standard PostgreSQL URIs (e.g. Supabase/Render) to SQLAlchemy psycopg3."""
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


class Settings(BaseSettings):
    """Centralized, type-safe configuration for all copilot services."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_name: str = "AI Supply Chain Copilot"
    app_version: str = "0.1.0"
    app_env: str = "local"
    log_level: str = "INFO"
    seed: int = 42

    # PostgreSQL + pgvector
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "supply_chain"
    postgres_user: str = "copilot_admin"
    postgres_password: str = "copilot_admin_dev"

    # Dedicated Read-Only SQL role
    readonly_db_user: str = "readonly_user"
    readonly_db_password: str = "readonly_dev_pass"

    # Optional explicit DSN overrides (useful for SQLite/custom DBs in tests)
    database_url: str | None = None
    readonly_database_url: str | None = None

    # SQL guardrails
    sql_statement_timeout_ms: int = Field(default=5000, ge=500, le=30000)
    sql_default_limit: int = Field(default=50, ge=1, le=500)

    # MLflow & local artifacts
    mlflow_tracking_uri: str = "sqlite:///mlflow.db"
    mlflow_experiment_name: str = "supply-chain-delay-risk"
    mlflow_model_name: str = "shipment-delay-xgboost"
    model_artifact_dir: Path = Path("./models")

    # Local embeddings
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dim: int = 384
    use_hash_embedder: bool = False

    # LLM settings (Ollama local-first, optional OpenAI-compatible override or zero-cost demo mode)
    llm_provider: Literal["ollama", "openai"] = "ollama"
    demo_mode: bool = False
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"
    openai_api_base: str | None = None
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"

    # MCP server
    mcp_host: str = "0.0.0.0"
    mcp_port: int = 8001
    mcp_transport: Literal["sse", "stdio"] = "sse"
    mcp_server_url: str = "http://localhost:8001/sse"

    # API gateway
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    api_base_url: str = "http://localhost:8000"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"
    serve_frontend_dir: Path | None = None
    write_rate_limit_requests: int = Field(default=30, ge=1, le=10000)
    write_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)
    enable_tracing: bool = False

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def effective_database_url(self) -> str:
        """Return the read-write SQLAlchemy URL."""
        if self.database_url:
            return _normalize_database_url(self.database_url)
        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def effective_readonly_database_url(self) -> str:
        """Return the dedicated read-only SQLAlchemy URL."""
        if self.readonly_database_url:
            return _normalize_database_url(self.readonly_database_url)
        return (
            f"postgresql+psycopg://{self.readonly_db_user}:{self.readonly_db_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
