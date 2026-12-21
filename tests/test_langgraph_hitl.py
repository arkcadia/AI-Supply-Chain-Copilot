"""Milestone 6 tests: Native LangGraph HITL interrupt(), SQLAlchemy checkpointer, and SSE pause."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, BaseMessage

from data.generator import generate_synthetic_dataset, load_dataset_to_db
from src.agent.checkpointer import SQLAlchemyCheckpointSaver
from src.agent.graph import SupplyChainCopilotAgent
from src.agent.hitl import build_stage_proposal_tool
from src.agent.mcp_adapter import build_local_tools
from src.api.main import create_app
from src.api.routes.chat import get_copilot_agent_dep
from src.api.routes.predict import get_delay_predictor_dep
from src.api.routes.proposals import get_rw_engine_dep
from src.api.routes.simulate import get_readonly_engine_dep
from src.core.db import build_engine
from src.ml.predict import DelayPredictor
from src.ml.train import train_delay_model


class _StageProposalLLM:
    """Deterministic LLM that invokes stage_reroute_proposal to trigger LangGraph interrupt()."""

    def __init__(self, shipment_id: str) -> None:
        self._shipment_id = shipment_id

    def bind_tools(self, _tools):
        return self

    async def ainvoke(self, messages: list[BaseMessage]) -> AIMessage:
        del messages
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "call_stage_1",
                    "name": "stage_reroute_proposal",
                    "args": {
                        "shipment_id": self._shipment_id,
                        "new_mode": "Air",
                        "requested_by": "Copilot HITL Test",
                    },
                }
            ],
        )


@pytest.fixture(scope="module")
def hitl_env(tmp_path_factory: pytest.TempPathFactory):
    tmp_path = tmp_path_factory.mktemp("hitl_env")
    db_url = f"sqlite:///{tmp_path / 'hitl.db'}"
    rw_engine = build_engine(db_url, readonly=False)
    ro_engine = build_engine(db_url, readonly=True)

    dataset = generate_synthetic_dataset(seed=42, n_shipments=80)
    load_dataset_to_db(dataset, rw_engine)

    model_dir = tmp_path / "models"
    train_delay_model(
        dataset=dataset,
        seed=42,
        model_artifact_dir=model_dir,
        mlflow_tracking_uri=f"sqlite:///{tmp_path / 'mlflow.db'}",
        experiment_name="test-hitl",
    )
    predictor = DelayPredictor.from_artifact_dir(model_dir, auto_train=False)
    sample_shipment_id = str(dataset.shipments.iloc[0]["shipment_id"])
    return rw_engine, ro_engine, predictor, sample_shipment_id


async def test_hitl_pause_persist_approve_and_reject_resume(hitl_env) -> None:
    rw_engine, ro_engine, predictor, shipment_id = hitl_env
    tools = [
        *build_local_tools(readonly_engine=ro_engine, predictor=predictor),
        build_stage_proposal_tool(rw_engine=rw_engine, ro_engine=ro_engine, predictor=predictor),
    ]

    # 1. Stage proposal and pause on LangGraph interrupt() using persistent SQLAlchemy checkpointer
    saver_1 = SQLAlchemyCheckpointSaver(rw_engine)
    agent_1 = SupplyChainCopilotAgent(
        llm=_StageProposalLLM(shipment_id),
        tools=tools,
        checkpointer=saver_1,
    )
    paused = await agent_1.ainvoke(
        f"Stage an Air reroute for {shipment_id}",
        thread_id="hitl-approve-thread",
    )
    assert paused.status == "pending_approval"
    assert paused.thread_id == "hitl-approve-thread"
    assert len(paused.pending_proposal_ids) == 1
    assert paused.interrupt_payload is not None
    proposal_id = paused.pending_proposal_ids[0]

    # 2. Simulate process restart: create a brand-new checkpointer & agent on the same DB
    saver_2 = SQLAlchemyCheckpointSaver(rw_engine)
    agent_2 = SupplyChainCopilotAgent(
        llm=_StageProposalLLM(shipment_id),
        tools=tools,
        checkpointer=saver_2,
    )
    resumed_approved = await agent_2.aresume(
        "hitl-approve-thread",
        {
            "proposal_id": proposal_id,
            "status": "approved",
            "decided_by": "VP Operations",
            "decision_note": "Approved for Tier-1 SLA protection.",
        },
    )
    assert resumed_approved.status == "completed"
    assert proposal_id in resumed_approved.answer
    assert "approved" in resumed_approved.answer
    assert "VP Operations" in resumed_approved.answer

    # 3. Verify reject-resume flow on a second thread
    paused_reject = await agent_2.ainvoke(
        f"Stage an Air reroute for {shipment_id}",
        thread_id="hitl-reject-thread",
    )
    assert paused_reject.status == "pending_approval"
    rej_pid = paused_reject.pending_proposal_ids[0]

    resumed_rejected = await agent_2.aresume(
        "hitl-reject-thread",
        {
            "proposal_id": rej_pid,
            "status": "rejected",
            "decided_by": "Regional Ops Manager",
            "decision_note": "Cost delta exceeds Q4 budget.",
        },
    )
    assert resumed_rejected.status == "completed"
    assert "rejected" in resumed_rejected.answer
    assert "Cost delta exceeds Q4 budget" in resumed_rejected.answer


def test_sse_stream_emits_approval_required_and_proposals_conflict(hitl_env) -> None:
    rw_engine, ro_engine, predictor, shipment_id = hitl_env
    tools = [
        *build_local_tools(readonly_engine=ro_engine, predictor=predictor),
        build_stage_proposal_tool(rw_engine=rw_engine, ro_engine=ro_engine, predictor=predictor),
    ]
    agent = SupplyChainCopilotAgent(
        llm=_StageProposalLLM(shipment_id),
        tools=tools,
        checkpointer=SQLAlchemyCheckpointSaver(rw_engine),
    )

    app = create_app()
    app.dependency_overrides[get_copilot_agent_dep] = lambda: agent
    app.dependency_overrides[get_rw_engine_dep] = lambda: rw_engine
    app.dependency_overrides[get_readonly_engine_dep] = lambda: ro_engine
    app.dependency_overrides[get_delay_predictor_dep] = lambda: predictor
    client = TestClient(app)

    # Stream pauses cleanly with approval_required + done events (no hang)
    res = client.post(
        "/api/v1/chat/stream",
        json={"message": f"Reroute {shipment_id} to Air", "thread_id": "sse-hitl-thread"},
    )
    assert res.status_code == 200
    events: list[tuple[str, dict[str, Any]]] = []
    cur_evt = ""
    for line in res.text.splitlines():
        if line.startswith("event: "):
            cur_evt = line[len("event: ") :].strip()
        elif line.startswith("data: "):
            events.append((cur_evt, json.loads(line[len("data: ") :])))

    event_names = [e for e, _ in events]
    assert "approval_required" in event_names
    assert event_names[-1] == "done"

    done_payload = events[-1][1]
    assert done_payload["status"] == "pending_approval"
    proposal_id = done_payload["pending_proposal_ids"][0]

    # Operator approves via PATCH /api/v1/proposals/{id}
    patch_ok = client.patch(
        f"/api/v1/proposals/{proposal_id}",
        json={"status": "approved", "decided_by": "Ops Director"},
    )
    assert patch_ok.status_code == 200

    # Duplicate sign-off returns 409 Conflict
    patch_dup = client.patch(
        f"/api/v1/proposals/{proposal_id}",
        json={"status": "rejected", "decided_by": "Second Ops"},
    )
    assert patch_dup.status_code == 409

    # Resume paused LangGraph thread via POST /api/v1/chat/resume
    res_resume = client.post(
        "/api/v1/chat/resume",
        json={
            "thread_id": "sse-hitl-thread",
            "proposal_id": proposal_id,
            "decision": "approved",
            "decided_by": "Ops Director",
        },
    )
    assert res_resume.status_code == 200
    assert res_resume.json()["status"] == "completed"
    assert "approved" in res_resume.json()["answer"]
