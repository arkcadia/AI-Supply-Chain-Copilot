"""ML delay prediction and model metadata endpoints (/api/v1/predict)."""

from fastapi import APIRouter, Depends, HTTPException

from src.ml.features import ShipmentFeatures
from src.ml.predict import DelayPrediction, DelayPredictor, get_predictor

router = APIRouter(prefix="/api/v1", tags=["ml"])


def get_delay_predictor_dep() -> DelayPredictor:
    """FastAPI dependency returning the active DelayPredictor instance."""
    try:
        return get_predictor(auto_train=True)
    except Exception as exc:  # pragma: no cover - defensive runtime guard
        raise HTTPException(status_code=503, detail=f"Model unavailable: {exc}") from exc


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
