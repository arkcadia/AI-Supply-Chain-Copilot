"""What-If Scenario Simulation and read-only catalog endpoints (/api/v1/simulate)."""

from __future__ import annotations

from typing import Any

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.api.disruption_state import DisruptionManager, get_disruption_manager
from src.api.routes.predict import get_delay_predictor_dep
from src.core.db import get_readonly_engine
from src.core.logging import get_logger
from src.mcp_server.schemas import SimulateScenarioInput, SimulationResult
from src.mcp_server.tools import execute_scenario_simulation
from src.ml.features import ShipmentFeatures, build_feature_dataframe
from src.ml.predict import DelayPredictor, _risk_tier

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
    predictor: DelayPredictor = Depends(get_delay_predictor_dep),
) -> list[dict[str, Any]]:
    """Read-only shipment summary list with active disruption deltas & batch ML delay risk."""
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
        ORDER BY sh.order_date DESC, sh.shipment_id DESC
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
            base_wx = float(item["weather_risk_index"])
            base_port = float(item["port_congestion_index"])
            shocked = disruptions.apply_to_shipment(item)
            shocked["baseline_weather_risk_index"] = round(base_wx, 3)
            shocked["baseline_port_congestion_index"] = round(base_port, 3)
            shocked["weather_risk_delta"] = round(
                float(shocked["weather_risk_index"]) - base_wx, 3
            )
            shocked["port_congestion_delta"] = round(
                float(shocked["port_congestion_index"]) - base_port, 3
            )
            result.append(shocked)

        # Fast vectorized batch XGBoost delay probability scoring (<5ms for 80 rows)
        if result:
            try:
                feature_rows = []
                for s in result:
                    parts = str(s["order_date"]).split("-")
                    month = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 1
                    month = month if 1 <= month <= 12 else 1
                    feature_rows.append(
                        ShipmentFeatures(
                            weight_kg=float(s["weight_kg"]),
                            shipping_cost_usd=float(s["shipping_cost_usd"]),
                            distance_km=float(s["distance_km"]),
                            weather_risk_index=float(s["weather_risk_index"]),
                            port_congestion_index=float(s["port_congestion_index"]),
                            supplier_reliability_score=float(s["supplier_reliability_score"]),
                            supplier_avg_lead_time_days=float(s["supplier_avg_lead_time_days"]),
                            supplier_tier=s["supplier_tier"],
                            carrier_mode=s["carrier_mode"],
                            carrier_base_cost_per_kg=float(s["carrier_base_cost_per_kg"]),
                            carrier_on_time_rate=float(s["carrier_on_time_rate"]),
                            warehouse_capacity_utilization_pct=float(
                                s["warehouse_capacity_utilization_pct"]
                            ),
                            order_month=month,
                        )
                    )
                frame = build_feature_dataframe(
                    pd.DataFrame([f.model_dump() for f in feature_rows])
                )[predictor.feature_columns]
                probs = predictor.model.predict_proba(frame)[:, 1]
                for s, prob in zip(result, probs, strict=True):
                    p = round(float(prob), 4)
                    s["delay_probability"] = p
                    s["risk_tier"] = _risk_tier(p)
            except Exception:
                logger.warning("Batch delay_probability enrichment skipped", exc_info=True)

        result.sort(
            key=lambda s: (
                -float(s.get("delay_probability", s["port_congestion_index"])),
                -float(s["port_congestion_index"]),
                str(s["shipment_id"]),
            )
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
        items = []
        for r in rows:
            base_util = float(r["capacity_utilization_pct"])
            total_shp = int(r["total_shipments"] or 0)
            max_slots = max(total_shp, round(total_shp / max(base_util / 100.0, 0.05)))
            items.append(
                disruptions.apply_to_warehouse(
                    {
                        "warehouse_id": str(r["warehouse_id"]),
                        "name": str(r["name"]),
                        "region": str(r["region"]),
                        "capacity_utilization_pct": base_util,
                        "baseline_capacity_utilization_pct": base_util,
                        "max_capacity_slots": max_slots,
                        "total_shipments": total_shp,
                        "delayed_shipments": int(r["delayed_shipments"] or 0),
                        "avg_port_congestion": round(float(r["avg_port_congestion"] or 0.0), 3),
                    }
                )
            )
        items.sort(key=lambda w: (-float(w["capacity_utilization_pct"]), str(w["warehouse_id"])))
        return items
    except Exception as exc:  # pragma: no cover - defensive guard
        logger.exception("Failed to list warehouses")
        raise HTTPException(status_code=503, detail="Database unavailable.") from exc
