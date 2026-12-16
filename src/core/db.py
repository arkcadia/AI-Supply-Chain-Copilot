"""SQLAlchemy engine factories with dedicated read-only connection isolation."""

from functools import lru_cache

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from src.core.config import Settings, get_settings


def build_engine(url: str, *, readonly: bool = False, statement_timeout_ms: int = 5000) -> Engine:
    """Create a SQLAlchemy engine enforcing DB-level read-only isolation when readonly=True."""
    connect_args: dict[str, object] = {}
    is_pgbouncer_txn_pooler = "pooler.supabase.com" in url and ":6543/" in url
    if url.startswith("postgresql"):
        if is_pgbouncer_txn_pooler:
            # PgBouncer transaction pooling rejects startup `options` and prepared statements.
            connect_args["prepare_threshold"] = None
        elif readonly:
            connect_args["options"] = (
                f"-c default_transaction_read_only=on -c statement_timeout={statement_timeout_ms}"
            )

    engine = create_engine(url, pool_pre_ping=True, connect_args=connect_args)

    if readonly and url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _enforce_sqlite_readonly(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA query_only = ON")
            cursor.close()

    return engine


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Return cached read-write engine for ingestion and admin tasks."""
    settings = get_settings()
    return build_engine(settings.effective_database_url, readonly=False)


@lru_cache(maxsize=1)
def get_readonly_engine() -> Engine:
    """Return cached read-only engine bound to the PostgreSQL readonly_user role."""
    settings = get_settings()
    return build_engine(
        settings.effective_readonly_database_url,
        readonly=True,
        statement_timeout_ms=settings.sql_statement_timeout_ms,
    )


def check_database_health(settings: Settings | None = None) -> bool:
    """Perform a lightweight SELECT 1 probe; returns False if DB is unreachable."""
    cfg = settings or get_settings()
    try:
        engine = build_engine(cfg.effective_database_url, readonly=False)
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        finally:
            engine.dispose()
    except SQLAlchemyError:
        return False
