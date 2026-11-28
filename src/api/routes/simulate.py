"""What-If Scenario Simulation and read-only catalog endpoints (/api/v1/simulate)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.api.routes.predict import get_delay_predictor_dep
from src.core.db import get_readonly_engine
from src.mcp_server.schemas import SimulateScenarioInput, SimulationResult
from src.mcp_server.tools import execute_scenario_simulation
from src.ml.predict import DelayPredictor

router = APIRouter(prefix="/api/v1", tags=["simulation"])


def get_readonly_engine_dep() -> Engine:
    """FastAPI dependency returning the read-only SQLAlchemy engine."""
    return get_readonly_engine()


@router.post("/simulate", response_model=SimulationResult)
def simulate_whatif(
    payload: SimulateScenarioInput,
    engine: Engine = Depends(get_readonly_engine_dep),
    predictor: DelayPredictor = Depends(get_delay_predictor_dep),
) -> SimulationResult:
    """Run deterministic cost + XGBoost/SHAP delay comparison for a carrier/mode switch."""
    try:
        return execute_scenario_simulation(payload, engine=engine, predictor=predictor)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:  # pragma: no cover - defensive runtime guard
        raise HTTPException(status_code=503, detail=f"Simulation unavailable: {exc}") from exc


@router.get("/shipments")
def list_shipments(
    limit: int = Query(default=50, ge=1, le=200),
    engine: Engine = Depends(get_readonly_engine_dep),
) -> list[dict[str, Any]]:
    """Read-only shipment summary list for UI selectors (keeps Streamlit strictly thin)."""
    sql = text(
        """
        SELECT
            sh.shipment_id,
            sh.order_date,
            sh.weight_kg,
            sh.shipping_cost_usd,
            sh.distance_km,
            sh.weather_risk_index,
            sh.port_congestion_index,
            sh.is_delayed,
            sup.name AS supplier_name,
            sup.reliability_score AS supplier_reliability_score,
            sup.avg_lead_time_days AS supplier_avg_lead_time_days,
            sup.tier AS supplier_tier,
            car.carrier_id,
            car.name AS carrier_name,
            car.mode AS carrier_mode,
            car.base_cost_per_kg AS carrier_base_cost_per_kg,
            car.on_time_rate AS carrier_on_time_rate,
            wh.name AS warehouse_name,
            wh.capacity_utilization_pct AS warehouse_capacity_utilization_pct
        FROM shipments sh
        JOIN suppliers sup ON sh.supplier_id = sup.supplier_id
        JOIN carriers car ON sh.carrier_id = car.carrier_id
        JOIN warehouses wh ON sh.warehouse_id = wh.warehouse_id
        ORDER BY sh.port_congestion_index DESC, sh.shipment_id ASC
        LIMIT :limit
        """
    )
    try:
        with engine.connect() as conn:
            rows = conn.execute(sql, {"limit": limit}).mappings().all()
        return [
            {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in dict(r).items()}
            for r in rows
        ]
    except Exception as exc:  # pragma: no cover - defensive guard
        raise HTTPException(status_code=503, detail=f"Database unavailable: {exc}") from exc


@router.get("/carriers")
def list_carriers(
    engine: Engine = Depends(get_readonly_engine_dep),
) -> list[dict[str, Any]]:
    """Read-only carrier catalog for What-If UI controls."""
    try:
        with engine.connect() as conn:
            rows = (
                conn.execute(text("SELECT * FROM carriers ORDER BY mode, on_time_rate DESC"))
                .mappings()
                .all()
            )
        return [dict(r) for r in rows]
    except Exception as exc:  # pragma: no cover - defensive guard
        raise HTTPException(status_code=503, detail=f"Database unavailable: {exc}") from exc
