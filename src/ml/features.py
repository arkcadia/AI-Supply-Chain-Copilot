"""Leakage-free feature engineering and Pydantic v2 feature schemas for delay risk scoring."""

from __future__ import annotations

from typing import Literal

import pandas as pd
from pydantic import BaseModel, Field

from data.generator import SyntheticDataset

CARRIER_MODES: tuple[str, ...] = ("Air", "Sea", "Road", "Rail")
SUPPLIER_TIERS: tuple[str, ...] = ("Tier-1", "Tier-2", "Tier-3")

FEATURE_COLUMNS: list[str] = [
    "weight_kg",
    "shipping_cost_usd",
    "distance_km",
    "weather_risk_index",
    "port_congestion_index",
    "supplier_reliability_score",
    "supplier_avg_lead_time_days",
    "carrier_base_cost_per_kg",
    "carrier_on_time_rate",
    "warehouse_capacity_utilization_pct",
    "order_month",
    "sea_x_port_congestion",
    "cost_per_kg",
    "combined_partner_risk",
    "mode_Air",
    "mode_Sea",
    "mode_Road",
    "mode_Rail",
    "tier_Tier_1",
    "tier_Tier_2",
    "tier_Tier_3",
]


class ShipmentFeatures(BaseModel):
    """Strict Pydantic v2 input contract for delay prediction (API and MCP tool)."""

    weight_kg: float = Field(..., gt=0.0, le=100000.0, description="Shipment weight in kg.")
    shipping_cost_usd: float = Field(..., gt=0.0, description="Estimated freight cost in USD.")
    distance_km: float = Field(..., gt=0.0, le=40000.0, description="Route distance in km.")
    weather_risk_index: float = Field(
        ..., ge=0.0, le=1.0, description="Normalized weather disruption risk [0, 1]."
    )
    port_congestion_index: float = Field(
        ..., ge=0.0, le=1.0, description="Normalized destination port congestion index [0, 1]."
    )
    supplier_reliability_score: float = Field(
        ..., ge=0.0, le=1.0, description="Historical supplier OTIF reliability score [0, 1]."
    )
    supplier_avg_lead_time_days: float = Field(
        ..., gt=0.0, le=120.0, description="Supplier average lead time in calendar days."
    )
    supplier_tier: Literal["Tier-1", "Tier-2", "Tier-3"] = Field(
        default="Tier-1", description="Supplier strategic tier."
    )
    carrier_mode: Literal["Air", "Sea", "Road", "Rail"] = Field(
        ..., description="Freight transport mode."
    )
    carrier_base_cost_per_kg: float = Field(
        ..., gt=0.0, description="Carrier base freight rate per kg (USD)."
    )
    carrier_on_time_rate: float = Field(
        ..., ge=0.0, le=1.0, description="Carrier historical on-time performance [0, 1]."
    )
    warehouse_capacity_utilization_pct: float = Field(
        ..., ge=0.0, le=100.0, description="Destination warehouse capacity utilization (%)."
    )
    order_month: int = Field(
        default=6, ge=1, le=12, description="Calendar month of order placement (1-12)."
    )


def build_feature_dataframe(raw_df: pd.DataFrame) -> pd.DataFrame:
    """Transform joined shipment records into the fixed ordered numeric feature matrix."""
    df = pd.DataFrame(index=raw_df.index)

    df["weight_kg"] = raw_df["weight_kg"].astype(float)
    df["shipping_cost_usd"] = raw_df["shipping_cost_usd"].astype(float)
    df["distance_km"] = raw_df["distance_km"].astype(float)
    df["weather_risk_index"] = raw_df["weather_risk_index"].astype(float)
    df["port_congestion_index"] = raw_df["port_congestion_index"].astype(float)
    df["supplier_reliability_score"] = raw_df["supplier_reliability_score"].astype(float)
    df["supplier_avg_lead_time_days"] = raw_df["supplier_avg_lead_time_days"].astype(float)
    df["carrier_base_cost_per_kg"] = raw_df["carrier_base_cost_per_kg"].astype(float)
    df["carrier_on_time_rate"] = raw_df["carrier_on_time_rate"].astype(float)
    df["warehouse_capacity_utilization_pct"] = raw_df["warehouse_capacity_utilization_pct"].astype(
        float
    )
    df["order_month"] = raw_df["order_month"].astype(float)

    carrier_mode = raw_df["carrier_mode"].astype(str)
    supplier_tier = raw_df["supplier_tier"].astype(str)

    # Domain interaction features
    is_sea = (carrier_mode == "Sea").astype(float)
    df["sea_x_port_congestion"] = df["port_congestion_index"] * is_sea
    df["cost_per_kg"] = df["shipping_cost_usd"] / df["weight_kg"].clip(lower=1.0)
    df["combined_partner_risk"] = (1.0 - df["supplier_reliability_score"]) + (
        1.0 - df["carrier_on_time_rate"]
    )

    # Explicit one-hot encodings for clean SHAP attribution
    for mode in CARRIER_MODES:
        df[f"mode_{mode}"] = (carrier_mode == mode).astype(float)
    for tier in SUPPLIER_TIERS:
        safe_tier = tier.replace("-", "_")
        df[f"tier_{safe_tier}"] = (supplier_tier == tier).astype(float)

    return df[FEATURE_COLUMNS]


def features_to_dataframe(features: ShipmentFeatures) -> pd.DataFrame:
    """Convert a validated ShipmentFeatures model into a single-row model feature matrix."""
    return build_feature_dataframe(pd.DataFrame([features.model_dump()]))


def prepare_training_frame(dataset: SyntheticDataset) -> tuple[pd.DataFrame, pd.Series]:
    """Join relational tables and return leakage-free (X, y) for model training."""
    joined = (
        dataset.shipments.merge(
            dataset.suppliers[
                ["supplier_id", "reliability_score", "avg_lead_time_days", "tier"]
            ].rename(
                columns={
                    "reliability_score": "supplier_reliability_score",
                    "avg_lead_time_days": "supplier_avg_lead_time_days",
                    "tier": "supplier_tier",
                }
            ),
            on="supplier_id",
            how="inner",
        )
        .merge(
            dataset.carriers[
                ["carrier_id", "mode", "base_cost_per_kg", "on_time_rate"]
            ].rename(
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
            dataset.warehouses[["warehouse_id", "capacity_utilization_pct"]].rename(
                columns={"capacity_utilization_pct": "warehouse_capacity_utilization_pct"}
            ),
            on="warehouse_id",
            how="inner",
        )
    )

    joined["order_month"] = pd.to_datetime(joined["order_date"]).dt.month
    features_df = build_feature_dataframe(joined)
    target = joined["is_delayed"].astype(int)
    return features_df, target
