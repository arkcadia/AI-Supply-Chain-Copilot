"""Milestone 5 tests: HiGHS MILP portfolio optimizer, FastMCP tool, and /api/v1/optimize."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from data.generator import generate_synthetic_dataset, load_dataset_to_db
from src.agent.mcp_adapter import build_local_tools
from src.api.main import create_app
from src.api.routes.predict import get_delay_predictor_dep
from src.api.routes.simulate import get_readonly_engine_dep
from src.core.db import build_engine
from src.mcp_server.optimizer import OptimizePortfolioInput, optimize_reroute_portfolio
from src.ml.predict import DelayPredictor
from src.ml.train import train_delay_model


@pytest.fixture(scope="module")
def optimizer_env(tmp_path_factory: pytest.TempPathFactory):
    tmp_path = tmp_path_factory.mktemp("optimizer_env")
    db_url = f"sqlite:///{tmp_path / 'opt.db'}"
    rw_engine = build_engine(db_url, readonly=False)
    ro_engine = build_engine(db_url, readonly=True)

    dataset = generate_synthetic_dataset(seed=42, n_shipments=150)
    load_dataset_to_db(dataset, rw_engine)

    model_dir = tmp_path / "models"
    train_delay_model(
        dataset=dataset,
        seed=42,
        model_artifact_dir=model_dir,
        mlflow_tracking_uri=f"sqlite:///{tmp_path / 'mlflow.db'}",
        experiment_name="test-optimizer",
    )
    predictor = DelayPredictor.from_artifact_dir(model_dir, auto_train=False)

    app = create_app()
    app.dependency_overrides[get_readonly_engine_dep] = lambda: ro_engine
    app.dependency_overrides[get_delay_predictor_dep] = lambda: predictor

    delayed_ids = (
        dataset.shipments[dataset.shipments["is_delayed"]]["shipment_id"].head(6).tolist()
    )
    return TestClient(app), ro_engine, predictor, delayed_ids


def test_milp_optimizer_respects_budget_carrier_and_hub_constraints(optimizer_env) -> None:
    _, ro_engine, predictor, shipment_ids = optimizer_env

    payload = OptimizePortfolioInput(
        shipment_ids=shipment_ids,
        max_budget_usd=18000.0,
        sla_penalty_per_delayed_shipment_usd=8000.0,
        max_hub_utilization_pct=90.0,
        carrier_capacity_limits={"CAR-002": 1},
    )
    result = optimize_reroute_portfolio(payload, engine=ro_engine, predictor=predictor)

    assert result.status == "optimal"
    assert result.solver == "scipy-highs-milp"
    assert result.shipments_evaluated == len(shipment_ids)
    assert len(result.allocations) == len(shipment_ids)
    assert result.total_incremental_cost_usd <= payload.max_budget_usd + 1e-6

    # Verify carrier capacity cap on CAR-002 is strictly satisfied
    car2_count = sum(1 for a in result.allocations if a.assigned_carrier_id == "CAR-002")
    assert car2_count <= 1

    # Verify no shipment remains assigned to the >90% overflow hub (WH-003 at 91.6%)
    assert all(a.assigned_warehouse_id != "WH-003" for a in result.allocations)


def test_milp_optimizer_reports_infeasibility_cleanly(optimizer_env) -> None:
    _, ro_engine, predictor, shipment_ids = optimizer_env

    # Set every carrier capacity to 0 -> mathematically infeasible
    zero_caps = {f"CAR-00{i}": 0 for i in range(1, 9)}
    payload = OptimizePortfolioInput(
        shipment_ids=shipment_ids[:2],
        max_budget_usd=50000.0,
        carrier_capacity_limits=zero_caps,
    )
    result = optimize_reroute_portfolio(payload, engine=ro_engine, predictor=predictor)
    assert result.status == "infeasible"
    assert result.allocations == []
    assert "Infeasible" in result.summary


def test_optimize_api_endpoint_and_mcp_tool_registration(optimizer_env) -> None:
    client, ro_engine, predictor, shipment_ids = optimizer_env

    res = client.post(
        "/api/v1/optimize",
        json={
            "shipment_ids": shipment_ids[:4],
            "max_budget_usd": 15000.0,
            "sla_penalty_per_delayed_shipment_usd": 6000.0,
            "max_hub_utilization_pct": 90.0,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "optimal"
    assert body["shipments_evaluated"] == 4
    assert body["total_incremental_cost_usd"] <= 15000.0

    # Unknown shipment IDs -> 404
    res_404 = client.post(
        "/api/v1/optimize",
        json={"shipment_ids": ["SHP-DOESNOTEXIST"], "max_budget_usd": 5000.0},
    )
    assert res_404.status_code == 404

    # Verify tool is wired into LangGraph local tools
    tools = build_local_tools(readonly_engine=ro_engine, predictor=predictor)
    tool_names = {t.name for t in tools}
    assert "optimize_reroute_portfolio" in tool_names
