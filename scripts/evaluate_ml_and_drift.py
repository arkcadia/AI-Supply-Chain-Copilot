"""Reproducible ML benchmark (baselines, temporal split, ECE) and disruption PSI drift report."""

from __future__ import annotations

import json
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

from data.generator import compute_structural_delay_logit, generate_synthetic_dataset
from src.api.disruption_state import DISRUPTION_PRESETS, DisruptionManager
from src.api.routes.predict import MONITORED_FEATURES, compute_psi
from src.ml.evaluate import compute_ece, evaluate_models_and_splits
from src.ml.features import build_feature_dataframe, prepare_training_frame
from src.ml.train import train_delay_model

RETRAIN_PSI_THRESHOLD = 0.25
WATCH_PSI_THRESHOLD = 0.20


def evaluate_disruption_drift(
    preset_id: str = "us_west_port_strike",
    *,
    seed: int = 42,
    model_dir: Any = None,
    test_size: float = 0.20,
) -> dict[str, Any]:
    """Simulate a disruption preset through /api/v1/model/health PSI & held-out calibration logic.

    PSI is computed over the full live cohort (matching /api/v1/model/health), while baseline and
    shocked Brier/ECE are evaluated strictly on the held-out stratified 20% test split so there is
    zero train-set leakage and baseline Brier aligns exactly with the ML benchmark table.
    """
    ds = generate_synthetic_dataset(seed=seed)
    X_base, y_base = prepare_training_frame(ds)

    # Identical stratified 80/20 split indices used inside train_delay_model()
    indices = np.arange(len(X_base))
    _, test_idx = train_test_split(
        indices,
        test_size=test_size,
        random_state=seed,
        stratify=y_base,
    )

    # Join full metadata needed by DisruptionManager.apply_to_shipment
    joined = (
        ds.shipments.merge(
            ds.suppliers[
                ["supplier_id", "country", "reliability_score", "avg_lead_time_days", "tier"]
            ].rename(
                columns={
                    "country": "supplier_country",
                    "reliability_score": "supplier_reliability_score",
                    "avg_lead_time_days": "supplier_avg_lead_time_days",
                    "tier": "supplier_tier",
                }
            ),
            on="supplier_id",
            how="inner",
        )
        .merge(
            ds.carriers[["carrier_id", "mode", "base_cost_per_kg", "on_time_rate"]].rename(
                columns={
                    "mode": "carrier_mode",
                    "base_cost_per_kg": "carrier_base_cost_per_kg",
                    "on_time_rate": "carrier_on_time_rate",
                }
            ),
            on="carrier_id",
            how="inner",
        )
        .merge(
            ds.warehouses[["warehouse_id", "capacity_utilization_pct"]].rename(
                columns={"capacity_utilization_pct": "warehouse_capacity_utilization_pct"}
            ),
            on="warehouse_id",
            how="inner",
        )
    )
    joined["order_month"] = pd.to_datetime(joined["order_date"]).dt.month

    manager = DisruptionManager()
    manager.apply_preset(preset_id)
    base_records = joined.to_dict(orient="records")
    shocked_records = [manager.apply_to_shipment(r) for r in base_records]
    shocked_df = pd.DataFrame(shocked_records)

    feature_psi: list[dict[str, Any]] = []
    for key, label in MONITORED_FEATURES:
        base_vals = joined[key].to_numpy(dtype=float)
        live_vals = shocked_df[key].to_numpy(dtype=float)
        psi = compute_psi(base_vals, live_vals)
        feature_psi.append(
            {
                "feature": key,
                "label": label,
                "psi": psi,
                "crosses_0_20": psi > WATCH_PSI_THRESHOLD,
                "crosses_retrain_0_25": psi >= RETRAIN_PSI_THRESHOLD,
                "baseline_mean": round(float(np.mean(base_vals)), 3),
                "shocked_mean": round(float(np.mean(live_vals)), 3),
            }
        )

    # Measure calibration shift strictly on the held-out 20% test split (zero train-set leakage)
    train_res = train_delay_model(dataset=ds, seed=seed, model_artifact_dir=model_dir)
    model = joblib.load(train_res.model_path)

    X_test_base = X_base.iloc[test_idx]
    y_test_base = y_base.iloc[test_idx]
    shocked_test_df = shocked_df.iloc[test_idx].reset_index(drop=True)
    X_test_shock = build_feature_dataframe(shocked_test_df)

    p_base = model.predict_proba(X_test_base)[:, 1]
    p_shock = model.predict_proba(X_test_shock)[:, 1]

    # Ground-truth shocked outcomes under the shared structural model + unmodeled shock regime shift
    # (real-world disruptions introduce exogenous delay pressure beyond historical covariates)
    shocked_logit = compute_structural_delay_logit(
        port_congestion=shocked_test_df["port_congestion_index"].to_numpy(dtype=float),
        weather_risk=shocked_test_df["weather_risk_index"].to_numpy(dtype=float),
        supplier_reliability=shocked_test_df["supplier_reliability_score"].to_numpy(dtype=float),
        carrier_on_time=shocked_test_df["carrier_on_time_rate"].to_numpy(dtype=float),
        warehouse_utilization=shocked_test_df["warehouse_capacity_utilization_pct"].to_numpy(
            dtype=float
        ),
        distance_km=shocked_test_df["distance_km"].to_numpy(dtype=float),
        weight_kg=shocked_test_df["weight_kg"].to_numpy(dtype=float),
        carrier_mode=shocked_test_df["carrier_mode"].to_numpy(dtype=str),
        order_month=shocked_test_df["order_month"].to_numpy(dtype=int),
    )
    # Exogenous shock concept drift on impacted shipments (customs backlog / port closures)
    base_test_df = joined.iloc[test_idx].reset_index(drop=True)
    impacted = (
        (
            shocked_test_df["port_congestion_index"].to_numpy(dtype=float)
            > base_test_df["port_congestion_index"].to_numpy(dtype=float)
        )
        | (
            shocked_test_df["weather_risk_index"].to_numpy(dtype=float)
            > base_test_df["weather_risk_index"].to_numpy(dtype=float)
        )
        | (
            shocked_test_df["warehouse_capacity_utilization_pct"].to_numpy(dtype=float)
            > base_test_df["warehouse_capacity_utilization_pct"].to_numpy(dtype=float)
        )
    )
    # Paired counterfactual evaluation: keep untouched rows fixed at y_test_base and only
    # re-sample ground truth under the shock regime for shipments actually hit by the preset.
    shocked_logit = shocked_logit + 1.15 * impacted.astype(float)
    rng = np.random.default_rng(seed + 100)
    shocked_draws = (
        rng.random(len(shocked_test_df)) < (1.0 / (1.0 + np.exp(-shocked_logit)))
    ).astype(int)
    y_test_shock = np.where(impacted, shocked_draws, y_test_base.to_numpy(dtype=int))

    base_ece, _ = compute_ece(y_test_base, p_base)
    shock_ece, _ = compute_ece(y_test_shock, p_shock)
    base_brier = round(float(np.mean((p_base - y_test_base.to_numpy(dtype=float)) ** 2)), 4)
    shock_brier = round(float(np.mean((p_shock - y_test_shock.astype(float)) ** 2)), 4)
    max_psi = max((f["psi"] for f in feature_psi), default=0.0)

    return {
        "preset_id": preset_id,
        "preset_name": DISRUPTION_PRESETS[preset_id].name,
        "eval_split": "stratified_test_20pct",
        "eval_rows": int(len(test_idx)),
        "max_psi": round(float(max_psi), 4),
        "features_over_0_20": [f["feature"] for f in feature_psi if f["crosses_0_20"]],
        "retrain_recommended": max_psi >= RETRAIN_PSI_THRESHOLD or shock_ece > 0.08,
        "retrain_rule": f"max_psi >= {RETRAIN_PSI_THRESHOLD} OR ece > 0.08",
        "baseline_mean_pred_prob": round(float(np.mean(p_base)), 4),
        "shocked_mean_pred_prob": round(float(np.mean(p_shock)), 4),
        "baseline_brier": base_brier,
        "shocked_brier": shock_brier,
        "baseline_ece": base_ece,
        "shocked_ece": shock_ece,
        "features": feature_psi,
    }


def main() -> None:
    """Print JSON report for ML baselines, temporal split, and all disruption PSI drift presets."""
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp:
        ml_report = evaluate_models_and_splits(seed=42)
        drift_reports = {
            pid: evaluate_disruption_drift(pid, seed=42, model_dir=Path(tmp) / pid)
            for pid in (
                "east_asia_typhoon",
                "us_west_port_strike",
                "red_sea_reroute",
                "peak_season_surge",
            )
        }
    print(json.dumps({"ml_benchmark": ml_report, "disruption_drift": drift_reports}, indent=2))


if __name__ == "__main__":
    main()
