"""Offline tests for Live World Mode (GDACS, Open-Meteo, GDELT, IMF PortWatch)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event

from data.generator import generate_synthetic_dataset, load_dataset_to_db
from src.agent.demo_llm import DeterministicDemoChatModel
from src.agent.graph import SupplyChainCopilotAgent
from src.agent.mcp_adapter import build_local_tools
from src.api.disruption_state import DisruptionManager
from src.api.main import create_app
from src.api.routes.disruptions import (
    get_disruption_manager_dep,
    get_disruptions_ro_engine_dep,
)
from src.api.routes.predict import (
    get_delay_predictor_dep,
    get_model_health_disruption_dep,
    get_model_health_ro_engine_dep,
)
from src.api.routes.signals import get_signals_ro_engine_dep
from src.api.routes.simulate import (
    get_readonly_engine_dep,
    get_simulate_disruption_dep,
)
from src.core.config import Settings
from src.core.schema import init_schema
from src.mcp_server.schema_linker import select_relevant_schema
from src.mcp_server.schemas import LiveSignalsQueryInput
from src.mcp_server.sql_guardrail import SQLGuardrailError, validate_and_sanitize_sql
from src.mcp_server.tools import execute_live_world_signals
from src.ml.predict import DelayPredictor
from src.ml.train import train_delay_model
from src.rag.embeddings import DeterministicHashEmbedder
from src.signals.fetchers.common import UpstreamFeedError, fetch_json_with_retry
from src.signals.fetchers.gdacs import parse_gdacs_geojson
from src.signals.fetchers.gdelt import parse_gdelt_hub_response
from src.signals.fetchers.open_meteo import parse_open_meteo_hub
from src.signals.fetchers.portwatch import parse_portwatch_features
from src.signals.fixtures import load_fixture_signals, seed_cached_signals
from src.signals.geography import HUB_GEO, distance_decay, haversine_km
from src.signals.overlay import LiveWorldOverlay, apply_live_signals_to_shipment
from src.signals.repository import (
    get_live_signals_snapshot,
    load_active_signals,
    prune_expired_signals,
    record_ingestion_run,
    upsert_signals,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "signals"
FIXED_NOW = datetime(2026, 4, 12, 12, 0, tzinfo=UTC)


def _read_fixture(name: str) -> dict:
    return json.loads((FIXTURES_DIR / name).read_text(encoding="utf-8"))


def _make_sqlite_engines(tmp_path: Path):
    db_file = tmp_path / "signals_test.db"
    rw_engine = create_engine(
        f"sqlite:///{db_file}", connect_args={"check_same_thread": False}
    )
    ro_engine = create_engine(
        f"sqlite:///{db_file}", connect_args={"check_same_thread": False}
    )

    @event.listens_for(ro_engine, "connect")
    def _set_ro(dbapi_conn, _conn_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA query_only = ON")
        cursor.close()

    init_schema(rw_engine)
    return rw_engine, ro_engine


# ---------------------------------------------------------------------------
# 1. Offline Parser Unit Tests (Recorded Fixtures + Edge-Case Rejections)
# ---------------------------------------------------------------------------


def test_gdacs_parser_keeps_red_and_orange_and_filters_green() -> None:
    payload = _read_fixture("gdacs_sample.json")
    signals = parse_gdacs_geojson(payload, now=FIXED_NOW)

    assert len(signals) == 2
    by_hazard = {s.hazard_type: s for s in signals}
    assert set(by_hazard.keys()) == {"cyclone", "flood"}
    assert by_hazard["cyclone"].severity == pytest.approx(0.95)
    assert by_hazard["flood"].severity == pytest.approx(0.65)
    assert by_hazard["cyclone"].raw_metrics["attribution"] == "GDACS (UN/EU)"
    assert "gdacs.org" in str(by_hazard["cyclone"].source_url)


def test_open_meteo_parser_triggers_on_storm_and_ignores_calm_seas() -> None:
    hub = HUB_GEO["WH-001"]
    assert (hub.anchorage_lat, hub.anchorage_lon) != (hub.lat, hub.lon)

    marine = _read_fixture("open_meteo_marine_sample.json")
    wind = _read_fixture("open_meteo_wind_sample.json")
    storm = parse_open_meteo_hub(hub, marine, wind, now=FIXED_NOW)
    assert storm is not None
    assert storm.source == "open_meteo"
    assert storm.hazard_type == "marine_storm"
    assert storm.lat == hub.anchorage_lat
    assert storm.lon == hub.anchorage_lon
    assert storm.raw_metrics["wave_height_m"] == pytest.approx(4.6)
    assert storm.raw_metrics["wind_gust_kmh"] == pytest.approx(78.4)

    calm_marine = {"daily": {"wave_height_max": [1.2, 1.4], "swell_wave_height_max": [0.8, 0.9]}}
    calm_wind = {"daily": {"wind_gusts_10m_max": [28.0, 32.0]}}
    assert parse_open_meteo_hub(hub, calm_marine, calm_wind, now=FIXED_NOW) is None


def test_gdelt_parser_enforces_trusted_domain_and_zscore_gate() -> None:
    hub = HUB_GEO["WH-003"]
    artlist = _read_fixture("gdelt_artlist_sample.json")
    timeline = _read_fixture("gdelt_timeline_sample.json")

    sig = parse_gdelt_hub_response(hub, artlist, timeline, now=FIXED_NOW)
    assert sig is not None
    assert sig.source == "gdelt"
    assert sig.hazard_type == "port_strike"
    assert sig.raw_metrics["lead_domain"] == "reuters.com"
    assert sig.raw_metrics["trusted_article_count"] == 2
    assert float(sig.raw_metrics["timeline_zscore"]) > 2.5

    # Untrusted articles only -> rejected
    untrusted_only = {"articles": [artlist["articles"][0]]}
    assert parse_gdelt_hub_response(hub, untrusted_only, timeline, now=FIXED_NOW) is None

    # Flat timeline (zscore < 2.5) -> rejected
    flat_timeline = {
        "timeline": [
            {"data": [{"date": f"d{i}", "value": 0.20 + (i % 2) * 0.01} for i in range(10)]}
        ]
    }
    assert parse_gdelt_hub_response(hub, artlist, flat_timeline, now=FIXED_NOW) is None


@pytest.mark.asyncio
async def test_fetch_json_with_retry_rejects_http_200_html_error_page() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            text="<html><body>GDELT rate limit exceeded</body></html>",
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(UpstreamFeedError, match="HTML instead of JSON"):
            await fetch_json_with_retry(
                client,
                "https://api.gdeltproject.org/mock",
                retries=0,
            )


def test_portwatch_parser_detects_chokepoint_drops_and_ignores_steady_lanes() -> None:
    payload = _read_fixture("portwatch_sample.json")
    signals = parse_portwatch_features(payload, now=FIXED_NOW)

    chokepoints = {s.affected_chokepoint_id: s for s in signals}
    assert set(chokepoints.keys()) == {"chokepoint1", "chokepoint4"}
    assert "chokepoint5" not in chokepoints  # Malacca steady baseline ignored
    assert float(chokepoints["chokepoint4"].raw_metrics["transit_drop_pct"]) > 15.0
    assert float(chokepoints["chokepoint1"].raw_metrics["transit_drop_pct"]) > 15.0


# ---------------------------------------------------------------------------
# 2. Haversine Decay & Deterministic Feature-Delta Overlay Tests
# ---------------------------------------------------------------------------


def test_haversine_and_distance_decay_math() -> None:
    assert haversine_km(51.9244, 4.4777, 51.9244, 4.4777) == pytest.approx(0.0, abs=1e-6)
    assert distance_decay(0.0, 500.0) == pytest.approx(1.0)
    assert distance_decay(250.0, 500.0) == pytest.approx(0.5)
    assert distance_decay(600.0, 500.0) == pytest.approx(0.0)


def test_live_world_overlay_applies_spatial_deltas_and_provenance() -> None:
    signals = load_fixture_signals(FIXTURES_DIR, now=FIXED_NOW)
    assert len(signals) == 6

    # Sea shipment from Taiwan -> Rotterdam hits:
    # - GDACS Red Cyclone (near Taiwan)
    # - GDACS Orange Flood (near Rotterdam)
    # - Open-Meteo Marine Storm (Rotterdam offshore anchorage)
    # - PortWatch Bab el-Mandeb & Suez drops (APAC -> EU-West sea corridor!)
    sea_row = {
        "shipment_id": "SHP-TEST-SEA",
        "supplier_country": "Taiwan",
        "warehouse_id": "WH-001",
        "carrier_mode": "Sea",
        "weather_risk_index": 0.20,
        "port_congestion_index": 0.25,
        "warehouse_capacity_utilization_pct": 80.0,
    }
    shocked_sea = apply_live_signals_to_shipment(sea_row, signals)
    assert shocked_sea["weather_risk_index"] > sea_row["weather_risk_index"]
    assert shocked_sea["port_congestion_index"] > sea_row["port_congestion_index"]
    prov = shocked_sea.get("live_signal_provenance")
    assert isinstance(prov, list) and len(prov) >= 3
    sources = {item["source"] for item in prov}
    assert "gdacs" in sources
    assert "open_meteo" in sources
    assert "portwatch" in sources
    assert all(str(item["source_url"]).startswith("https://") for item in prov)

    # Air shipment on the exact same corridor must NOT receive PortWatch sea chokepoint penalty
    air_row = dict(sea_row, shipment_id="SHP-TEST-AIR", carrier_mode="Air")
    shocked_air = apply_live_signals_to_shipment(air_row, signals)
    air_sources = {item["source"] for item in shocked_air.get("live_signal_provenance", [])}
    assert "portwatch" not in air_sources

    # Shipment heading to Los Angeles WH-003 receives GDELT port_strike boost + utilization delta
    la_row = {
        "shipment_id": "SHP-TEST-LA",
        "supplier_country": "Mexico",
        "warehouse_id": "WH-003",
        "carrier_mode": "Road",
        "weather_risk_index": 0.15,
        "port_congestion_index": 0.30,
        "warehouse_capacity_utilization_pct": 84.0,
    }
    shocked_la = apply_live_signals_to_shipment(la_row, signals)
    assert shocked_la["port_congestion_index"] > la_row["port_congestion_index"]
    assert shocked_la["warehouse_capacity_utilization_pct"] > 84.0
    assert any(p["source"] == "gdelt" for p in shocked_la["live_signal_provenance"])

    # LiveWorldOverlay also elevates warehouse utilization on struck hubs
    overlay = LiveWorldOverlay(signals)
    wh_out = overlay.apply_to_warehouse(
        {
            "warehouse_id": "WH-003",
            "capacity_utilization_pct": 85.0,
            "avg_port_congestion": 0.40,
        }
    )
    assert wh_out["capacity_utilization_pct"] > 85.0
    assert wh_out["avg_port_congestion"] > 0.40


# ---------------------------------------------------------------------------
# 3. Repository Upsert, Expiry Pruning & Freshness Watermark Tests
# ---------------------------------------------------------------------------


def test_repository_upsert_prune_and_freshness_states(tmp_path: Path) -> None:
    rw_engine, ro_engine = _make_sqlite_engines(tmp_path)

    # Initially empty
    empty_snap = get_live_signals_snapshot(ro_engine, now=FIXED_NOW)
    assert empty_snap.overall_freshness == "EMPTY"
    assert empty_snap.active_count == 0

    # Seed degraded offline snapshot -> CACHED
    seeded = seed_cached_signals(rw_engine, fixtures_dir=FIXTURES_DIR, now=FIXED_NOW)
    assert seeded == 6
    cached_snap = get_live_signals_snapshot(ro_engine, now=FIXED_NOW)
    assert cached_snap.overall_freshness == "CACHED"
    assert cached_snap.active_count == 6

    # Mark all 4 sources "ok" at FIXED_NOW -> FRESH
    for src in ("gdacs", "open_meteo", "gdelt", "portwatch"):
        record_ingestion_run(
            rw_engine, source=src, status="ok", records_ingested=1, now=FIXED_NOW
        )
    fresh_snap = get_live_signals_snapshot(ro_engine, now=FIXED_NOW + timedelta(hours=1))
    assert fresh_snap.overall_freshness == "FRESH"

    # Advance 10 days -> all feeds exceed staleness window -> STALE
    stale_snap = get_live_signals_snapshot(ro_engine, now=FIXED_NOW + timedelta(days=10))
    assert stale_snap.overall_freshness == "STALE"

    # Pruning 40 days later removes expired fixtures
    pruned = prune_expired_signals(rw_engine, now=FIXED_NOW + timedelta(days=40))
    assert pruned == 6
    assert load_active_signals(ro_engine, now=FIXED_NOW + timedelta(days=40)) == []


def test_upsert_signals_is_idempotent(tmp_path: Path) -> None:
    rw_engine, ro_engine = _make_sqlite_engines(tmp_path)
    signals = load_fixture_signals(FIXTURES_DIR, now=FIXED_NOW)
    assert upsert_signals(rw_engine, signals) == 6
    assert upsert_signals(rw_engine, signals) == 6
    assert len(load_active_signals(ro_engine, now=FIXED_NOW)) == 6


# ---------------------------------------------------------------------------
# 4. FastAPI, DisruptionManager, PSI Drift, sqlglot & FastMCP Integration
# ---------------------------------------------------------------------------


def test_live_world_api_disruption_overlay_and_psi_drift(tmp_path: Path) -> None:
    rw_engine, ro_engine = _make_sqlite_engines(tmp_path)
    dataset = generate_synthetic_dataset(seed=42, n_shipments=240)
    load_dataset_to_db(dataset, rw_engine)
    seed_cached_signals(rw_engine, fixtures_dir=FIXTURES_DIR)

    model_dir = tmp_path / "models"
    train_delay_model(
        dataset=dataset,
        seed=42,
        model_artifact_dir=model_dir,
        mlflow_tracking_uri=f"sqlite:///{tmp_path / 'mlflow.db'}",
        from_db=False,
    )
    predictor = DelayPredictor.from_artifact_dir(model_dir)
    manager = DisruptionManager()

    app = create_app(Settings(demo_mode=True, use_hash_embedder=True))
    app.dependency_overrides[get_signals_ro_engine_dep] = lambda: ro_engine
    app.dependency_overrides[get_disruptions_ro_engine_dep] = lambda: ro_engine
    app.dependency_overrides[get_readonly_engine_dep] = lambda: ro_engine
    app.dependency_overrides[get_model_health_ro_engine_dep] = lambda: ro_engine
    app.dependency_overrides[get_disruption_manager_dep] = lambda: manager
    app.dependency_overrides[get_simulate_disruption_dep] = lambda: manager
    app.dependency_overrides[get_model_health_disruption_dep] = lambda: manager
    app.dependency_overrides[get_delay_predictor_dep] = lambda: predictor

    client = TestClient(app)

    # 1. GET /api/v1/signals/live reads strictly from DB
    sig_resp = client.get("/api/v1/signals/live")
    assert sig_resp.status_code == 200
    sig_body = sig_resp.json()
    assert sig_body["overall_freshness"] == "CACHED"
    assert sig_body["active_count"] == 6

    # Filter by source
    gdacs_resp = client.get("/api/v1/signals/live?source=gdacs")
    assert gdacs_resp.status_code == 200
    assert gdacs_resp.json()["active_count"] == 2

    # 2. Baseline model health has zero PSI drift
    base_health = client.get("/api/v1/model/health").json()
    assert base_health["max_psi"] == 0.0

    # 3. Activate Live World Mode via POST /api/v1/disruptions/apply
    apply_resp = client.post("/api/v1/disruptions/apply", json={"preset_id": "live_world"})
    assert apply_resp.status_code == 200
    applied = apply_resp.json()
    assert applied["mode"] == "live_world"
    assert applied["active_preset_id"] == "live_world"
    assert applied["live_signal_count"] == 6
    assert applied["live_freshness"] == "CACHED"

    # 4. Shipments endpoint now surfaces live_signal_provenance on exposed lanes
    shipments = client.get("/api/v1/shipments?limit=80").json()
    with_prov = [s for s in shipments if s.get("live_signal_provenance")]
    assert len(with_prov) > 0
    assert all(
        p["source_url"].startswith("https://")
        for s in with_prov
        for p in s["live_signal_provenance"]
    )

    # 5. Model health PSI rises non-trivially under Live World signals
    live_health = client.get("/api/v1/model/health").json()
    assert live_health["active_disruption_id"] == "live_world"
    assert live_health["max_psi"] > 0.0

    # 6. Reset restores baseline
    reset_resp = client.post("/api/v1/disruptions/reset")
    assert reset_resp.status_code == 200
    assert reset_resp.json()["mode"] == "baseline"
    assert client.get("/api/v1/model/health").json()["max_psi"] == 0.0


def test_sqlglot_allowlist_and_schema_linker_support_live_world_signals() -> None:
    sanitized = validate_and_sanitize_sql(
        "SELECT source, hazard_type, title, severity FROM live_world_signals ORDER BY severity DESC"
    )
    assert "live_world_signals" in sanitized
    assert "LIMIT 50" in sanitized

    with pytest.raises(SQLGuardrailError):
        validate_and_sanitize_sql("DELETE FROM live_world_signals WHERE source = 'gdacs'")

    linked = select_relevant_schema("Which active GDACS cyclones or Suez chokepoint drops exist?")
    assert any(spec.name == "live_world_signals" for spec in linked)


@pytest.mark.asyncio
async def test_mcp_tool_and_demo_agent_query_live_world_signals(tmp_path: Path) -> None:
    rw_engine, ro_engine = _make_sqlite_engines(tmp_path)
    seed_cached_signals(rw_engine, fixtures_dir=FIXTURES_DIR)

    snap = execute_live_world_signals(LiveSignalsQueryInput(limit=10), engine=ro_engine)
    assert snap.active_count == 6

    tools = build_local_tools(
        readonly_engine=ro_engine,
        embedder=DeterministicHashEmbedder(),
    )
    assert "get_live_world_signals" in {t.name for t in tools}

    agent = SupplyChainCopilotAgent(llm=DeterministicDemoChatModel(), tools=tools)
    res = await agent.ainvoke(
        "What active Live World signals or chokepoint disruptions are active?"
    )
    assert "get_live_world_signals" in res.tools_invoked
    assert "Bab el-Mandeb" in res.answer or "Krathon" in res.answer
    assert "https://" in res.answer


@pytest.mark.asyncio
async def test_ingestion_worker_tolerates_partial_upstream_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import scripts.ingest_live_signals as worker

    rw_engine, ro_engine = _make_sqlite_engines(tmp_path)
    fixture_sigs = load_fixture_signals(FIXTURES_DIR, now=FIXED_NOW)
    gdacs_sigs = [s for s in fixture_sigs if s.source == "gdacs"]
    pw_sigs = [s for s in fixture_sigs if s.source == "portwatch"]

    async def ok_gdacs(_client, *, now=None):
        return gdacs_sigs

    async def ok_portwatch(_client, *, now=None):
        return pw_sigs

    async def ok_empty(_client, *, now=None):
        return []

    async def fail_gdelt(_client, *, now=None):
        raise UpstreamFeedError("GDELT HTTP 503 simulated outage")

    monkeypatch.setattr(
        worker,
        "_SOURCE_FETCHERS",
        (
            ("gdacs", ok_gdacs),
            ("open_meteo", ok_empty),
            ("gdelt", fail_gdelt),
            ("portwatch", ok_portwatch),
        ),
    )

    summary = await worker.ingest_live_signals_async(rw_engine, now=FIXED_NOW)
    assert summary["total_upserted"] == len(gdacs_sigs) + len(pw_sigs)
    assert summary["sources"]["gdelt"]["status"] == "error"
    assert summary["sources"]["gdacs"]["status"] == "ok"

    snap = get_live_signals_snapshot(ro_engine, now=FIXED_NOW + timedelta(minutes=5))
    by_src = {s.source: s for s in snap.sources}
    assert by_src["gdacs"].freshness == "FRESH"
    assert by_src["portwatch"].freshness == "FRESH"
    assert by_src["gdelt"].last_status == "error"
    assert snap.active_count == len(gdacs_sigs) + len(pw_sigs)

