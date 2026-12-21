"""Disruption scenario replay endpoints (/api/v1/disruptions)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from src.api.disruption_state import DisruptionManager, get_disruption_manager
from src.api.rate_limit import enforce_write_rate_limit

router = APIRouter(prefix="/api/v1/disruptions", tags=["disruptions"])


class ApplyDisruptionRequest(BaseModel):
    """Request payload to activate a supply chain disruption scenario preset."""

    preset_id: str = Field(min_length=2, max_length=64)


def get_disruption_manager_dep() -> DisruptionManager:
    """FastAPI dependency returning the active DisruptionManager."""
    return get_disruption_manager()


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
) -> dict[str, Any]:
    """Activate a non-destructive disruption scenario overlay over live telemetry."""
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
