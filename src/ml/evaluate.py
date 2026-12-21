"""ML evaluation harness: baselines vs XGBoost, stratified/temporal splits, and ECE calibration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    brier_score_loss,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

from data.generator import SyntheticDataset, generate_synthetic_dataset
from src.ml.features import prepare_training_frame


@dataclass(frozen=True)
class ReliabilityBin:
    """Single bin of a reliability diagram for probability calibration diagnostics."""

    bin_lower: float
    bin_upper: float
    count: int
    avg_confidence: float
    empirical_rate: float
    abs_gap: float


def compute_ece(
    y_true: np.ndarray | pd.Series,
    y_prob: np.ndarray,
    *,
    n_bins: int = 10,
) -> tuple[float, list[ReliabilityBin]]:
    """Compute Expected Calibration Error (ECE) and uniform-width reliability bins."""
    y_arr = np.asarray(y_true, dtype=float)
    p_arr = np.clip(np.asarray(y_prob, dtype=float), 0.0, 1.0)
    n_total = len(y_arr)
    if n_total == 0:
        return 0.0, []

    edges = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    bins: list[ReliabilityBin] = []

    for i in range(n_bins):
        lo, hi = float(edges[i]), float(edges[i + 1])
        mask = (p_arr >= lo) & (p_arr <= hi) if i == n_bins - 1 else (p_arr >= lo) & (p_arr < hi)
        count = int(np.sum(mask))
        if count == 0:
            continue
        avg_conf = float(np.mean(p_arr[mask]))
        emp_rate = float(np.mean(y_arr[mask]))
        gap = abs(avg_conf - emp_rate)
        ece += (count / n_total) * gap
        bins.append(
            ReliabilityBin(
                bin_lower=round(lo, 2),
                bin_upper=round(hi, 2),
                count=count,
                avg_confidence=round(avg_conf, 4),
                empirical_rate=round(emp_rate, 4),
                abs_gap=round(gap, 4),
            )
        )

    return round(float(ece), 4), bins


def compute_classification_metrics(
    y_true: np.ndarray | pd.Series,
    y_prob: np.ndarray,
    *,
    threshold: float = 0.5,
) -> dict[str, float]:
    """Compute discrimination and calibration metrics for a binary delay classifier."""
    y_arr = np.asarray(y_true, dtype=int)
    p_arr = np.clip(np.asarray(y_prob, dtype=float), 0.0, 1.0)
    y_pred = (p_arr >= threshold).astype(int)
    ece, _ = compute_ece(y_arr, p_arr)
    return {
        "roc_auc": round(float(roc_auc_score(y_arr, p_arr)), 4),
        "f1": round(float(f1_score(y_arr, y_pred, zero_division=0)), 4),
        "precision": round(float(precision_score(y_arr, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_arr, y_pred, zero_division=0)), 4),
        "accuracy": round(float(accuracy_score(y_arr, y_pred)), 4),
        "brier_score": round(float(brier_score_loss(y_arr, p_arr)), 4),
        "ece": ece,
    }


def _build_models(seed: int) -> dict[str, Any]:
    return {
        "majority_baseline": DummyClassifier(strategy="most_frequent"),
        "logistic_regression": Pipeline(
            [
                ("scaler", StandardScaler()),
                ("clf", LogisticRegression(max_iter=1000, random_state=seed)),
            ]
        ),
        "xgboost": XGBClassifier(
            n_estimators=180,
            max_depth=4,
            learning_rate=0.05,
            subsample=0.85,
            colsample_bytree=0.85,
            min_child_weight=3,
            reg_lambda=1.5,
            objective="binary:logistic",
            eval_metric="logloss",
            random_state=seed,
            n_jobs=2,
        ),
    }


def _evaluate_split(
    X_train: pd.DataFrame,
    X_test: pd.DataFrame,
    y_train: pd.Series,
    y_test: pd.Series,
    *,
    seed: int,
) -> dict[str, Any]:
    models = _build_models(seed)
    results: dict[str, Any] = {}
    for name, estimator in models.items():
        estimator.fit(X_train, y_train)
        probs = estimator.predict_proba(X_test)[:, 1]
        metrics = compute_classification_metrics(y_test, probs)
        _, rel_bins = compute_ece(y_test, probs)
        results[name] = {
            "metrics": metrics,
            "reliability_bins": [b.__dict__ for b in rel_bins],
        }
    return results


def evaluate_models_and_splits(
    *,
    dataset: SyntheticDataset | None = None,
    seed: int = 42,
    test_size: float = 0.20,
) -> dict[str, Any]:
    """Compare Majority, LogisticRegression, and XGBoost across stratified and temporal splits."""
    ds = dataset or generate_synthetic_dataset(seed=seed)
    X, y = prepare_training_frame(ds)

    # 1. Stratified random 80/20 split (existing benchmark split)
    X_tr_s, X_te_s, y_tr_s, y_te_s = train_test_split(
        X, y, test_size=test_size, random_state=seed, stratify=y
    )
    stratified_res = _evaluate_split(X_tr_s, X_te_s, y_tr_s, y_te_s, seed=seed)

    # 2. Temporal 80/20 split (strictly train on earlier order_dates, test on future order_dates)
    order_dates = pd.to_datetime(ds.shipments["order_date"])
    sort_idx = np.argsort(order_dates.to_numpy())
    split_point = int(round(len(sort_idx) * (1.0 - test_size)))
    tr_idx = sort_idx[:split_point]
    te_idx = sort_idx[split_point:]

    X_tr_t, X_te_t = X.iloc[tr_idx], X.iloc[te_idx]
    y_tr_t, y_te_t = y.iloc[tr_idx], y.iloc[te_idx]
    temporal_res = _evaluate_split(X_tr_t, X_te_t, y_tr_t, y_te_t, seed=seed)

    cutoff_date = str(order_dates.iloc[te_idx[0]].date())
    return {
        "seed": seed,
        "total_rows": int(len(X)),
        "positive_rate": round(float(y.mean()), 4),
        "stratified_80_20": {
            "train_rows": int(len(X_tr_s)),
            "test_rows": int(len(X_te_s)),
            "models": stratified_res,
        },
        "temporal_80_20": {
            "train_rows": int(len(X_tr_t)),
            "test_rows": int(len(X_te_t)),
            "test_start_date": cutoff_date,
            "models": temporal_res,
        },
    }
