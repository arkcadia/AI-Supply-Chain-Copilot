"""Tests for SSE streaming endpoint POST /api/v1/chat/stream."""

from __future__ import annotations

import json
from collections.abc import Callable

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from data.generator import generate_synthetic_dataset, load_dataset_to_db, write_rag_documents
from src.agent.graph import SupplyChainCopilotAgent
from src.agent.mcp_adapter import build_local_tools
from src.api.main import create_app
from src.api.routes.chat import get_copilot_agent_dep
from src.core.db import build_engine
from src.ml.predict import DelayPredictor
from src.ml.train import train_delay_model
from src.rag.embeddings import DeterministicHashEmbedder
from src.rag.ingest import ingest_documents


class ScriptedStreamModel:
    def __init__(self, handler: Callable[[list[BaseMessage]], AIMessage]) -> None:
        self._handler = handler

    def bind_tools(self, _tools):
        return self

    async def ainvoke(self, messages: list[BaseMessage]) -> AIMessage:
        return self._handler(messages)


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in raw.strip().split("\n\n"):
        event_name = ""
        data_line = ""
        for line in block.splitlines():
            if line.startswith("event: "):
                event_name = line[len("event: ") :].strip()
            elif line.startswith("data: "):
                data_line = line[len("data: ") :].strip()
        if event_name and data_line:
            events.append((event_name, json.loads(data_line)))
    return events


def test_chat_stream_emits_tool_trace_tokens_and_done(tmp_path) -> None:
    db_url = f"sqlite:///{tmp_path / 'stream_test.db'}"
    rw_engine = build_engine(db_url, readonly=False)
    ro_engine = build_engine(db_url, readonly=True)

    dataset = generate_synthetic_dataset(seed=42, n_shipments=80)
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
        experiment_name="test-stream-ml",
    )
    predictor = DelayPredictor.from_artifact_dir(model_dir, auto_train=False)
    tools = build_local_tools(readonly_engine=ro_engine, predictor=predictor, embedder=embedder)

    def handler(messages: list[BaseMessage]) -> AIMessage:
        seen_tools = [m for m in messages if isinstance(m, ToolMessage)]
        if not seen_tools:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "call_sql_1",
                        "name": "query_supply_chain_sql",
                        "args": {
                            "sql": (
                                "SELECT shipment_id FROM shipments "
                                "WHERE is_delayed = TRUE LIMIT 3"
                            )
                        },
                    }
                ],
            )
        return AIMessage(content="Top delayed shipments retrieved from the supply chain database.")

    agent = SupplyChainCopilotAgent(llm=ScriptedStreamModel(handler), tools=tools)
    app = create_app()
    app.dependency_overrides[get_copilot_agent_dep] = lambda: agent
    client = TestClient(app)

    res = client.post("/api/v1/chat/stream", json={"message": "Show top 3 delayed shipments"})
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")

    events = _parse_sse(res.text)
    event_names = [name for name, _ in events]
    assert event_names[0] == "status"
    assert "tool_result" in event_names
    assert "token" in event_names
    assert event_names[-1] == "done"

    tool_event = next(data for name, data in events if name == "tool_result")
    assert tool_event["tool"]["tool_name"] == "query_supply_chain_sql"
    assert tool_event["tool"]["status"] == "ok"
    assert "SELECT" in (tool_event["sql_executed"] or "")

    done_event = events[-1][1]
    assert "Top delayed shipments" in done_event["answer"]
    assert done_event["tools_invoked"] == ["query_supply_chain_sql"]
