"""Decoupled async ingestion worker for Live World Mode global signals.

Fetches free, keyless real-world feeds concurrently (GDACS, Open-Meteo Marine + Forecast,
GDELT 2.0 DOC API, IMF PortWatch), validates through Pydantic v2, upserts into
`live_world_signals`, prunes expired records, and writes per-source watermarks to
`signal_ingestion_runs`.

Usage:
    uv run python -m scripts.ingest_live_signals
    uv run python -m scripts.ingest_live_signals --from-fixtures
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy.engine import Engine

from src.core.db import get_engine
from src.core.logging import configure_logging, get_logger
from src.core.schema import init_schema
from src.signals.fetchers.gdacs import fetch_gdacs_signals
from src.signals.fetchers.gdelt import fetch_gdelt_signals
from src.signals.fetchers.open_meteo import fetch_open_meteo_signals
from src.signals.fetchers.portwatch import fetch_portwatch_signals
from src.signals.fixtures import seed_cached_signals
from src.signals.repository import (
    prune_expired_signals,
    record_ingestion_run,
    upsert_signals,
)
from src.signals.schemas import LiveWorldSignal, SignalSource

logger = get_logger(__name__)

_SOURCE_FETCHERS = (
    ("gdacs", fetch_gdacs_signals),
    ("open_meteo", fetch_open_meteo_signals),
    ("gdelt", fetch_gdelt_signals),
    ("portwatch", fetch_portwatch_signals),
)


async def _run_single_source(
    source: SignalSource,
    fetcher,
    client: httpx.AsyncClient,
    now: datetime,
) -> tuple[SignalSource, list[LiveWorldSignal] | None, str | None]:
    try:
        signals = await fetcher(client, now=now)
        return source, signals, None
    except Exception as exc:
        logger.warning("Upstream feed '%s' ingestion failed: %s", source, exc)
        return source, None, str(exc)


async def ingest_live_signals_async(
    engine: Engine | None = None,
    *,
    now: datetime | None = None,
    timeout_s: float = 20.0,
) -> dict[str, Any]:
    """Fetch all 4 keyless feeds concurrently and upsert validated records into the DB."""
    target_engine = engine or get_engine()
    init_schema(target_engine)
    current = now or datetime.now(UTC)

    headers = {
        "User-Agent": "AI-Supply-Chain-Copilot/0.1 (live-world-signals-worker)",
        "Accept": "application/json",
    }
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(timeout_s),
        headers=headers,
        follow_redirects=True,
    ) as client:
        results = await asyncio.gather(
            *[
                _run_single_source(src, fn, client, current)  # type: ignore[arg-type]
                for src, fn in _SOURCE_FETCHERS
            ]
        )

    total_upserted = 0
    per_source: dict[str, dict[str, Any]] = {}
    for source, signals, error_msg in results:
        if error_msg is not None or signals is None:
            record_ingestion_run(
                target_engine,
                source=source,
                status="error",
                records_ingested=0,
                error_message=error_msg or "Unknown upstream error",
                now=current,
            )
            per_source[source] = {"status": "error", "records": 0, "error": error_msg}
            continue

        written = upsert_signals(target_engine, signals)
        total_upserted += written
        record_ingestion_run(
            target_engine,
            source=source,
            status="ok",
            records_ingested=written,
            now=current,
        )
        per_source[source] = {"status": "ok", "records": written}

    pruned = prune_expired_signals(target_engine, now=current)
    return {
        "ingested_at_utc": current.isoformat(),
        "total_upserted": total_upserted,
        "pruned_expired": pruned,
        "sources": per_source,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Ingest Live World Mode signals (GDACS, Open-Meteo, GDELT, IMF PortWatch)."
    )
    parser.add_argument(
        "--from-fixtures",
        action="store_true",
        help="Seed offline recorded fixture snapshots (no external network calls).",
    )
    args = parser.parse_args()

    configure_logging("INFO")
    engine = get_engine()
    if args.from_fixtures:
        count = seed_cached_signals(engine, status="degraded")
        logger.info("Seeded %d cached Live World signals from recorded fixtures.", count)
        return

    summary = asyncio.run(ingest_live_signals_async(engine))
    logger.info("Live World signal ingestion complete: %s", summary)


if __name__ == "__main__":
    main()
