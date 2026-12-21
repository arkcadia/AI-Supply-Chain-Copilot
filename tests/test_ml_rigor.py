"""Milestone 2 tests: ML baselines, temporal split validation, ECE calibration, and PSI drift."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from scripts.evaluate_ml_and_drift import evaluate_disruption_drift
from src.ml.evaluate import compute_ece, evaluate_models_and_splits


def test_compute_ece_perfect_and_miscalibrated() -> None:
    y_true = np.array([0, 0, 1, 1])
    perfect_ece, bins = compute_ece(y_true, np.array([0.0, 0.0, 1.0, 1.0]))
    assert perfect_ece == 0.0
    assert len(bins) == 2

    bad_ece, _ = compute_ece(y_true, np.array([0.9, 0.9, 0.1, 0.1]))
    assert bad_ece > 0.7


def test_baselines_and_temporal_split_evaluation() -> None:
    report = evaluate_models_and_splits(seed=42)
    assert report["total_rows"] == 2500

    for split_key in ("stratified_80_20", "temporal_80_20"):
        models = report[split_key]["models"]
        assert set(models.keys()) == {"majority_baseline", "logistic_regression", "xgboost"}

        maj = models["majority_baseline"]["metrics"]
        lr = models["logistic_regression"]["metrics"]
        xgb = models["xgboost"]["metrics"]

        assert maj["roc_auc"] == 0.5
        assert lr["roc_auc"] > 0.85
        assert xgb["roc_auc"] > 0.85
        assert xgb["brier_score"] < maj["brier_score"]
        assert 0.0 <= xgb["ece"] <= 0.15


def test_disruption_psi_drift_simulation(tmp_path: Path) -> None:
    strike = evaluate_disruption_drift("us_west_port_strike", seed=42, model_dir=tmp_path / "m1")
    assert strike["preset_id"] == "us_west_port_strike"
    # Localized to 1 of 6 hubs (WH-003): global PSI is modest while Brier degrades
    assert strike["max_psi"] > 0.05
    assert strike["shocked_mean_pred_prob"] > strike["baseline_mean_pred_prob"]
    assert strike["shocked_brier"] > strike["baseline_brier"]

    typhoon = evaluate_disruption_drift("east_asia_typhoon", seed=42, model_dir=tmp_path / "m2")
    assert typhoon["max_psi"] >= 0.25
    assert "port_congestion_index" in typhoon["features_over_0_20"]
    assert typhoon["retrain_recommended"] is True

    surge = evaluate_disruption_drift("peak_season_surge", seed=42, model_dir=tmp_path / "m3")
    assert surge["max_psi"] >= 0.25
    assert len(surge["features_over_0_20"]) >= 3
    assert surge["retrain_recommended"] is True
