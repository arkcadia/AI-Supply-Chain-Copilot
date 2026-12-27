"""Offline recorded fixture loader and deterministic cached signal seed helper."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy.engine import Engine

from src.signals.fetchers.gdacs import parse_gdacs_geojson
from src.signals.fetchers.gdelt import parse_gdelt_hub_response
from src.signals.fetchers.open_meteo import parse_open_meteo_hub
from src.signals.fetchers.portwatch import parse_portwatch_features
from src.signals.geography import HUB_GEO
from src.signals.repository import ALL_SIGNAL_SOURCES, record_ingestion_run, upsert_signals
from src.signals.schemas import LiveWorldSignal, make_signal_id

DEFAULT_FIXTURES_DIR = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "signals"


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _builtin_cached_signals(now: datetime) -> list[LiveWorldSignal]:
    """Self-contained cached snapshot for lean Docker images where tests/ is excluded."""
    return [
        LiveWorldSignal(
            signal_id=make_signal_id("gdacs", "TC-1001124"),
            source="gdacs",
            hazard_type="cyclone",
            title="East China Sea Tropical Cyclone Advisory (Replay Snapshot)",
            severity=0.95,
            lat=24.6,
            lon=122.4,
            blast_radius_km=850.0,
            affected_chokepoint_id=None,
            observed_at=now - timedelta(hours=2),
            expires_at=now + timedelta(hours=72),
            source_url="https://www.gdacs.org/report.aspx?eventtype=TC&eventid=1001124",
            raw_metrics={
                "alert_level": "RED",
                "event_type": "TC",
                "country": "Taiwan, China",
                "alert_score": 2.4,
                "attribution": "GDACS (UN/EU)",
                "snapshot_mode": "fallback_fixture",
            },
        ),
        LiveWorldSignal(
            signal_id=make_signal_id("gdacs", "FL-1102941"),
            source="gdacs",
            hazard_type="flood",
            title="North Sea & Rhine-Meuse Coastal Surge Alert",
            severity=0.65,
            lat=51.9,
            lon=4.35,
            blast_radius_km=350.0,
            affected_chokepoint_id=None,
            observed_at=now - timedelta(hours=1),
            expires_at=now + timedelta(days=30),
            source_url="https://www.gdacs.org/report.aspx?eventtype=FL&eventid=1102941",
            raw_metrics={
                "alert_level": "ORANGE",
                "event_type": "FL",
                "country": "Netherlands",
                "alert_score": 1.6,
                "attribution": "GDACS (UN/EU)",
            },
        ),
        LiveWorldSignal(
            signal_id=make_signal_id("open_meteo", "WH-001-marine"),
            source="open_meteo",
            hazard_type="marine_storm",
            title="Offshore Marine Storm — Rotterdam EuroHub (waves 4.6m, gusts 78 km/h)",
            severity=0.648,
            lat=52.05,
            lon=3.85,
            blast_radius_km=320.0,
            affected_chokepoint_id=None,
            observed_at=now,
            expires_at=now + timedelta(days=30),
            source_url=(
                "https://marine-api.open-meteo.com/v1/marine"
                "?latitude=52.05&longitude=3.85&daily=wave_height_max,swell_wave_height_max"
            ),
            raw_metrics={
                "warehouse_id": "WH-001",
                "wave_height_m": 4.6,
                "swell_height_m": 3.2,
                "wind_gust_kmh": 78.4,
            },
        ),
        LiveWorldSignal(
            signal_id=make_signal_id("gdelt", "WH-003-strike"),
            source="gdelt",
            hazard_type="port_strike",
            title=(
                "Los Angeles Gateway DC: Port of Los Angeles terminal labor slowdown "
                "pushes container dwell times higher"
            ),
            severity=1.0,
            lat=33.7701,
            lon=-118.2437,
            blast_radius_km=200.0,
            affected_chokepoint_id=None,
            observed_at=now,
            expires_at=now + timedelta(hours=48),
            source_url=(
                "https://www.reuters.com/world/us/"
                "port-los-angeles-terminal-slowdown-container-dwell-2026-04-12/"
            ),
            raw_metrics={
                "warehouse_id": "WH-003",
                "timeline_zscore": 6.4,
                "baseline_ratio": "8.2x 7d avg",
                "trusted_article_count": 2,
                "lead_domain": "reuters.com",
                "snapshot_mode": "fallback_fixture",
            },
        ),
        LiveWorldSignal(
            signal_id=make_signal_id("portwatch", "chokepoint4-drop"),
            source="portwatch",
            hazard_type="chokepoint_drop",
            title=(
                "Bab el-Mandeb Strait Transit Drop: -42.5% vs 90d baseline "
                "(30.4 vs 52.9 vessels/day)"
            ),
            severity=0.708,
            lat=12.5833,
            lon=43.3333,
            blast_radius_km=600.0,
            affected_chokepoint_id="chokepoint4",
            observed_at=now,
            expires_at=now + timedelta(days=30),
            source_url="https://portwatch.imf.org/pages/chokepoints",
            raw_metrics={
                "chokepoint_name": "Bab el-Mandeb Strait",
                "transit_7d_avg": 30.4,
                "transit_90d_avg": 52.9,
                "transit_drop_pct": 42.5,
            },
        ),
        LiveWorldSignal(
            signal_id=make_signal_id("portwatch", "chokepoint1-drop"),
            source="portwatch",
            hazard_type="chokepoint_drop",
            title="Suez Canal Transit Drop: -30.5% vs 90d baseline (43.0 vs 61.9 vessels/day)",
            severity=0.508,
            lat=30.5852,
            lon=32.2654,
            blast_radius_km=600.0,
            affected_chokepoint_id="chokepoint1",
            observed_at=now,
            expires_at=now + timedelta(days=30),
            source_url="https://portwatch.imf.org/pages/chokepoints",
            raw_metrics={
                "chokepoint_name": "Suez Canal",
                "transit_7d_avg": 43.0,
                "transit_90d_avg": 61.9,
                "transit_drop_pct": 30.5,
            },
        ),
    ]


def load_fixture_signals(
    fixtures_dir: Path | None = None,
    *,
    now: datetime | None = None,
    ttl_days: int = 30,
) -> list[LiveWorldSignal]:
    """Parse offline recorded fixtures (or built-in fallback) with fresh relative expiry."""
    current = now or datetime.now(UTC)
    target_dir = fixtures_dir or DEFAULT_FIXTURES_DIR

    required = (
        "gdacs_sample.json",
        "open_meteo_marine_sample.json",
        "open_meteo_wind_sample.json",
        "gdelt_artlist_sample.json",
        "gdelt_timeline_sample.json",
        "portwatch_sample.json",
    )
    if not all((target_dir / name).is_file() for name in required):
        return _builtin_cached_signals(current)

    signals: list[LiveWorldSignal] = []
    signals.extend(parse_gdacs_geojson(_load_json(target_dir / "gdacs_sample.json"), now=current))

    om_sig = parse_open_meteo_hub(
        HUB_GEO["WH-001"],
        _load_json(target_dir / "open_meteo_marine_sample.json"),
        _load_json(target_dir / "open_meteo_wind_sample.json"),
        now=current,
    )
    if om_sig is not None:
        signals.append(om_sig)

    gdelt_sig = parse_gdelt_hub_response(
        HUB_GEO["WH-003"],
        _load_json(target_dir / "gdelt_artlist_sample.json"),
        _load_json(target_dir / "gdelt_timeline_sample.json"),
        now=current,
    )
    if gdelt_sig is not None:
        signals.append(gdelt_sig)

    signals.extend(
        parse_portwatch_features(_load_json(target_dir / "portwatch_sample.json"), now=current)
    )

    # Keep realistic short TTLs per hazard type (48h for news spikes, 72h for storms)
    # unless explicitly overridden by caller.
    if ttl_days > 0:
        extended: list[LiveWorldSignal] = []
        for sig in signals:
            max_window = timedelta(hours=48) if sig.source == "gdelt" else timedelta(days=ttl_days)
            raw_with_tag = dict(sig.raw_metrics)
            raw_with_tag.setdefault("snapshot_mode", "fallback_fixture")
            extended.append(
                sig.model_copy(
                    update={
                        "observed_at": current,
                        "expires_at": current + max_window,
                        "raw_metrics": raw_with_tag,
                    }
                )
            )
        return extended

    return signals


def seed_cached_signals(
    engine: Engine,
    *,
    fixtures_dir: Path | None = None,
    now: datetime | None = None,
    status: str = "degraded",
) -> int:
    """Populate live_world_signals from recorded fixtures (marked CACHED/degraded by default)."""
    current = now or datetime.now(UTC)
    signals = load_fixture_signals(fixtures_dir=fixtures_dir, now=current)
    count = upsert_signals(engine, signals)
    by_source: dict[str, int] = {src: 0 for src in ALL_SIGNAL_SOURCES}
    for sig in signals:
        by_source[sig.source] = by_source.get(sig.source, 0) + 1
    for src in ALL_SIGNAL_SOURCES:
        record_ingestion_run(
            engine,
            source=src,
            status=status,
            records_ingested=by_source.get(src, 0),
            error_message=(
                "Seeded from recorded offline snapshot; run scripts/ingest_live_signals.py "
                "for fresh upstream telemetry."
                if status == "degraded"
                else None
            ),
            now=current,
        )
    return count
