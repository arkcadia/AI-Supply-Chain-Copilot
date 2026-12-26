"""Disruption scenario replay endpoints (/api/v1/disruptions)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.engine import Engine

from src.api.disruption_state import (
    LIVE_WORLD_PRESET_ID,
    DisruptionManager,
    get_disruption_manager,
)
from src.api.rate_limit import enforce_write_rate_limit
from src.core.db import get_readonly_engine
from src.signals.repository import get_live_signals_snapshot

router = APIRouter(prefix="/api/v1/disruptions", tags=["disruptions"])


class ApplyDisruptionRequest(BaseModel):
    """Request payload to activate a supply chain disruption preset or Live World Mode."""

    preset_id: str = Field(min_length=2, max_length=64)


def get_disruption_manager_dep() -> DisruptionManager:
    """FastAPI dependency returning the active DisruptionManager."""
    return get_disruption_manager()


def get_disruptions_ro_engine_dep() -> Engine:
    """FastAPI dependency returning the read-only engine for Live World signal reads."""
    return get_readonly_engine()


@router.get("")
def get_disruption_state(
    manager: DisruptionManager = Depends(get_disruption_manager_dep),
) -> dict[str, Any]:
    """Return available disruption presets and the active shock scenario (if any)."""
    return manager.snapshot()


@router.post("/apply", dependencies=[Depends(enforce_write_rate_limit)])
def apply_disruption(
    payload: ApplyDisruptionRequest,
    manager: DisruptionManager = Depends(get_disruption_manager_dep),
    engine: Engine = Depends(get_disruptions_ro_engine_dep),
) -> dict[str, Any]:
    """Activate a static disruption preset or Live World Mode over live telemetry."""
    if payload.preset_id == LIVE_WORLD_PRESET_ID:
        snapshot = get_live_signals_snapshot(engine)
        return manager.apply_live_world(
            snapshot.signals,
            freshness=snapshot.overall_freshness,
        )
    try:
        return manager.apply_preset(payload.preset_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/reset", dependencies=[Depends(enforce_write_rate_limit)])
def reset_disruption(
    manager: DisruptionManager = Depends(get_disruption_manager_dep),
) -> dict[str, Any]:
    """Clear the active disruption scenario and restore baseline database telemetry."""
    return manager.reset()
