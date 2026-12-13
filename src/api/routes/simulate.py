"""What-If Scenario Simulation and read-only catalog endpoints (/api/v1/simulate)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.api.disruption_state import DisruptionManager, get_disruption_manager
from src.api.routes.predict import get_delay_predictor_dep
from src.core.db import get_readonly_engine
from src.core.logging import get_logger
from src.mcp_server.schemas import SimulateScenarioInput, SimulationResult
from src.mcp_server.tools import execute_scenario_simulation
from src.ml.predict import DelayPredictor

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1", tags=["simulation"])


def get_readonly_engine_dep() -> Engine:
    """FastAPI dependency returning the read-only SQLAlchemy engine."""
    return get_readonly_engine()


def get_simulate_disruption_dep() -> DisruptionManager:
    """FastAPI dependency returning the active DisruptionManager."""
    return get_disruption_manager()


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
    disruptions: DisruptionManager = Depends(get_simulate_disruption_dep),
) -> list[dict[str, Any]]:
    """Read-only shipment summary list for UI selectors (with active disruption overlay)."""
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
            sup.supplier_id,
            sup.name AS supplier_name,
            sup.country AS supplier_country,
            sup.reliability_score AS supplier_reliability_score,
            sup.avg_lead_time_days AS supplier_avg_lead_time_days,
            sup.tier AS supplier_tier,
            car.carrier_id,
            car.name AS carrier_name,
            car.mode AS carrier_mode,
            car.base_cost_per_kg AS carrier_base_cost_per_kg,
            car.on_time_rate AS carrier_on_time_rate,
            wh.warehouse_id,
            wh.name AS warehouse_name,
            wh.region AS warehouse_region,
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
        result: list[dict[str, Any]] = []
        for r in rows:
            item = {
                k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in dict(r).items()
            }
            if "is_delayed" in item:
                item["is_delayed"] = bool(item["is_delayed"])
            result.append(disruptions.apply_to_shipment(item))
        if disruptions.active_preset is not None:
            result.sort(
                key=lambda s: (-float(s["port_congestion_index"]), str(s["shipment_id"]))
            )
        return result
    except Exception as exc:  # pragma: no cover - defensive guard
        logger.exception("Failed to list shipments")
        raise HTTPException(status_code=503, detail="Database unavailable.") from exc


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
        logger.exception("Failed to list warehouses")
        raise HTTPException(status_code=503, detail="Database unavailable.") from exc


@router.get("/warehouses")
def list_warehouses(
    engine: Engine = Depends(get_readonly_engine_dep),
    disruptions: DisruptionManager = Depends(get_simulate_disruption_dep),
) -> list[dict[str, Any]]:
    """Read-only warehouse catalog with live shipment volume and congestion aggregates."""
    sql = text(
        """
        SELECT
            wh.warehouse_id,
            wh.name,
            wh.region,
            wh.capacity_utilization_pct,
            COUNT(sh.shipment_id) AS total_shipments,
            SUM(CASE WHEN sh.is_delayed THEN 1 ELSE 0 END) AS delayed_shipments,
            COALESCE(AVG(sh.port_congestion_index), 0.0) AS avg_port_congestion
        FROM warehouses wh
        LEFT JOIN shipments sh ON sh.warehouse_id = wh.warehouse_id
        GROUP BY wh.warehouse_id, wh.name, wh.region, wh.capacity_utilization_pct
        ORDER BY wh.capacity_utilization_pct DESC, wh.warehouse_id ASC
        """
    )
    try:
        with engine.connect() as conn:
            rows = conn.execute(sql).mappings().all()
        items = [
            disruptions.apply_to_warehouse(
                {
                    "warehouse_id": str(r["warehouse_id"]),
                    "name": str(r["name"]),
                    "region": str(r["region"]),
                    "capacity_utilization_pct": float(r["capacity_utilization_pct"]),
                    "total_shipments": int(r["total_shipments"] or 0),
                    "delayed_shipments": int(r["delayed_shipments"] or 0),
                    "avg_port_congestion": round(float(r["avg_port_congestion"] or 0.0), 3),
                }
            )
            for r in rows
        ]
        items.sort(
            key=lambda w: (-float(w["capacity_utilization_pct"]), str(w["warehouse_id"]))
        )
        return items
    except Exception as exc:  # pragma: no cover - defensive guard
        logger.exception("Failed to list warehouses")
        raise HTTPException(status_code=503, detail="Database unavailable.") from exc
