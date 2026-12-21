"""Constrained multi-shipment portfolio optimization endpoint (/api/v1/optimize)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.engine import Engine

from src.api.routes.predict import get_delay_predictor_dep
from src.api.routes.simulate import get_readonly_engine_dep
from src.mcp_server.optimizer import (
    OptimizePortfolioInput,
    PortfolioOptimizationResult,
    optimize_reroute_portfolio,
)
from src.ml.predict import DelayPredictor

router = APIRouter(prefix="/api/v1", tags=["optimize"])


@router.post("/optimize", response_model=PortfolioOptimizationResult)
def optimize_portfolio(
    payload: OptimizePortfolioInput,
    ro_engine: Engine = Depends(get_readonly_engine_dep),
    predictor: DelayPredictor = Depends(get_delay_predictor_dep),
) -> PortfolioOptimizationResult:
    """Compute an optimal multi-shipment reroute plan under budget, carrier, and hub caps."""
    try:
        return optimize_reroute_portfolio(payload, engine=ro_engine, predictor=predictor)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
