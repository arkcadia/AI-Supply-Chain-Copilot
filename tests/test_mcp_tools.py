"""Milestone 3 tests: sqlglot guardrails, adversarial SQL attacks, and all 4 MCP tools."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from data.generator import generate_synthetic_dataset, load_dataset_to_db, write_rag_documents
from src.core.db import build_engine
from src.mcp_server.schemas import DocSearchInput, SimulateScenarioInput, SQLQueryInput
from src.mcp_server.server import create_mcp_server
from src.mcp_server.sql_guardrail import SQLGuardrailError, validate_and_sanitize_sql
from src.mcp_server.tools import (
    execute_delay_prediction,
    execute_doc_search,
    execute_readonly_sql,
    execute_scenario_simulation,
)
from src.ml.features import ShipmentFeatures
from src.ml.predict import DelayPredictor
from src.ml.train import train_delay_model
from src.rag.embeddings import DeterministicHashEmbedder
from src.rag.ingest import ingest_documents


@pytest.mark.parametrize(
    "malicious_sql",
    [
        "",
        "   ",
        "DROP TABLE shipments",
        "DELETE FROM shipments WHERE shipment_id = 'SHP-00001'",
        "UPDATE suppliers SET reliability_score = 1.0",
        "INSERT INTO carriers VALUES ('CAR-999', 'Evil', 'Air', 1.0, 1.0)",
        "ALTER TABLE shipments ADD COLUMN hacked TEXT",
        "GRANT ALL PRIVILEGES ON shipments TO readonly_user",
        "COPY shipments TO '/tmp/dump.csv'",
        "SELECT * FROM shipments; DROP TABLE suppliers;",
        "SELECT * INTO hacked_table FROM shipments",
        "WITH d AS (DELETE FROM shipments RETURNING *) SELECT * FROM d",
        "SELECT pg_sleep(10) FROM shipments",
        "SELECT * FROM pg_shadow",
        "SELECT * FROM pg_catalog.pg_roles",
        "/* harmless comment */ DROP TABLE shipments",
        "SELECT * FROM shipments LIMIT -5",
    ],
)
def test_sql_guardrail_blocks_adversarial_queries(malicious_sql: str) -> None:
    with pytest.raises(SQLGuardrailError):
        validate_and_sanitize_sql(malicious_sql)


def test_sql_guardrail_injects_and_caps_limit() -> None:
    sanitized = validate_and_sanitize_sql("SELECT supplier_id, name FROM suppliers")
    assert "LIMIT 50" in sanitized.upper()

    capped = validate_and_sanitize_sql("SELECT shipment_id FROM shipments LIMIT 99999")
    assert "LIMIT 500" in capped.upper()

    preserved = validate_and_sanitize_sql(
        "WITH top_sup AS (SELECT supplier_id, name FROM suppliers) SELECT name FROM top_sup LIMIT 5"
    )
    assert "LIMIT 5" in preserved.upper()


@pytest.fixture(scope="module")
def seeded_env(tmp_path_factory: pytest.TempPathFactory):
    """Create an isolated SQLite DB + RAG embeddings + trained XGBoost predictor."""
    tmp_path = tmp_path_factory.mktemp("mcp_env")
    db_url = f"sqlite:///{tmp_path / 'mcp_test.db'}"
    rw_engine = build_engine(db_url, readonly=False)
    ro_engine = build_engine(db_url, readonly=True)

    dataset = generate_synthetic_dataset(seed=42, n_shipments=250)
    load_dataset_to_db(dataset, rw_engine)

    docs_dir = tmp_path / "docs"
    write_rag_documents(docs_dir)
    embedder = DeterministicHashEmbedder(dim=384)
    ingest_documents(docs_dir=docs_dir, engine=rw_engine, embedder=embedder)

    model_dir = tmp_path / "models"
    train_delay_model(
        seed=42,
        model_artifact_dir=model_dir,
        mlflow_tracking_uri=f"sqlite:///{tmp_path / 'mlflow.db'}",
        experiment_name="test-mcp-ml",
    )
    predictor = DelayPredictor.from_artifact_dir(model_dir, auto_train=False)

    yield {
        "dataset": dataset,
        "ro_engine": ro_engine,
        "embedder": embedder,
        "predictor": predictor,
    }

    rw_engine.dispose()
    ro_engine.dispose()


def test_all_four_mcp_tools_end_to_end(seeded_env) -> None:
    ro_engine = seeded_env["ro_engine"]
    embedder = seeded_env["embedder"]
    predictor = seeded_env["predictor"]
    dataset = seeded_env["dataset"]

    # 1. query_supply_chain_sql (auto-LIMIT + safe aggregation)
    sql_res = execute_readonly_sql(
        SQLQueryInput(
            sql=(
                "SELECT s.name, COUNT(*) AS total_shipments "
                "FROM shipments sh JOIN suppliers s ON sh.supplier_id = s.supplier_id "
                "GROUP BY s.name ORDER BY total_shipments DESC"
            )
        ),
        engine=ro_engine,
    )
    assert sql_res.row_count == 12
    assert "LIMIT 50" in sql_res.executed_sql.upper()
    assert set(sql_res.columns) == {"name", "total_shipments"}

    # 2. search_supply_chain_docs
    doc_res = execute_doc_search(
        DocSearchInput(
            query="What is the approval threshold for expedite mode switching?",
            top_k=3,
        ),
        engine=ro_engine,
        embedder=embedder,
    )
    assert len(doc_res.hits) == 3
    assert "sop_expedite_mode_switching.md" in doc_res.citations

    # 3. predict_shipment_delay
    pred_res = execute_delay_prediction(
        ShipmentFeatures(
            weight_kg=1500.0,
            shipping_cost_usd=2100.0,
            distance_km=11000.0,
            weather_risk_index=0.80,
            port_congestion_index=0.88,
            supplier_reliability_score=0.71,
            supplier_avg_lead_time_days=15.5,
            supplier_tier="Tier-2",
            carrier_mode="Sea",
            carrier_base_cost_per_kg=0.72,
            carrier_on_time_rate=0.67,
            warehouse_capacity_utilization_pct=91.6,
            order_month=12,
        ),
        predictor=predictor,
    )
    assert pred_res.delay_probability > 0.65
    assert len(pred_res.top_shap_factors) == 5

    # 4. simulate_scenario: pick a congested Sea shipment and switch to Air
    merged = dataset.shipments.merge(dataset.carriers[["carrier_id", "mode"]], on="carrier_id")
    sea_shipments = merged[(merged["mode"] == "Sea") & (merged["port_congestion_index"] >= 0.65)]
    target_id = str(sea_shipments.iloc[0]["shipment_id"])

    sim_res = execute_scenario_simulation(
        SimulateScenarioInput(shipment_id=target_id, new_mode="Air"),
        engine=ro_engine,
        predictor=predictor,
    )
    assert sim_res.shipment_id == target_id
    assert sim_res.baseline.mode == "Sea"
    assert sim_res.alternative.mode == "Air"
    assert sim_res.cost_delta_usd > 0.0
    assert sim_res.delay_probability_delta < 0.0
    assert len(sim_res.baseline.top_shap_factors) == 5
    assert len(sim_res.alternative.top_shap_factors) == 5

    # Pydantic validation check: must specify new_carrier_id or new_mode
    with pytest.raises(ValidationError):
        SimulateScenarioInput(shipment_id=target_id)


async def test_fastmcp_server_registers_all_four_tools(seeded_env) -> None:
    server = create_mcp_server(
        readonly_engine=seeded_env["ro_engine"],
        predictor=seeded_env["predictor"],
        embedder=seeded_env["embedder"],
    )
    tools = await server.list_tools()
    tool_names = {tool.name for tool in tools}
    assert tool_names == {
        "query_supply_chain_sql",
        "search_supply_chain_docs",
        "predict_shipment_delay",
        "simulate_scenario",
        "optimize_reroute_portfolio",
        "get_live_world_signals",
    }
