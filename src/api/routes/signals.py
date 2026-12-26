"""Read-only Live World Mode signals endpoint (/api/v1/signals/live).

Reads strictly from cached PostgreSQL/SQLite rows populated by the decoupled ingestion
worker (`scripts/ingest_live_signals.py`). Never performs external upstream HTTP calls.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.engine import Engine

from src.core.db import get_readonly_engine
from src.signals.repository import get_live_signals_snapshot
from src.signals.schemas import LiveSignalsSnapshot, SignalSource

router = APIRouter(prefix="/api/v1/signals", tags=["signals"])


def get_signals_ro_engine_dep() -> Engine:
    """FastAPI dependency returning the read-only SQLAlchemy engine."""
    return get_readonly_engine()


@router.get("/live", response_model=LiveSignalsSnapshot)
def get_live_world_signals_endpoint(
    source: SignalSource | None = Query(
        default=None,
        description="Optional filter by upstream source (gdacs, open_meteo, gdelt, portwatch).",
    ),
    engine: Engine = Depends(get_signals_ro_engine_dep),
) -> LiveSignalsSnapshot:
    """Return active real-world signals and per-feed freshness telemetry (<10 ms read-only)."""
    return get_live_signals_snapshot(engine, source=source)
