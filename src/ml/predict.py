"""Delay risk inference service with per-prediction SHAP feature attributions."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

import joblib
import numpy as np
import shap
from pydantic import BaseModel, Field

from src.core.config import get_settings
from src.ml.features import FEATURE_COLUMNS, ShipmentFeatures, features_to_dataframe
from src.ml.train import METADATA_FILENAME, MODEL_FILENAME, train_delay_model


class ShapContribution(BaseModel):
    """Single feature's SHAP log-odds contribution to a delay risk prediction."""

    feature: str = Field(description="Engineered feature name.")
    feature_value: float = Field(description="Numeric feature value for this shipment.")
    shap_value: float = Field(description="SHAP contribution (positive increases delay risk).")
    direction: Literal["increases_risk", "decreases_risk"] = Field(
        description="Whether this feature pushed delay probability up or down."
    )


class DelayPrediction(BaseModel):
    """Structured ML prediction response with calibrated probability and top-5 SHAP factors."""

    delay_probability: float = Field(
        ..., ge=0.0, le=1.0, description="Predicted probability of shipment delay."
    )
    predicted_delayed: bool = Field(
        description="Binary classification at the 0.50 decision threshold."
    )
    risk_tier: Literal["low", "medium", "high"] = Field(
        description="Operational risk tier: low (<0.35), medium (0.35-0.65), high (>=0.65)."
    )
    base_value: float = Field(description="SHAP TreeExplainer expected log-odds base value.")
    top_shap_factors: list[ShapContribution] = Field(
        description="Top-5 features ranked by absolute SHAP impact."
    )
    model_version: str = Field(description="Model version / MLflow run identifier.")


def _risk_tier(probability: float) -> Literal["low", "medium", "high"]:
    if probability >= 0.65:
        return "high"
    if probability >= 0.35:
        return "medium"
    return "low"


class DelayPredictor:
    """Loads the trained XGBoost model and computes predictions + TreeSHAP explanations."""

    def __init__(self, model, metadata: dict[str, object]) -> None:
        self.model = model
        self.metadata = metadata
        self.feature_columns: list[str] = list(metadata.get("feature_columns", FEATURE_COLUMNS))
        self.model_version: str = str(metadata.get("model_version", "local-dev"))
        self._explainer = shap.TreeExplainer(self.model)

    @classmethod
    def from_artifact_dir(
        cls,
        artifact_dir: Path | None = None,
        *,
        auto_train: bool = False,
    ) -> DelayPredictor:
        """Load persisted model bundle from disk, optionally training on first run."""
        settings = get_settings()
        target_dir = Path(artifact_dir or settings.model_artifact_dir)
        model_path = target_dir / MODEL_FILENAME
        metadata_path = target_dir / METADATA_FILENAME

        if not model_path.exists():
            if not auto_train:
                raise FileNotFoundError(
                    f"Trained model not found at {model_path}. Run `make train` first."
                )
            train_delay_model(seed=settings.seed, model_artifact_dir=target_dir)

        model = joblib.load(model_path)
        metadata = (
            json.loads(metadata_path.read_text(encoding="utf-8"))
            if metadata_path.exists()
            else {"feature_columns": FEATURE_COLUMNS, "model_version": "local-dev"}
        )
        return cls(model=model, metadata=metadata)

    def predict(self, features: ShipmentFeatures, *, top_k: int = 5) -> DelayPrediction:
        """Score a single shipment and return its top-k SHAP feature attributions."""
        frame = features_to_dataframe(features)[self.feature_columns]
        prob = float(self.model.predict_proba(frame)[0, 1])
        prob = max(0.0, min(1.0, prob))

        raw_shap = self._explainer.shap_values(frame)
        if isinstance(raw_shap, list):
            shap_row = np.asarray(raw_shap[-1][0], dtype=float)
        else:
            shap_arr = np.asarray(raw_shap, dtype=float)
            shap_row = shap_arr[0] if shap_arr.ndim == 2 else shap_arr

        expected_val = self._explainer.expected_value
        if isinstance(expected_val, (list, np.ndarray)):
            base_value = float(np.asarray(expected_val).ravel()[-1])
        else:
            base_value = float(expected_val)

        contributions: list[ShapContribution] = []
        row_values = frame.iloc[0]
        for col, sv in zip(self.feature_columns, shap_row, strict=True):
            val = float(row_values[col])
            sv_float = float(sv)
            contributions.append(
                ShapContribution(
                    feature=col,
                    feature_value=round(val, 4),
                    shap_value=round(sv_float, 4),
                    direction="increases_risk" if sv_float >= 0.0 else "decreases_risk",
                )
            )

        contributions.sort(key=lambda item: abs(item.shap_value), reverse=True)

        return DelayPrediction(
            delay_probability=round(prob, 4),
            predicted_delayed=prob >= 0.5,
            risk_tier=_risk_tier(prob),
            base_value=round(base_value, 4),
            top_shap_factors=contributions[:top_k],
            model_version=self.model_version,
        )


@lru_cache(maxsize=4)
def get_predictor(artifact_dir: str | None = None, *, auto_train: bool = True) -> DelayPredictor:
    """Return a cached DelayPredictor instance for FastAPI and MCP tools."""
    resolved = Path(artifact_dir) if artifact_dir else None
    return DelayPredictor.from_artifact_dir(resolved, auto_train=auto_train)
