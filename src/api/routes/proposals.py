"""Persistent Reroute Action Proposals & Human-in-the-Loop Approval Ledger (/api/v1/proposals)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import desc, select
from sqlalchemy.engine import Engine

from src.api.rate_limit import enforce_write_rate_limit
from src.api.routes.predict import get_delay_predictor_dep
from src.api.routes.simulate import get_readonly_engine_dep
from src.core.db import get_engine
from src.core.logging import get_logger
from src.core.schema import metadata, reroute_proposals_table
from src.mcp_server.schemas import SimulateScenarioInput
from src.mcp_server.tools import execute_scenario_simulation
from src.ml.predict import DelayPredictor

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1/proposals", tags=["proposals"])

ProposalStatus = Literal["pending", "approved", "rejected"]
TransportMode = Literal["Air", "Sea", "Road", "Rail"]


class CreateProposalRequest(BaseModel):
    """Payload to stage a persistent reroute proposal backed by live simulation."""

    shipment_id: str = Field(min_length=3, max_length=64)
    new_carrier_id: str | None = Field(default=None, max_length=64)
    new_mode: TransportMode | None = Field(default=None)
    requested_by: str = Field(default="Control Tower Operator", min_length=1, max_length=100)

    @model_validator(mode="after")
    def _validate_target(self) -> CreateProposalRequest:
        if not self.new_carrier_id and not self.new_mode:
            raise ValueError("Provide either 'new_carrier_id' or 'new_mode'.")
        return self


class DecideProposalRequest(BaseModel):
    """Payload to approve or reject a pending reroute proposal."""

    status: Literal["approved", "rejected"]
    decided_by: str = Field(default="Operations Approver", min_length=1, max_length=100)
    decision_note: str | None = Field(default=None, max_length=500)


class ProposalRecord(BaseModel):
    """Persisted reroute action proposal with deterministic simulation & audit fields."""

    proposal_id: str
    shipment_id: str
    supplier_name: str
    warehouse_name: str
    baseline_carrier_id: str
    baseline_carrier_name: str
    baseline_mode: str
    target_carrier_id: str
    target_carrier_name: str
    target_mode: str
    baseline_delay_probability: float
    projected_delay_probability: float
    delay_probability_delta: float
    baseline_cost_usd: float
    projected_cost_usd: float
    cost_delta_usd: float
    approval_level: str
    recommendation: str
    status: ProposalStatus
    requested_by: str
    decided_by: str | None = None
    decision_note: str | None = None
    created_at: str
    decided_at: str | None = None


def get_rw_engine_dep() -> Engine:
    """FastAPI dependency returning the read-write SQLAlchemy engine for action writeback."""
    return get_engine()


def _ensure_proposals_table(engine: Engine) -> None:
    """Ensure reroute_proposals exists on local SQLite or upgraded Postgres databases."""
    metadata.create_all(engine, tables=[reroute_proposals_table])


def _row_to_record(row: dict) -> ProposalRecord:
    return ProposalRecord(
        proposal_id=str(row["proposal_id"]),
        shipment_id=str(row["shipment_id"]),
        supplier_name=str(row["supplier_name"]),
        warehouse_name=str(row["warehouse_name"]),
        baseline_carrier_id=str(row["baseline_carrier_id"]),
        baseline_carrier_name=str(row["baseline_carrier_name"]),
        baseline_mode=str(row["baseline_mode"]),
        target_carrier_id=str(row["target_carrier_id"]),
        target_carrier_name=str(row["target_carrier_name"]),
        target_mode=str(row["target_mode"]),
        baseline_delay_probability=float(row["baseline_delay_probability"]),
        projected_delay_probability=float(row["projected_delay_probability"]),
        delay_probability_delta=float(row["delay_probability_delta"]),
        baseline_cost_usd=float(row["baseline_cost_usd"]),
        projected_cost_usd=float(row["projected_cost_usd"]),
        cost_delta_usd=float(row["cost_delta_usd"]),
        approval_level=str(row["approval_level"]),
        recommendation=str(row["recommendation"]),
        status=row["status"],
        requested_by=str(row["requested_by"]),
        decided_by=str(row["decided_by"]) if row["decided_by"] is not None else None,
        decision_note=str(row["decision_note"]) if row["decision_note"] is not None else None,
        created_at=str(row["created_at"]),
        decided_at=str(row["decided_at"]) if row["decided_at"] is not None else None,
    )


@router.post(
    "",
    response_model=ProposalRecord,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_write_rate_limit)],
)
def create_proposal(
    payload: CreateProposalRequest,
    rw_engine: Engine = Depends(get_rw_engine_dep),
    ro_engine: Engine = Depends(get_readonly_engine_dep),
    predictor: DelayPredictor = Depends(get_delay_predictor_dep),
) -> ProposalRecord:
    """Deterministically simulate a reroute and persist it as an auditable pending proposal."""
    sim_input = SimulateScenarioInput(
        shipment_id=payload.shipment_id,
        new_carrier_id=payload.new_carrier_id,
        new_mode=payload.new_mode,
    )
    try:
        sim = execute_scenario_simulation(sim_input, engine=ro_engine, predictor=predictor)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:  # pragma: no cover - defensive runtime guard
        logger.exception("Simulation failed during proposal creation")
        raise HTTPException(status_code=503, detail=f"Simulation unavailable: {exc}") from exc

    now_iso = datetime.now(UTC).isoformat()
    proposal_id = f"PRP-{uuid4().hex[:8].upper()}"

    record_values = {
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

    try:
        _ensure_proposals_table(rw_engine)
        with rw_engine.begin() as conn:
            conn.execute(reroute_proposals_table.insert().values(**record_values))
    except Exception as exc:  # pragma: no cover - defensive DB guard
        logger.exception("Failed to persist reroute proposal")
        raise HTTPException(status_code=503, detail="Database write unavailable.") from exc

    return _row_to_record(record_values)


@router.get("", response_model=list[ProposalRecord])
def list_proposals(
    proposal_status: ProposalStatus | None = Query(default=None, alias="status"),
    shipment_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    rw_engine: Engine = Depends(get_rw_engine_dep),
) -> list[ProposalRecord]:
    """List persisted reroute proposals ordered newest-first for the Approval Ledger."""
    try:
        _ensure_proposals_table(rw_engine)
        stmt = select(reroute_proposals_table).order_by(
            desc(reroute_proposals_table.c.created_at),
            desc(reroute_proposals_table.c.proposal_id),
        )
        if proposal_status is not None:
            stmt = stmt.where(reroute_proposals_table.c.status == proposal_status)
        if shipment_id is not None:
            stmt = stmt.where(reroute_proposals_table.c.shipment_id == shipment_id)
        stmt = stmt.limit(limit)

        with rw_engine.connect() as conn:
            rows = conn.execute(stmt).mappings().all()
        return [_row_to_record(dict(r)) for r in rows]
    except Exception as exc:  # pragma: no cover - defensive DB guard
        logger.exception("Failed to list reroute proposals")
        raise HTTPException(status_code=503, detail="Database unavailable.") from exc


@router.patch(
    "/{proposal_id}",
    response_model=ProposalRecord,
    dependencies=[Depends(enforce_write_rate_limit)],
)
def decide_proposal(
    proposal_id: str,
    payload: DecideProposalRequest,
    rw_engine: Engine = Depends(get_rw_engine_dep),
) -> ProposalRecord:
    """Approve or reject a pending reroute proposal with atomic optimistic concurrency."""
    _ensure_proposals_table(rw_engine)
    now_iso = datetime.now(UTC).isoformat()
    note = payload.decision_note.strip() if payload.decision_note else None

    with rw_engine.begin() as conn:
        existing = (
            conn.execute(
                select(reroute_proposals_table).where(
                    reroute_proposals_table.c.proposal_id == proposal_id
                )
            )
            .mappings()
            .first()
        )
        if existing is None:
            raise HTTPException(status_code=404, detail=f"Proposal '{proposal_id}' not found.")

        if existing["status"] != "pending":
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Proposal '{proposal_id}' was already {existing['status']} "
                    f"by {existing['decided_by'] or 'an operator'}."
                ),
            )

        update_result = conn.execute(
            reroute_proposals_table.update()
            .where(
                reroute_proposals_table.c.proposal_id == proposal_id,
                reroute_proposals_table.c.status == "pending",
            )
            .values(
                status=payload.status,
                decided_by=payload.decided_by.strip(),
                decision_note=note,
                decided_at=now_iso,
            )
        )
        if update_result.rowcount == 0:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Proposal '{proposal_id}' was modified concurrently; "
                    "refresh the ledger and retry."
                ),
            )
        updated = (
            conn.execute(
                select(reroute_proposals_table).where(
                    reroute_proposals_table.c.proposal_id == proposal_id
                )
            )
            .mappings()
            .first()
        )

    assert updated is not None
    return _row_to_record(dict(updated))
