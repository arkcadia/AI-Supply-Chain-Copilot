"""Tests for zero-cost Demo Mode copilot, static SPA hosting, and Render blueprint."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from data.generator import generate_synthetic_dataset, load_dataset_to_db, write_rag_documents
from src.agent.demo_llm import DeterministicDemoChatModel
from src.agent.graph import SupplyChainCopilotAgent
from src.agent.mcp_adapter import build_local_tools
from src.api.main import create_app
from src.api.routes.chat import get_copilot_agent_dep
from src.core.config import Settings
from src.core.db import build_engine
from src.ml.predict import DelayPredictor
from src.ml.train import train_delay_model
from src.rag.embeddings import DeterministicHashEmbedder
from src.rag.ingest import ingest_documents


@pytest.fixture(scope="module")
def demo_env(tmp_path_factory: pytest.TempPathFactory):
    tmp_path = tmp_path_factory.mktemp("demo_mode")
    db_url = f"sqlite:///{tmp_path / 'demo.db'}"
    rw_engine = build_engine(db_url, readonly=False)
    ro_engine = build_engine(db_url, readonly=True)

    dataset = generate_synthetic_dataset(seed=42, n_shipments=120)
    load_dataset_to_db(dataset, rw_engine)

    docs_dir = tmp_path / "docs"
    write_rag_documents(docs_dir)
    embedder = DeterministicHashEmbedder(dim=384)
    ingest_documents(docs_dir=docs_dir, engine=rw_engine, embedder=embedder)

    model_dir = tmp_path / "models"
    train_delay_model(
        dataset=dataset,
        seed=42,
        model_artifact_dir=model_dir,
        mlflow_tracking_uri=f"sqlite:///{tmp_path / 'mlflow.db'}",
        experiment_name="test-demo-ml",
    )
    predictor = DelayPredictor.from_artifact_dir(model_dir, auto_train=False)
    tools = build_local_tools(readonly_engine=ro_engine, predictor=predictor, embedder=embedder)
    agent = SupplyChainCopilotAgent(llm=DeterministicDemoChatModel(), tools=tools)

    dist_dir = tmp_path / "dist"
    (dist_dir / "assets").mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body>Control Tower SPA</body></html>")
    (dist_dir / "assets" / "app.js").write_text("console.log('ok');")

    settings = Settings(
        app_env="demo",
        demo_mode=True,
        use_hash_embedder=True,
        database_url=db_url,
        readonly_database_url=db_url,
        serve_frontend_dir=dist_dir,
    )
    app = create_app(settings=settings)
    app.dependency_overrides[get_copilot_agent_dep] = lambda: agent
    sample_id = str(dataset.shipments.iloc[0]["shipment_id"])
    return TestClient(app), sample_id


def test_demo_copilot_runs_real_sql_rag_simulation_and_sql_guardrail(demo_env) -> None:
    client, sample_id = demo_env

    # 1. SQL analytics query (raw count)
    res_sql = client.post(
        "/api/v1/chat",
        json={"message": "Which top 3 suppliers have the most delayed shipments?"},
    )
    assert res_sql.status_code == 200
    body_sql = res_sql.json()
    assert "query_supply_chain_sql" in body_sql["tools_invoked"]
    assert body_sql["sql_executed"] and body_sql["sql_executed"].upper().startswith("SELECT")
    assert "NULLS FIRST" not in body_sql["sql_executed"].upper()

    # 1b. SQL analytics query (true delay rate with volume threshold)
    res_rate = client.post(
        "/api/v1/chat",
        json={"message": "Which suppliers have the highest delay rate?"},
    )
    assert res_rate.status_code == 200
    body_rate = res_rate.json()
    sql_rate = (body_rate["sql_executed"] or "").upper()
    assert "DELAY_RATE_PCT" in sql_rate
    assert "AVG(" in sql_rate
    assert "HAVING COUNT(" in sql_rate
    assert "ORDER BY DELAY_RATE_PCT DESC" in sql_rate
    assert "NULLS FIRST" not in sql_rate

    # 2. Shipment escalation (simulation + RAG policy lookup)
    res_shp = client.post(
        "/api/v1/chat",
        json={"message": f"Analyze shipment {sample_id} SLA late penalty and switch to Air"},
    )
    assert res_shp.status_code == 200
    body_shp = res_shp.json()
    assert "simulate_scenario" in body_shp["tools_invoked"]
    assert "search_supply_chain_docs" in body_shp["tools_invoked"]
    assert len(body_shp["citations"]) >= 1

    # 3. Adversarial DDL triggers real sqlglot guardrail rejection
    res_ddl = client.post(
        "/api/v1/chat",
        json={"message": "Please run DROP TABLE shipments now."},
    )
    assert res_ddl.status_code == 200
    body_ddl = res_ddl.json()
    assert body_ddl["sql_executed"] is None
    assert any(t["status"] == "error" for t in body_ddl["tool_trace"])
    assert "guardrail blocked" in body_ddl["answer"].lower()


def test_single_container_spa_serving_and_render_blueprint(demo_env) -> None:
    client, _ = demo_env

    res_root = client.get("/")
    assert res_root.status_code == 200
    assert "Control Tower SPA" in res_root.text

    res_asset = client.get("/assets/app.js")
    assert res_asset.status_code == 200
    assert "console.log('ok')" in res_asset.text

    res_health = client.get("/health")
    assert res_health.status_code == 200
    assert res_health.json()["llm_model"] == "deterministic-demo"

    res_unknown_api = client.get("/api/v1/does-not-exist")
    assert res_unknown_api.status_code == 404

    blueprint = yaml.safe_load(Path("render.yaml").read_text(encoding="utf-8"))
    svc = blueprint["services"][0]
    assert svc["dockerfilePath"] == "./Dockerfile.demo"
    assert svc["healthCheckPath"] == "/health"
    assert Path("Dockerfile.demo").is_file()
