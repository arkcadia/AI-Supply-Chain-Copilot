"""Tests for dynamic disruption replay overlay and live PSI model health monitoring."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from data.generator import generate_synthetic_dataset, load_dataset_to_db
from src.api.disruption_state import DisruptionManager
from src.api.main import create_app
from src.api.routes.disruptions import get_disruption_manager_dep
from src.api.routes.predict import (
    get_delay_predictor_dep,
    get_model_health_disruption_dep,
    get_model_health_ro_engine_dep,
)
from src.api.routes.simulate import get_readonly_engine_dep, get_simulate_disruption_dep
from src.core.db import build_engine
from src.ml.predict import DelayPredictor
from src.ml.train import train_delay_model


@pytest.fixture(scope="module")
def disruption_env(tmp_path_factory: pytest.TempPathFactory):
    tmp_path = tmp_path_factory.mktemp("disruptions_env")
    db_url = f"sqlite:///{tmp_path / 'disruptions_test.db'}"
    rw_engine = build_engine(db_url, readonly=False)
    ro_engine = build_engine(db_url, readonly=True)

    dataset = generate_synthetic_dataset(seed=42, n_shipments=240)
    load_dataset_to_db(dataset, rw_engine)

    model_dir = tmp_path / "models"
    train_delay_model(
        seed=42,
        model_artifact_dir=model_dir,
        mlflow_tracking_uri=f"sqlite:///{tmp_path / 'mlflow.db'}",
        experiment_name="test-disruptions-ml",
    )
    predictor = DelayPredictor.from_artifact_dir(model_dir, auto_train=False)
    manager = DisruptionManager()

    app = create_app()
    app.dependency_overrides[get_readonly_engine_dep] = lambda: ro_engine
    app.dependency_overrides[get_model_health_ro_engine_dep] = lambda: ro_engine
    app.dependency_overrides[get_delay_predictor_dep] = lambda: predictor
    app.dependency_overrides[get_disruption_manager_dep] = lambda: manager
    app.dependency_overrides[get_model_health_disruption_dep] = lambda: manager
    app.dependency_overrides[get_simulate_disruption_dep] = lambda: manager

    return TestClient(app), manager


def test_disruption_apply_triggers_live_psi_drift_and_reset_restores_baseline(
    disruption_env,
) -> None:
    client, manager = disruption_env
    manager.reset()

    # Baseline health is nominal with 0 PSI
    res_base_health = client.get("/api/v1/model/health")
    assert res_base_health.status_code == 200
    base_health = res_base_health.json()
    assert base_health["active_disruption_id"] is None
    assert base_health["overall_status"] == "nominal"
    assert base_health["max_psi"] == 0.0
    assert len(base_health["features"]) == 4

    base_warehouses = client.get("/api/v1/warehouses").json()
    base_la = next(w for w in base_warehouses if w["warehouse_id"] == "WH-003")

    # Apply network-wide peak season surge shock
    res_apply = client.post(
        "/api/v1/disruptions/apply",
        json={"preset_id": "peak_season_surge"},
    )
    assert res_apply.status_code == 200
    applied = res_apply.json()
    assert applied["active_preset_id"] == "peak_season_surge"
    assert len(applied["presets"]) == 4

    # Live model health detects real PSI shift in perturbed features
    res_shock_health = client.get("/api/v1/model/health")
    assert res_shock_health.status_code == 200
    shock_health = res_shock_health.json()
    assert shock_health["active_disruption_id"] == "peak_season_surge"
    assert shock_health["max_psi"] > 0.1
    assert shock_health["overall_status"] in ("watch", "drift_detected")

    shock_warehouses = client.get("/api/v1/warehouses").json()
    shock_la = next(w for w in shock_warehouses if w["warehouse_id"] == "WH-003")
    assert shock_la["capacity_utilization_pct"] >= base_la["capacity_utilization_pct"]

    # Reset restores baseline non-destructively
    res_reset = client.post("/api/v1/disruptions/reset")
    assert res_reset.status_code == 200
    assert res_reset.json()["active_preset_id"] is None

    res_restored_health = client.get("/api/v1/model/health")
    assert res_restored_health.json()["overall_status"] == "nominal"
    assert res_restored_health.json()["max_psi"] == 0.0


def test_unknown_disruption_preset_returns_404(disruption_env) -> None:
    client, _ = disruption_env
    res = client.post("/api/v1/disruptions/apply", json={"preset_id": "solar_flare"})
    assert res.status_code == 404


def test_disruption_write_endpoints_enforce_rate_limit(
    disruption_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    from src.api import rate_limit

    client, _ = disruption_env
    tight_limiter = rate_limit.SlidingWindowRateLimiter(max_requests=1, window_seconds=60)
    monkeypatch.setattr(rate_limit, "get_write_rate_limiter", lambda: tight_limiter)

    headers = {"X-Forwarded-For": "198.51.100.7"}
    first = client.post(
        "/api/v1/disruptions/apply",
        json={"preset_id": "peak_season_surge"},
        headers=headers,
    )
    assert first.status_code == 200
    second = client.post(
        "/api/v1/disruptions/apply",
        json={"preset_id": "peak_season_surge"},
        headers=headers,
    )
    assert second.status_code == 429
    assert int(second.headers["Retry-After"]) >= 1

    # Reset uses its own path bucket and also enforces rate limit
    assert client.post("/api/v1/disruptions/reset", headers=headers).status_code == 200
    assert client.post("/api/v1/disruptions/reset", headers=headers).status_code == 429
