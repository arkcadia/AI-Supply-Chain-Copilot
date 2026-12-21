"""Human-in-the-Loop proposal staging tool connecting LangGraph to reroute_proposals."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.engine import Engine

from src.core.db import get_engine, get_readonly_engine
from src.core.schema import metadata, reroute_proposals_table
from src.mcp_server.schemas import SimulateScenarioInput
from src.mcp_server.tools import execute_scenario_simulation
from src.ml.predict import DelayPredictor


class StageRerouteProposalInput(BaseModel):
    """Input schema for staging a human-in-the-loop reroute proposal from the Copilot."""

    shipment_id: str = Field(..., min_length=3, max_length=64)
    new_carrier_id: str | None = Field(default=None, max_length=64)
    new_mode: Literal["Air", "Sea", "Road", "Rail"] | None = Field(default=None)
    requested_by: str = Field(default="Supply Chain Copilot Agent", min_length=1, max_length=100)

    @model_validator(mode="after")
    def _validate_target(self) -> StageRerouteProposalInput:
        if not self.new_carrier_id and not self.new_mode:
            raise ValueError("Provide either 'new_carrier_id' or 'new_mode'.")
        return self


def stage_reroute_proposal_record(
    payload: StageRerouteProposalInput,
    *,
    rw_engine: Engine | None = None,
    ro_engine: Engine | None = None,
    predictor: DelayPredictor | None = None,
) -> dict[str, object]:
    """Deterministically simulate a reroute and persist a pending draft in reroute_proposals."""
    active_rw = rw_engine or get_engine()
    active_ro = ro_engine or get_readonly_engine()

    sim = execute_scenario_simulation(
        SimulateScenarioInput(
            shipment_id=payload.shipment_id,
            new_carrier_id=payload.new_carrier_id,
            new_mode=payload.new_mode,
        ),
        engine=active_ro,
        predictor=predictor,
    )

    now_iso = datetime.now(UTC).isoformat()
    proposal_id = f"PRP-{uuid4().hex[:8].upper()}"
    record = {
        "proposal_id": proposal_id,
        "shipment_id": sim.shipment_id,
        "supplier_name": sim.supplier_name,
        "warehouse_name": sim.warehouse_name,
        "baseline_carrier_id": sim.baseline.carrier_id,
        "baseline_carrier_name": sim.baseline.carrier_name,
        "baseline_mode": sim.baseline.mode,
        "target_carrier_id": sim.alternative.carrier_id,
        "target_carrier_name": sim.alternative.carrier_name,
        "target_mode": sim.alternative.mode,
        "baseline_delay_probability": float(sim.baseline.delay_probability),
        "projected_delay_probability": float(sim.alternative.delay_probability),
        "delay_probability_delta": float(sim.delay_probability_delta),
        "baseline_cost_usd": float(sim.baseline.shipping_cost_usd),
        "projected_cost_usd": float(sim.alternative.shipping_cost_usd),
        "cost_delta_usd": float(sim.cost_delta_usd),
        "approval_level": sim.approval_level,
        "recommendation": sim.recommendation,
        "status": "pending",
        "requested_by": payload.requested_by.strip(),
        "decided_by": None,
        "decision_note": None,
        "created_at": now_iso,
        "decided_at": None,
    }

    metadata.create_all(active_rw, tables=[reroute_proposals_table])
    with active_rw.begin() as conn:
        conn.execute(reroute_proposals_table.insert().values(**record))

    return record


def build_stage_proposal_tool(
    *,
    rw_engine: Engine | None = None,
    ro_engine: Engine | None = None,
    predictor: DelayPredictor | None = None,
) -> StructuredTool:
    """Build the HITL draft-proposal staging tool that triggers LangGraph interrupt()."""

    def _stage_proposal(
        shipment_id: str,
        new_carrier_id: str | None = None,
        new_mode: Literal["Air", "Sea", "Road", "Rail"] | None = None,
        requested_by: str = "Supply Chain Copilot Agent",
    ) -> str:
        record = stage_reroute_proposal_record(
            StageRerouteProposalInput(
                shipment_id=shipment_id,
                new_carrier_id=new_carrier_id,
                new_mode=new_mode,
                requested_by=requested_by,
            ),
            rw_engine=rw_engine,
            ro_engine=ro_engine,
            predictor=predictor,
        )
        return json.dumps(record)

    return StructuredTool.from_function(
        func=_stage_proposal,
        name="stage_reroute_proposal",
        description=(
            "Persist a pending reroute proposal in reroute_proposals and pause the workflow "
            "for human-in-the-loop operator sign-off."
        ),
        args_schema=StageRerouteProposalInput,
    )
