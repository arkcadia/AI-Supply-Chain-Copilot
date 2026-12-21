"""XGBoost delay-risk training pipeline with MLflow experiment and artifact tracking."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import joblib
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    brier_score_loss,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from sqlalchemy.engine import Engine
from xgboost import XGBClassifier

try:
    import mlflow
    import mlflow.xgboost
except ImportError:  # pragma: no cover - slim demo container without MLflow
    mlflow = None  # type: ignore[assignment]

from data.generator import SyntheticDataset, generate_synthetic_dataset
from src.core.config import get_settings
from src.core.db import get_readonly_engine
from src.core.logging import configure_logging, get_logger
from src.ml.evaluate import compute_ece
from src.ml.features import FEATURE_COLUMNS, prepare_training_frame

logger = get_logger(__name__)

MODEL_FILENAME = "delay_model.joblib"
METADATA_FILENAME = "model_metadata.json"


@dataclass(frozen=True)
class TrainingResult:
    """Summary returned after training and persisting the delay risk model."""

    model_path: Path
    metadata_path: Path
    mlflow_run_id: str | None
    metrics: dict[str, float]
    train_rows: int
    test_rows: int


def load_dataset_from_db(engine: Engine) -> SyntheticDataset:
    """Load the 4 relational tables from PostgreSQL/SQLite for ML training."""
    with engine.connect() as conn:
        suppliers = pd.read_sql("SELECT * FROM suppliers", conn)
        carriers = pd.read_sql("SELECT * FROM carriers", conn)
        warehouses = pd.read_sql("SELECT * FROM warehouses", conn)
        shipments = pd.read_sql("SELECT * FROM shipments", conn)
    return SyntheticDataset(
        suppliers=suppliers,
        carriers=carriers,
        warehouses=warehouses,
        shipments=shipments,
    )


def _normalize_tracking_uri(uri: str) -> str:
    """Normalize local tracking URIs for cross-platform MLflow 3.x compatibility."""
    if uri.startswith(("http://", "https://", "sqlite://", "postgresql://", "file://")):
        return uri
    return f"sqlite:///{Path(uri).resolve()}"


def train_delay_model(
    *,
    dataset: SyntheticDataset | None = None,
    seed: int = 42,
    model_artifact_dir: Path | None = None,
    mlflow_tracking_uri: str | None = None,
    experiment_name: str | None = None,
    from_db: bool = False,
) -> TrainingResult:
    """Train an XGBoost delay classifier, evaluate metrics, log to MLflow, and save artifacts."""
    settings = get_settings()
    artifact_dir = Path(model_artifact_dir or settings.model_artifact_dir)
    artifact_dir.mkdir(parents=True, exist_ok=True)

    if dataset is None:
        if from_db:
            dataset = load_dataset_from_db(get_readonly_engine())
        else:
            dataset = generate_synthetic_dataset(seed=seed)

    X, y = prepare_training_frame(dataset)
    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y,
        test_size=0.20,
        random_state=seed,
        stratify=y,
    )

    hyperparams: dict[str, object] = {
        "n_estimators": 180,
        "max_depth": 4,
        "learning_rate": 0.05,
        "subsample": 0.85,
        "colsample_bytree": 0.85,
        "min_child_weight": 3,
        "reg_lambda": 1.5,
        "objective": "binary:logistic",
        "eval_metric": "logloss",
        "random_state": seed,
        "n_jobs": 2,
    }

    model = XGBClassifier(**hyperparams)
    model.fit(X_train, y_train)

    y_prob = model.predict_proba(X_test)[:, 1]
    y_pred = (y_prob >= 0.5).astype(int)

    ece_val, _ = compute_ece(y_test, y_prob)
    metrics: dict[str, float] = {
        "roc_auc": round(float(roc_auc_score(y_test, y_prob)), 4),
        "f1": round(float(f1_score(y_test, y_pred)), 4),
        "precision": round(float(precision_score(y_test, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_test, y_pred, zero_division=0)), 4),
        "accuracy": round(float(accuracy_score(y_test, y_pred)), 4),
        "brier_score": round(float(brier_score_loss(y_test, y_prob)), 4),
        "ece": ece_val,
    }

    mlflow_run_id: str | None = None
    if mlflow is not None:
        tracking_uri = _normalize_tracking_uri(mlflow_tracking_uri or settings.mlflow_tracking_uri)
        exp_name = experiment_name or settings.mlflow_experiment_name

        mlflow.set_tracking_uri(tracking_uri)
        existing_exp = mlflow.get_experiment_by_name(exp_name)
        if existing_exp is None and tracking_uri.startswith("sqlite:///"):
            artifact_root = (artifact_dir / "mlartifacts").resolve().as_uri()
            mlflow.create_experiment(exp_name, artifact_location=artifact_root)
        mlflow.set_experiment(exp_name)

        with mlflow.start_run(run_name=f"xgboost-delay-seed{seed}") as run:
            mlflow_run_id = run.info.run_id
            mlflow.log_params({k: str(v) for k, v in hyperparams.items()})
            mlflow.log_param("train_rows", len(X_train))
            mlflow.log_param("test_rows", len(X_test))
            mlflow.log_param("n_features", len(FEATURE_COLUMNS))
            mlflow.log_metrics(metrics)
            mlflow.xgboost.log_model(model, name="xgboost_delay_model")

    model_path = artifact_dir / MODEL_FILENAME
    metadata_path = artifact_dir / METADATA_FILENAME

    joblib.dump(model, model_path)
    metadata = {
        "model_name": settings.mlflow_model_name,
        "model_version": mlflow_run_id[:8] if mlflow_run_id else "local-dev",
        "mlflow_run_id": mlflow_run_id,
        "trained_at_utc": datetime.now(UTC).isoformat(),
        "seed": seed,
        "train_rows": len(X_train),
        "test_rows": len(X_test),
        "feature_columns": FEATURE_COLUMNS,
        "metrics": metrics,
    }
    metadata_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")

    return TrainingResult(
        model_path=model_path,
        metadata_path=metadata_path,
        mlflow_run_id=mlflow_run_id,
        metrics=metrics,
        train_rows=len(X_train),
        test_rows=len(X_test),
    )


def main() -> None:
    """CLI entrypoint for `make train` (`python -m src.ml.train`)."""
    parser = argparse.ArgumentParser(description="Train XGBoost shipment delay risk model.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--from-db", action="store_true", help="Load training rows from database")
    parser.add_argument("--model-dir", type=Path, default=None)
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)
    result = train_delay_model(
        seed=args.seed,
        from_db=args.from_db,
        model_artifact_dir=args.model_dir,
    )
    logger.info(
        "Trained XGBoost delay model (run=%s) | metrics=%s | saved=%s",
        result.mlflow_run_id,
        result.metrics,
        result.model_path,
    )


if __name__ == "__main__":
    main()
