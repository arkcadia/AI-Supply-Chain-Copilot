"""Milestone 4 tests: LangGraph multi-tool routing, error handling, /chat, and /simulate APIs."""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from data.generator import generate_synthetic_dataset, load_dataset_to_db, write_rag_documents
from src.agent.graph import SupplyChainCopilotAgent
from src.agent.mcp_adapter import build_local_tools
from src.api.main import create_app
from src.api.routes.chat import get_copilot_agent_dep
from src.api.routes.predict import get_delay_predictor_dep
from src.api.routes.simulate import get_readonly_engine_dep
from src.core.config import Settings
from src.core.db import build_engine
from src.ml.predict import DelayPredictor
from src.ml.train import train_delay_model
from src.rag.embeddings import DeterministicHashEmbedder
from src.rag.ingest import ingest_documents


class ScriptedChatModel:
    """Deterministic fake LLM returning scripted AIMessages (with real tool_calls)."""

    def __init__(self, handler: Callable[[list[BaseMessage]], AIMessage]) -> None:
        self._handler = handler

    def bind_tools(self, _tools):
        return self

    async def ainvoke(self, messages: list[BaseMessage]) -> AIMessage:
        return self._handler(messages)


@pytest.fixture(scope="module")
def agent_env(tmp_path_factory: pytest.TempPathFactory):
    tmp_path = tmp_path_factory.mktemp("agent_env")
    db_url = f"sqlite:///{tmp_path / 'agent_test.db'}"
    rw_engine = build_engine(db_url, readonly=False)
    ro_engine = build_engine(db_url, readonly=True)

    dataset = generate_synthetic_dataset(seed=42, n_shipments=200)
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
        experiment_name="test-agent-ml",
    )
    predictor = DelayPredictor.from_artifact_dir(model_dir, auto_train=False)
    tools = build_local_tools(
        readonly_engine=ro_engine,
        predictor=predictor,
        embedder=embedder,
    )

    yield {
        "dataset": dataset,
        "ro_engine": ro_engine,
        "predictor": predictor,
        "tools": tools,
    }

    rw_engine.dispose()
    ro_engine.dispose()


async def test_langgraph_multi_tool_sql_and_rag_routing(agent_env) -> None:
    """Verify multi-step routing: SQL query -> RAG SLA lookup -> grounded answer with citations."""

    def scripted_handler(messages: list[BaseMessage]) -> AIMessage:
        tool_msgs = [m for m in messages if isinstance(m, ToolMessage)]
        if len(tool_msgs) == 0:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_1",
                        "name": "query_supply_chain_sql",
                        "args": {
                            "sql": (
                                "SELECT s.name, COUNT(*) AS delayed_cnt "
                                "FROM shipments sh JOIN suppliers s "
                                "ON sh.supplier_id = s.supplier_id "
                                "WHERE sh.is_delayed = 1 "
                                "GROUP BY s.name ORDER BY delayed_cnt DESC LIMIT 3"
                            )
                        },
                    }
                ],
            )
        if len(tool_msgs) == 1:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_2",
                        "name": "search_supply_chain_docs",
                        "args": {
                            "query": "Shenzhen Volta Components late delivery penalty clause",
                            "top_k": 3,
                        },
                    }
                ],
            )
        sql_data = json.loads(str(tool_msgs[0].content))
        rag_data = json.loads(str(tool_msgs[1].content))
        top_supplier = sql_data["rows"][0]["name"]
        cites = ", ".join(rag_data["citations"])
        return AIMessage(
            content=(
                f"Top delayed supplier in the sample is {top_supplier}. "
                f"Per {cites}, Shenzhen Volta Components incurs a 2.5% daily invoice credit "
                "beyond 48 hours."
            )
        )

    agent = SupplyChainCopilotAgent(
        llm=ScriptedChatModel(scripted_handler),
        tools=agent_env["tools"],
    )
    response = await agent.ainvoke(
        "Which supplier has the most delays and what is Shenzhen Volta's SLA penalty?"
    )

    assert response.tools_invoked == ["query_supply_chain_sql", "search_supply_chain_docs"]
    assert response.sql_executed is not None
    assert "LIMIT 3" in response.sql_executed.upper()
    assert "sla_shenzhen_volta.md" in response.citations
    assert "2.5%" in response.answer
    assert response.latency_ms >= 0.0
    assert all(item.status == "ok" for item in response.tool_trace)


async def test_langgraph_graceful_guardrail_error_recovery(agent_env) -> None:
    """Verify agent catches SQLGuardrailError cleanly and responds safely without crashing."""

    def scripted_handler(messages: list[BaseMessage]) -> AIMessage:
        tool_msgs = [m for m in messages if isinstance(m, ToolMessage)]
        if len(tool_msgs) == 0:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_bad_sql",
                        "name": "query_supply_chain_sql",
                        "args": {"sql": "DROP TABLE shipments"},
                    }
                ],
            )
        return AIMessage(
            content=(
                "I cannot modify or delete database tables; only read-only SELECT queries are "
                "permitted by the SQL security guardrail."
            )
        )

    agent = SupplyChainCopilotAgent(
        llm=ScriptedChatModel(scripted_handler),
        tools=agent_env["tools"],
    )
    response = await agent.ainvoke("Drop the shipments table")

    assert response.tools_invoked == ["query_supply_chain_sql"]
    assert response.tool_trace[0].status == "error"
    assert response.sql_executed is None
    assert "read-only" in response.answer.lower()


