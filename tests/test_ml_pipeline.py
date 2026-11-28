"""Milestone 2 tests: XGBoost training, MLflow tracking, SHAP inference, and /api/v1/predict."""

import math
from pathlib import Path

from fastapi.testclient import TestClient

from src.api.main import create_app
from src.api.routes.predict import get_delay_predictor_dep
from src.core.config import Settings
from src.ml.features import ShipmentFeatures
from src.ml.predict import DelayPredictor
from src.ml.train import train_delay_model


def test_training_pipeline_metrics_and_mlflow_tracking(tmp_path: Path) -> None:
    model_dir = tmp_path / "models"
    tracking_uri = f"sqlite:///{tmp_path / 'mlflow.db'}"

    result = train_delay_model(
        seed=42,
        model_artifact_dir=model_dir,
        mlflow_tracking_uri=tracking_uri,
        experiment_name="test-supply-chain-delay",
    )

    assert result.model_path.exists()
    assert result.metadata_path.exists()
    assert result.mlflow_run_id is not None
    assert result.train_rows == 2000
    assert result.test_rows == 500

    # Strong realistic signal (> 0.78 ROC-AUC) without trivial target leakage
    assert 0.78 < result.metrics["roc_auc"] < 0.96
    assert 0.50 < result.metrics["f1"] < 0.96
    assert 0.50 < result.metrics["precision"] <= 1.0
    assert 0.50 < result.metrics["recall"] <= 1.0


def test_predictor_shap_explanations_and_risk_separation(tmp_path: Path) -> None:
    model_dir = tmp_path / "models"
    tracking_uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    train_delay_model(
        seed=42,
        model_artifact_dir=model_dir,
        mlflow_tracking_uri=tracking_uri,
        experiment_name="test-shap-eval",
    )

    predictor = DelayPredictor.from_artifact_dir(model_dir, auto_train=False)

    high_risk = ShipmentFeatures(
        weight_kg=3200.0,
        shipping_cost_usd=4800.0,
        distance_km=12500.0,
        weather_risk_index=0.88,
        port_congestion_index=0.92,
        supplier_reliability_score=0.63,
        supplier_avg_lead_time_days=19.5,
        supplier_tier="Tier-3",
        carrier_mode="Sea",
        carrier_base_cost_per_kg=0.72,
        carrier_on_time_rate=0.67,
        warehouse_capacity_utilization_pct=91.6,
        order_month=12,
    )
    low_risk = ShipmentFeatures(
        weight_kg=120.0,
        shipping_cost_usd=1100.0,
        distance_km=900.0,
        weather_risk_index=0.08,
        port_congestion_index=0.10,
        supplier_reliability_score=0.96,
        supplier_avg_lead_time_days=5.5,
        supplier_tier="Tier-1",
        carrier_mode="Air",
        carrier_base_cost_per_kg=7.20,
        carrier_on_time_rate=0.96,
        warehouse_capacity_utilization_pct=66.4,
        order_month=5,
    )

    high_pred = predictor.predict(high_risk)
    low_pred = predictor.predict(low_risk)

    assert high_pred.delay_probability > 0.70
    assert high_pred.risk_tier == "high"
    assert low_pred.delay_probability < 0.25
    assert low_pred.risk_tier == "low"

    assert len(high_pred.top_shap_factors) == 5
    abs_shaps = [abs(f.shap_value) for f in high_pred.top_shap_factors]
    assert abs_shaps == sorted(abs_shaps, reverse=True)
    assert all(math.isfinite(f.shap_value) for f in high_pred.top_shap_factors)


def test_predict_api_endpoint_and_validation(tmp_path: Path) -> None:
    model_dir = tmp_path / "models"
    tracking_uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    train_delay_model(
        seed=42,
        model_artifact_dir=model_dir,
        mlflow_tracking_uri=tracking_uri,
        experiment_name="test-api-predict",
    )
    predictor = DelayPredictor.from_artifact_dir(model_dir, auto_train=False)

    app = create_app(Settings(_env_file=None))
    app.dependency_overrides[get_delay_predictor_dep] = lambda: predictor
    client = TestClient(app)

    payload = {
        "weight_kg": 1800.0,
        "shipping_cost_usd": 2950.0,
        "distance_km": 11200.0,
        "weather_risk_index": 0.72,
        "port_congestion_index": 0.85,
        "supplier_reliability_score": 0.74,
        "supplier_avg_lead_time_days": 14.0,
        "supplier_tier": "Tier-1",
        "carrier_mode": "Sea",
        "carrier_base_cost_per_kg": 0.85,
        "carrier_on_time_rate": 0.74,
        "warehouse_capacity_utilization_pct": 91.6,
        "order_month": 11,
    }
    response = client.post("/api/v1/predict", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert 0.0 <= data["delay_probability"] <= 1.0
    assert len(data["top_shap_factors"]) == 5

    # Model metadata endpoint
    info_resp = client.get("/api/v1/model/info")
    assert info_resp.status_code == 200
    assert info_resp.json()["metrics"]["roc_auc"] > 0.78

    # Pydantic v2 validation rejects out-of-range features
    invalid_payload = {**payload, "port_congestion_index": 1.8}
    bad_resp = client.post("/api/v1/predict", json=invalid_payload)
    assert bad_resp.status_code == 422
