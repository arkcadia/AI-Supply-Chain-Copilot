"""ML rigor tests: baselines, temporal split, ECE calibration, and held-out PSI drift."""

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
        assert xgb["roc_auc"] > lr["roc_auc"]
        assert xgb["f1"] > lr["f1"]
        assert xgb["accuracy"] > lr["accuracy"]
        assert xgb["brier_score"] < lr["brier_score"] < maj["brier_score"]
        assert xgb["ece"] < lr["ece"]
        assert 0.0 <= xgb["ece"] <= 0.10


def test_disruption_psi_drift_simulation(tmp_path: Path) -> None:
    ml_report = evaluate_models_and_splits(seed=42)
    heldout_xgb = ml_report["stratified_80_20"]["models"]["xgboost"]["metrics"]

    strike = evaluate_disruption_drift("us_west_port_strike", seed=42, model_dir=tmp_path / "m1")
    assert strike["preset_id"] == "us_west_port_strike"
    # Verify drift calibration is evaluated strictly on held-out 20% test split (no train leakage)
    assert strike["eval_split"] == "stratified_test_20pct"
    assert strike["eval_rows"] == 500
    assert strike["baseline_brier"] == heldout_xgb["brier_score"]
    assert strike["baseline_ece"] == heldout_xgb["ece"]
    # Localized to 1 of 6 hubs (WH-003): global PSI is modest while mean prob & ECE shift
    assert strike["max_psi"] > 0.05
    assert strike["shocked_mean_pred_prob"] > strike["baseline_mean_pred_prob"]
    assert strike["shocked_brier"] != strike["baseline_brier"]
    assert strike["shocked_ece"] > strike["baseline_ece"]

    typhoon = evaluate_disruption_drift("east_asia_typhoon", seed=42, model_dir=tmp_path / "m2")
    assert typhoon["max_psi"] >= 0.25
    assert "port_congestion_index" in typhoon["features_over_0_20"]
    assert typhoon["shocked_ece"] > typhoon["baseline_ece"]
    assert typhoon["retrain_recommended"] is True

    surge = evaluate_disruption_drift("peak_season_surge", seed=42, model_dir=tmp_path / "m3")
    assert surge["max_psi"] >= 0.25
    assert len(surge["features_over_0_20"]) >= 3
    assert surge["shocked_brier"] > surge["baseline_brier"]
    assert surge["shocked_ece"] > surge["baseline_ece"]
    assert surge["retrain_recommended"] is True