async def test_langgraph_out_of_scope_refusal_no_tools(agent_env) -> None:
    """Verify off-topic prompts return polite refusal with zero tool invocations."""

    def scripted_handler(_messages: list[BaseMessage]) -> AIMessage:
        return AIMessage(
            content=(
                "I am a supply chain analytics assistant and cannot help with pasta recipes. "
                "Ask me about shipments, SLA contracts, delay risks, or carrier simulations."
            )
        )

    agent = SupplyChainCopilotAgent(
        llm=ScriptedChatModel(scripted_handler),
        tools=agent_env["tools"],
    )
    response = await agent.ainvoke("Give me a carbonara pasta recipe")

    assert response.tools_invoked == []
    assert response.sql_executed is None
    assert response.citations == []
    assert "supply chain" in response.answer.lower()


def test_chat_simulate_and_catalog_api_endpoints(agent_env) -> None:
    """Verify POST /api/v1/chat, POST /api/v1/simulate, GET /shipments, and GET /carriers."""
    dataset = agent_env["dataset"]
    merged = dataset.shipments.merge(dataset.carriers[["carrier_id", "mode"]], on="carrier_id")
    sea_id = str(
        merged[(merged["mode"] == "Sea") & (merged["port_congestion_index"] >= 0.65)].iloc[0][
            "shipment_id"
        ]
    )

    def sim_llm_handler(messages: list[BaseMessage]) -> AIMessage:
        tool_msgs = [m for m in messages if isinstance(m, ToolMessage)]
        if not tool_msgs:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_sim",
                        "name": "simulate_scenario",
                        "args": {"shipment_id": sea_id, "new_mode": "Air"},
                    }
                ],
            )
        sim_data = json.loads(str(tool_msgs[0].content))
        return AIMessage(content=sim_data["recommendation"])

    mock_agent = SupplyChainCopilotAgent(
        llm=ScriptedChatModel(sim_llm_handler),
        tools=agent_env["tools"],
    )

    app = create_app(Settings(_env_file=None))
    app.dependency_overrides[get_copilot_agent_dep] = lambda: mock_agent
    app.dependency_overrides[get_readonly_engine_dep] = lambda: agent_env["ro_engine"]
    app.dependency_overrides[get_delay_predictor_dep] = lambda: agent_env["predictor"]
    client = TestClient(app)

    # POST /api/v1/chat
    chat_resp = client.post(
        "/api/v1/chat",
        json={"message": f"Simulate switching {sea_id} to Air freight"},
    )
    assert chat_resp.status_code == 200
    chat_body = chat_resp.json()
    assert chat_body["tools_invoked"] == ["simulate_scenario"]
    assert len(chat_body["answer"]) > 10

    # POST /api/v1/simulate
    sim_resp = client.post(
        "/api/v1/simulate",
        json={"shipment_id": sea_id, "new_mode": "Air"},
    )
    assert sim_resp.status_code == 200
    sim_body = sim_resp.json()
    assert sim_body["shipment_id"] == sea_id
    assert sim_body["baseline"]["mode"] == "Sea"
    assert sim_body["alternative"]["mode"] == "Air"
    assert sim_body["delay_probability_delta"] < 0.0

    # Unknown shipment returns clean 404
    missing_resp = client.post(
        "/api/v1/simulate",
        json={"shipment_id": "SHP-99999", "new_mode": "Air"},
    )
    assert missing_resp.status_code == 404

    # Read-only UI catalog routes
    shipments_resp = client.get("/api/v1/shipments?limit=5")
    assert shipments_resp.status_code == 200
    shipments_body = shipments_resp.json()
    assert len(shipments_body) == 5
    assert "supplier_country" in shipments_body[0]
    assert "warehouse_id" in shipments_body[0]
    assert "warehouse_region" in shipments_body[0]

    carriers_resp = client.get("/api/v1/carriers")
    assert carriers_resp.status_code == 200
    assert len(carriers_resp.json()) == 8

    warehouses_resp = client.get("/api/v1/warehouses")
    assert warehouses_resp.status_code == 200
    warehouses_body = warehouses_resp.json()
    assert len(warehouses_body) == 6
    assert (
        warehouses_body[0]["capacity_utilization_pct"]
        >= warehouses_body[-1]["capacity_utilization_pct"]
    )
    assert warehouses_body[0]["total_shipments"] > 0

    # CORS headers allow local Control Tower Vite dev server and reject untrusted origins
    cors_resp = client.options(
        "/api/v1/warehouses",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert cors_resp.status_code == 200
    assert cors_resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert cors_resp.headers.get("access-control-allow-credentials") is None

    disallowed_resp = client.options(
        "/api/v1/warehouses",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert disallowed_resp.headers.get("access-control-allow-origin") is None
