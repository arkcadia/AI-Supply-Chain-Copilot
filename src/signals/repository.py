"""Database repository for live_world_signals and signal_ingestion_runs (Postgres + SQLite)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, desc, select
from sqlalchemy.engine import Engine

from src.core.schema import (
    init_schema,
    live_world_signals_table,
    signal_ingestion_runs_table,
)
from src.signals.schemas import (
    FreshnessState,
    LiveSignalsSnapshot,
    LiveWorldSignal,
    SignalSource,
    SourceFreshness,
)

ALL_SIGNAL_SOURCES: tuple[SignalSource, ...] = ("gdacs", "open_meteo", "gdelt", "portwatch")

# Per-source staleness thresholds aligned with upstream update cadences
_FRESH_MAX_AGE: dict[SignalSource, timedelta] = {
    "gdacs": timedelta(hours=6),
    "open_meteo": timedelta(hours=6),
    "gdelt": timedelta(hours=6),
    "portwatch": timedelta(days=9),  # Weekly Tuesday updates
}


def _iso_utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat()


def _parse_iso(raw: str | datetime) -> datetime:
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=UTC)
    text_val = raw.replace("Z", "+00:00")
    dt = datetime.fromisoformat(text_val)
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def upsert_signals(engine: Engine, signals: list[LiveWorldSignal]) -> int:
    """Idempotently upsert normalized LiveWorldSignal rows into live_world_signals."""
    init_schema(engine)
    if not signals:
        return 0

    rows = [
        {
            "signal_id": s.signal_id,
            "source": s.source,
            "hazard_type": s.hazard_type,
            "title": s.title,
            "severity": float(s.severity),
            "lat": float(s.lat),
            "lon": float(s.lon),
            "blast_radius_km": float(s.blast_radius_km),
            "affected_chokepoint_id": s.affected_chokepoint_id,
            "observed_at": _iso_utc(s.observed_at),
            "expires_at": _iso_utc(s.expires_at),
            "source_url": str(s.source_url),
            "raw_metrics": json.dumps(s.raw_metrics, sort_keys=True),
        }
        for s in signals
    ]

    with engine.begin() as conn:
        ids = [r["signal_id"] for r in rows]
        conn.execute(
            delete(live_world_signals_table).where(
                live_world_signals_table.c.signal_id.in_(ids)
            )
        )
        conn.execute(live_world_signals_table.insert(), rows)

    return len(rows)


def prune_expired_signals(engine: Engine, *, now: datetime | None = None) -> int:
    """Delete expired rows from live_world_signals."""
    init_schema(engine)
    cutoff = _iso_utc(now or datetime.now(UTC))
    with engine.begin() as conn:
        result = conn.execute(
            delete(live_world_signals_table).where(
                live_world_signals_table.c.expires_at < cutoff
            )
        )
    return int(result.rowcount or 0)


def record_ingestion_run(
    engine: Engine,
    *,
    source: SignalSource,
    status: str,
    records_ingested: int = 0,
    error_message: str | None = None,
    now: datetime | None = None,
) -> None:
    """Append a watermark record to signal_ingestion_runs."""
    init_schema(engine)
    ts = _iso_utc(now or datetime.now(UTC))
    last_success = ts if status in ("ok", "degraded") else None

    # Carry forward previous last_success_at on error so UI can show age of cached data
    if last_success is None:
        with engine.connect() as conn:
            prev = conn.execute(
                select(signal_ingestion_runs_table.c.last_success_at)
                .where(
                    signal_ingestion_runs_table.c.source == source,
                    signal_ingestion_runs_table.c.last_success_at.is_not(None),
                )
                .order_by(desc(signal_ingestion_runs_table.c.id))
                .limit(1)
            ).scalar()
            if prev:
                last_success = str(prev)

    with engine.begin() as conn:
        conn.execute(
            signal_ingestion_runs_table.insert(),
            {
                "source": source,
                "last_success_at": last_success,
                "last_attempt_at": ts,
                "status": status,
                "records_ingested": int(records_ingested),
                "error_message": error_message[:500] if error_message else None,
            },
        )


def _row_to_signal(r: dict[str, Any]) -> LiveWorldSignal:
    raw_metrics = r.get("raw_metrics")
    parsed_metrics: dict[str, float | str] = {}
    if isinstance(raw_metrics, str) and raw_metrics.strip():
        try:
            loaded = json.loads(raw_metrics)
            if isinstance(loaded, dict):
                parsed_metrics = loaded
        except ValueError:
            parsed_metrics = {}
    elif isinstance(raw_metrics, dict):
        parsed_metrics = raw_metrics

    return LiveWorldSignal(
        signal_id=str(r["signal_id"]),
        source=r["source"],
        hazard_type=r["hazard_type"],
        title=str(r["title"]),
        severity=float(r["severity"]),
        lat=float(r["lat"]),
        lon=float(r["lon"]),
        blast_radius_km=float(r["blast_radius_km"]),
        affected_chokepoint_id=(
            str(r["affected_chokepoint_id"]) if r.get("affected_chokepoint_id") else None
        ),
        observed_at=_parse_iso(r["observed_at"]),
        expires_at=_parse_iso(r["expires_at"]),
        source_url=str(r["source_url"]),
        raw_metrics=parsed_metrics,
    )


def load_active_signals(
    engine: Engine,
    *,
    now: datetime | None = None,
    source: SignalSource | None = None,
    limit: int = 100,
) -> list[LiveWorldSignal]:
    """Read active (unexpired) live_world_signals strictly via read-only SELECT."""
    cutoff = _iso_utc(now or datetime.now(UTC))
    stmt = (
        select(live_world_signals_table)
        .where(live_world_signals_table.c.expires_at >= cutoff)
        .order_by(
            desc(live_world_signals_table.c.severity),
            desc(live_world_signals_table.c.observed_at),
        )
        .limit(limit)
    )
    if source is not None:
        stmt = stmt.where(live_world_signals_table.c.source == source)

    try:
        with engine.connect() as conn:
            rows = conn.execute(stmt).mappings().all()
    except Exception:
        # Table may not yet exist on an unmigrated DB — fail gracefully with empty list
        return []

    signals: list[LiveWorldSignal] = []
    for r in rows:
        try:
            signals.append(_row_to_signal(dict(r)))
        except Exception:
            continue
    return signals


def get_live_signals_snapshot(
    engine: Engine,
    *,
    now: datetime | None = None,
    source: SignalSource | None = None,
) -> LiveSignalsSnapshot:
    """Read active signals and per-feed ingestion freshness watermarks (<10 ms read-only)."""
    current = now or datetime.now(UTC)
    signals = load_active_signals(engine, now=current, source=source)

    count_by_source: dict[str, int] = {s: 0 for s in ALL_SIGNAL_SOURCES}
    for sig in signals:
        count_by_source[sig.source] = count_by_source.get(sig.source, 0) + 1

    latest_run_by_source: dict[str, dict[str, Any]] = {}
    try:
        with engine.connect() as conn:
            run_rows = (
                conn.execute(
                    select(signal_ingestion_runs_table).order_by(
                        desc(signal_ingestion_runs_table.c.id)
                    )
                )
                .mappings()
                .all()
            )
            for row in run_rows:
                src = str(row["source"])
                if src not in latest_run_by_source:
                    latest_run_by_source[src] = dict(row)
    except Exception:
        latest_run_by_source = {}

    source_reports: list[SourceFreshness] = []
    for src in ALL_SIGNAL_SOURCES:
        run = latest_run_by_source.get(src)
        active_cnt = count_by_source.get(src, 0)
        if run is None:
            freshness: FreshnessState = "CACHED" if active_cnt > 0 else "EMPTY"
            source_reports.append(
                SourceFreshness(
                    source=src,
                    freshness=freshness,
                    last_status="never",
                    active_signals=active_cnt,
                )
            )
            continue

        status_val = str(run["status"])
        last_success_str = str(run["last_success_at"]) if run.get("last_success_at") else None
        last_attempt_str = str(run["last_attempt_at"]) if run.get("last_attempt_at") else None

        if status_val == "degraded":
            freshness = "CACHED"
        elif status_val == "error":
            freshness = "CACHED" if active_cnt > 0 else "STALE"
        elif last_success_str:
            age = current - _parse_iso(last_success_str)
            freshness = "FRESH" if age <= _FRESH_MAX_AGE[src] else "STALE"
        else:
            freshness = "EMPTY"

        source_reports.append(
            SourceFreshness(
                source=src,
                freshness=freshness,
                last_status=status_val,  # type: ignore[arg-type]
                last_success_at=last_success_str,
                last_attempt_at=last_attempt_str,
                records_ingested=int(run.get("records_ingested") or 0),
                active_signals=active_cnt,
                error_message=str(run["error_message"]) if run.get("error_message") else None,
            )
        )

    states = {r.freshness for r in source_reports}
    if states == {"EMPTY"}:
        overall: FreshnessState = "EMPTY"
    elif "FRESH" in states and "STALE" not in states and "CACHED" not in states:
        overall = "FRESH"
    elif ("CACHED" in states and "STALE" not in states) or "FRESH" in states:
        overall = "CACHED"
    else:
        overall = "STALE"

    return LiveSignalsSnapshot(
        overall_freshness=overall,
        active_count=len(signals),
        as_of_utc=_iso_utc(current),
        signals=signals,
        sources=source_reports,
    )
