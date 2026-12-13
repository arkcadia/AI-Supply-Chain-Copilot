"""ML delay prediction, model metadata, and PSI feature drift endpoints (/api/v1/predict)."""

from __future__ import annotations

from typing import Any

import numpy as np
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.api.disruption_state import DisruptionManager, get_disruption_manager
from src.core.db import get_readonly_engine
from src.ml.features import ShipmentFeatures
from src.ml.predict import DelayPrediction, DelayPredictor, get_predictor

router = APIRouter(prefix="/api/v1", tags=["ml"])

MONITORED_FEATURES: list[tuple[str, str]] = [
    ("port_congestion_index", "Port Congestion"),
    ("weather_risk_index", "Weather Risk"),
    ("warehouse_capacity_utilization_pct", "Hub Utilization"),
    ("shipping_cost_usd", "Freight Cost"),
]


def get_delay_predictor_dep() -> DelayPredictor:
    """FastAPI dependency returning the active DelayPredictor instance."""
    try:
        return get_predictor(auto_train=True)
    except Exception as exc:  # pragma: no cover - defensive runtime guard
        raise HTTPException(status_code=503, detail=f"Model unavailable: {exc}") from exc


def get_model_health_ro_engine_dep() -> Engine:
    """FastAPI dependency returning the read-only engine for drift monitoring."""
    return get_readonly_engine()


def get_model_health_disruption_dep() -> DisruptionManager:
    """FastAPI dependency returning the active DisruptionManager."""
    return get_disruption_manager()


def compute_psi(baseline: np.ndarray, current: np.ndarray, bins: int = 10) -> float:
    """Compute Population Stability Index (PSI) between baseline and current feature arrays."""
    if baseline.size == 0 or current.size == 0:
        return 0.0
    quantiles = np.linspace(0.0, 1.0, bins + 1)
    edges = np.unique(np.quantile(baseline, quantiles))
    if edges.size < 2:
        return 0.0
    edges[0] = -np.inf
    edges[-1] = np.inf

    base_counts, _ = np.histogram(baseline, bins=edges)
    curr_counts, _ = np.histogram(current, bins=edges)

    eps = 1e-4
    base_pct = np.clip(base_counts / max(baseline.size, 1), eps, 1.0)
    curr_pct = np.clip(curr_counts / max(current.size, 1), eps, 1.0)
    psi = float(np.sum((curr_pct - base_pct) * np.log(curr_pct / base_pct)))
    return round(max(0.0, psi), 4)


def _psi_status(psi: float) -> str:
    if psi >= 0.25:
        return "drift_detected"
    if psi >= 0.10:
        return "watch"
    return "nominal"


@router.post("/predict", response_model=DelayPrediction)
def predict_delay(
    features: ShipmentFeatures,
    predictor: DelayPredictor = Depends(get_delay_predictor_dep),
) -> DelayPrediction:
    """Compute shipment delay probability and top-5 SHAP explanations."""
    return predictor.predict(features)


@router.get("/model/info")
def model_info(
    predictor: DelayPredictor = Depends(get_delay_predictor_dep),
) -> dict[str, object]:
    """Return active model version, training metrics, and feature columns."""
    return {
        "model_version": predictor.model_version,
        "feature_columns": predictor.feature_columns,
        "metrics": predictor.metadata.get("metrics", {}),
        "trained_at_utc": predictor.metadata.get("trained_at_utc"),
    }


@router.get("/model/health")
def model_health(
    predictor: DelayPredictor = Depends(get_delay_predictor_dep),
    engine: Engine = Depends(get_model_health_ro_engine_dep),
    disruptions: DisruptionManager = Depends(get_model_health_disruption_dep),
) -> dict[str, Any]:
    """Compute live PSI feature drift and return model calibration/health telemetry."""
    sql = text(
        """
        SELECT
            sh.port_congestion_index,
            sh.weather_risk_index,
            sh.shipping_cost_usd,
            sup.country AS supplier_country,
            car.mode AS carrier_mode,
            wh.warehouse_id,
            wh.capacity_utilization_pct AS warehouse_capacity_utilization_pct
        FROM shipments sh
        JOIN suppliers sup ON sh.supplier_id = sup.supplier_id
        JOIN carriers car ON sh.carrier_id = car.carrier_id
        JOIN warehouses wh ON sh.warehouse_id = wh.warehouse_id
        """
    )
    try:
        with engine.connect() as conn:
            rows = [dict(r) for r in conn.execute(sql).mappings().all()]
    except Exception as exc:  # pragma: no cover - defensive DB guard
        raise HTTPException(status_code=503, detail=f"Health telemetry unavailable: {exc}") from exc

    perturbed_rows = [disruptions.apply_to_shipment(r) for r in rows]

    feature_reports: list[dict[str, Any]] = []
    max_psi = 0.0
    for key, label in MONITORED_FEATURES:
        base_vals = np.array([float(r[key]) for r in rows], dtype=float)
        live_vals = np.array([float(r[key]) for r in perturbed_rows], dtype=float)
        psi = compute_psi(base_vals, live_vals)
        max_psi = max(max_psi, psi)
        base_mean = round(float(np.mean(base_vals)) if base_vals.size else 0.0, 3)
        live_mean = round(float(np.mean(live_vals)) if live_vals.size else 0.0, 3)
        feature_reports.append(
            {
                "feature": key,
                "label": label,
                "psi": psi,
                "status": _psi_status(psi),
                "baseline_mean": base_mean,
                "live_mean": live_mean,
            }
        )

    active = disruptions.active_preset
    return {
        "model_version": predictor.model_version,
        "trained_at_utc": predictor.metadata.get("trained_at_utc"),
        "sample_size": len(rows),
        "active_disruption_id": active.preset_id if active else None,
        "overall_status": _psi_status(max_psi),
        "max_psi": round(max_psi, 4),
        "metrics": predictor.metadata.get("metrics", {}),
        "features": feature_reports,
    }
