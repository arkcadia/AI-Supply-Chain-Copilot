"""Deterministic synthetic supply chain dataset and aligned RAG document generator.

Generates:
- Relational tables: suppliers (12), carriers (8), warehouses (6), shipments (2,500)
  with engineered delay signal (high port congestion + Sea mode + low reliability -> delay).
- 10 Markdown SLA, SOP, and disruption playbook documents referencing exact DB entities.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import delete
from sqlalchemy.engine import Engine

from src.core.config import get_settings
from src.core.db import get_engine
from src.core.logging import configure_logging, get_logger
from src.core.schema import (
    carriers_table,
    init_schema,
    shipments_table,
    suppliers_table,
    warehouses_table,
)

logger = get_logger(__name__)

DEFAULT_DOCS_DIR = Path(__file__).resolve().parent / "docs"

SUPPLIER_SPECS: list[dict[str, object]] = [
    {
        "supplier_id": "SUP-001",
        "name": "Apex Precision Electronics",
        "country": "Taiwan",
        "reliability_score": 0.93,
        "avg_lead_time_days": 8.5,
        "tier": "Tier-1",
    },
    {
        "supplier_id": "SUP-002",
        "name": "Shenzhen Volta Components",
        "country": "China",
        "reliability_score": 0.74,
        "avg_lead_time_days": 14.0,
        "tier": "Tier-1",
    },
    {
        "supplier_id": "SUP-003",
        "name": "Nordic Steel & Alloys AB",
        "country": "Sweden",
        "reliability_score": 0.91,
        "avg_lead_time_days": 7.0,
        "tier": "Tier-1",
    },
    {
        "supplier_id": "SUP-004",
        "name": "Bavaria Mechatronics GmbH",
        "country": "Germany",
        "reliability_score": 0.95,
        "avg_lead_time_days": 5.5,
        "tier": "Tier-1",
    },
    {
        "supplier_id": "SUP-005",
        "name": "Pacific Rim Polymers Ltd",
        "country": "Vietnam",
        "reliability_score": 0.71,
        "avg_lead_time_days": 15.5,
        "tier": "Tier-2",
    },
    {
        "supplier_id": "SUP-006",
        "name": "Osaka MicroSensors Corp",
        "country": "Japan",
        "reliability_score": 0.96,
        "avg_lead_time_days": 6.5,
        "tier": "Tier-1",
    },
    {
        "supplier_id": "SUP-007",
        "name": "Mumbai ChemTech Industries",
        "country": "India",
        "reliability_score": 0.67,
        "avg_lead_time_days": 17.0,
        "tier": "Tier-2",
    },
    {
        "supplier_id": "SUP-008",
        "name": "Monterrey AutoParts SA",
        "country": "Mexico",
        "reliability_score": 0.83,
        "avg_lead_time_days": 9.0,
        "tier": "Tier-2",
    },
    {
        "supplier_id": "SUP-009",
        "name": "Rotterdam Maritime Hardware",
        "country": "Netherlands",
        "reliability_score": 0.88,
        "avg_lead_time_days": 6.0,
        "tier": "Tier-2",
    },
    {
        "supplier_id": "SUP-010",
        "name": "Busan Marine Composites",
        "country": "South Korea",
        "reliability_score": 0.81,
        "avg_lead_time_days": 11.5,
        "tier": "Tier-2",
    },
    {
        "supplier_id": "SUP-011",
        "name": "Gdansk Packaging Systems",
        "country": "Poland",
        "reliability_score": 0.76,
        "avg_lead_time_days": 8.0,
        "tier": "Tier-3",
    },
    {
        "supplier_id": "SUP-012",
        "name": "Santos BioMaterials Ltda",
        "country": "Brazil",
        "reliability_score": 0.63,
        "avg_lead_time_days": 19.5,
        "tier": "Tier-3",
    },
]

CARRIER_SPECS: list[dict[str, object]] = [
    {
        "carrier_id": "CAR-001",
        "name": "SkyBridge Air Cargo",
        "mode": "Air",
        "base_cost_per_kg": 6.40,
        "on_time_rate": 0.94,
    },
    {
        "carrier_id": "CAR-002",
        "name": "AeroSwift Express Freight",
        "mode": "Air",
        "base_cost_per_kg": 7.20,
        "on_time_rate": 0.96,
    },
    {
        "carrier_id": "CAR-003",
        "name": "MaerskLine Ocean Freight",
        "mode": "Sea",
        "base_cost_per_kg": 0.85,
        "on_time_rate": 0.74,
    },
    {
        "carrier_id": "CAR-004",
        "name": "Pacific Horizon Maritime",
        "mode": "Sea",
        "base_cost_per_kg": 0.72,
        "on_time_rate": 0.67,
    },
    {
        "carrier_id": "CAR-005",
        "name": "EuroTrans Road Logistics",
        "mode": "Road",
        "base_cost_per_kg": 1.95,
        "on_time_rate": 0.86,
    },
    {
        "carrier_id": "CAR-006",
        "name": "Continental Freightways",
        "mode": "Road",
        "base_cost_per_kg": 1.75,
        "on_time_rate": 0.82,
    },
    {
        "carrier_id": "CAR-007",
        "name": "TransEurasia Rail Cargo",
        "mode": "Rail",
        "base_cost_per_kg": 1.35,
        "on_time_rate": 0.85,
    },
    {
        "carrier_id": "CAR-008",
        "name": "NordRail Intermodal",
        "mode": "Rail",
        "base_cost_per_kg": 1.48,
        "on_time_rate": 0.89,
    },
]

WAREHOUSE_SPECS: list[dict[str, object]] = [
    {
        "warehouse_id": "WH-001",
        "name": "Rotterdam EuroHub",
        "region": "EU-West",
        "capacity_utilization_pct": 85.4,
    },
    {
        "warehouse_id": "WH-002",
        "name": "Hamburg Port Distribution",
        "region": "EU-North",
        "capacity_utilization_pct": 76.8,
    },
    {
        "warehouse_id": "WH-003",
        "name": "Los Angeles Gateway DC",
        "region": "US-West",
        "capacity_utilization_pct": 91.6,
    },
    {
        "warehouse_id": "WH-004",
        "name": "Savannah Atlantic Hub",
        "region": "US-East",
        "capacity_utilization_pct": 72.5,
    },
    {
        "warehouse_id": "WH-005",
        "name": "Singapore Strait Logistics",
        "region": "APAC-South",
        "capacity_utilization_pct": 88.2,
    },
    {
        "warehouse_id": "WH-006",
        "name": "Tokyo Bay Fulfillment",
        "region": "APAC-East",
        "capacity_utilization_pct": 66.4,
    },
]

# Approximate corridor distances (km) by supplier origin macro-region -> warehouse region
_COUNTRY_MACRO: dict[str, str] = {
    "Taiwan": "APAC",
    "China": "APAC",
    "Vietnam": "APAC",
    "Japan": "APAC",
    "South Korea": "APAC",
    "India": "SOUTH_ASIA",
    "Sweden": "EU",
    "Germany": "EU",
    "Netherlands": "EU",
    "Poland": "EU",
    "Mexico": "AMERICAS",
    "Brazil": "SOUTH_AMERICA",
}

_CORRIDOR_KM: dict[tuple[str, str], float] = {
    ("APAC", "EU-West"): 10800.0,
    ("APAC", "EU-North"): 10200.0,
    ("APAC", "US-West"): 11200.0,
    ("APAC", "US-East"): 14500.0,
    ("APAC", "APAC-South"): 3200.0,
    ("APAC", "APAC-East"): 2400.0,
    ("SOUTH_ASIA", "EU-West"): 7800.0,
    ("SOUTH_ASIA", "EU-North"): 7600.0,
    ("SOUTH_ASIA", "US-West"): 13900.0,
    ("SOUTH_ASIA", "US-East"): 12800.0,
    ("SOUTH_ASIA", "APAC-South"): 3900.0,
    ("SOUTH_ASIA", "APAC-East"): 6600.0,
    ("EU", "EU-West"): 950.0,
    ("EU", "EU-North"): 820.0,
    ("EU", "US-West"): 9100.0,
    ("EU", "US-East"): 6800.0,
    ("EU", "APAC-South"): 10400.0,
    ("EU", "APAC-East"): 9400.0,
    ("AMERICAS", "EU-West"): 8900.0,
    ("AMERICAS", "EU-North"): 9300.0,
    ("AMERICAS", "US-West"): 3100.0,
    ("AMERICAS", "US-East"): 2900.0,
    ("AMERICAS", "APAC-South"): 15200.0,
    ("AMERICAS", "APAC-East"): 12600.0,
    ("SOUTH_AMERICA", "EU-West"): 9800.0,
    ("SOUTH_AMERICA", "EU-North"): 10300.0,
    ("SOUTH_AMERICA", "US-West"): 10200.0,
    ("SOUTH_AMERICA", "US-East"): 8400.0,
    ("SOUTH_AMERICA", "APAC-South"): 15900.0,
    ("SOUTH_AMERICA", "APAC-East"): 18400.0,
}

_MODE_BASE_TRANSIT_DAYS: dict[str, float] = {
    "Air": 3.0,
    "Road": 6.0,
    "Rail": 10.0,
    "Sea": 19.0,
}


@dataclass(frozen=True)
class SyntheticDataset:
    """Container for all 4 generated supply chain relational tables."""

    suppliers: pd.DataFrame
    carriers: pd.DataFrame
    warehouses: pd.DataFrame
    shipments: pd.DataFrame


def estimate_shipping_cost(
    weight_kg: float,
    distance_km: float,
    base_cost_per_kg: float,
    mode: str = "Sea",
) -> float:
    """Deterministic freight cost model shared by data generation and what-if simulation."""
    distance_multiplier = 0.65 + 0.55 * (distance_km / 5000.0)
    handling_fee = {"Air": 180.0, "Sea": 260.0, "Road": 95.0, "Rail": 140.0}.get(mode, 150.0)
    raw_cost = (weight_kg * base_cost_per_kg * distance_multiplier) + handling_fee
    return round(float(max(raw_cost, 50.0)), 2)


def compute_structural_delay_logit(
    *,
    port_congestion: np.ndarray,
    weather_risk: np.ndarray,
    supplier_reliability: np.ndarray,
    carrier_on_time: np.ndarray,
    warehouse_utilization: np.ndarray,
    distance_km: np.ndarray,
    weight_kg: np.ndarray,
    carrier_mode: np.ndarray,
    order_month: np.ndarray,
) -> np.ndarray:
    """Compute structural delay log-odds combining base risk drivers and non-linear regime cliffs.

    Shared by both ``generate_shipments`` and ``scripts.evaluate_ml_and_drift`` so synthetic
    ground-truth generation and shock calibration diagnostics stay strictly aligned.
    """
    is_sea = (carrier_mode == "Sea").astype(float)
    is_air = (carrier_mode == "Air").astype(float)
    is_peak_q4 = np.isin(order_month, [10, 11, 12]).astype(float)

    # 1. Continuous baseline drivers (moderate linear base)
    linear_core = (
        -5.45
        + 1.75 * port_congestion
        + 1.45 * weather_risk
        + 2.65 * (1.0 - supplier_reliability)
        + 2.25 * (1.0 - carrier_on_time)
        + 0.40 * (distance_km / 10000.0)
        + 0.20 * np.log1p(weight_kg / 1000.0)
        - 0.35 * is_air
    )

    # 2. Non-linear supply-chain thresholds & multi-way operating regime interactions
    sea_congestion_cliff = 2.85 * ((is_sea > 0.5) & (port_congestion >= 0.58)).astype(float)
    compound_port_storm = 3.15 * ((port_congestion >= 0.52) & (weather_risk >= 0.50)).astype(float)
    hub_overflow_cliff = 2.75 * ((warehouse_utilization >= 86.0) & (weight_kg >= 750.0)).astype(
        float
    )
    fast_track_clearance = -1.65 * (
        (warehouse_utilization < 77.0) & (port_congestion < 0.48)
    ).astype(float)
    air_port_bypass = -2.65 * ((is_air > 0.5) & (port_congestion >= 0.50)).astype(float)
    air_storm_groundstop = 3.65 * ((is_air > 0.5) & (weather_risk >= 0.62)).astype(float)
    q4_partner_crunch = 2.55 * (
        (is_peak_q4 > 0.5) & (supplier_reliability < 0.85) & (is_air < 0.5)
    ).astype(float)
    partner_failure_cascade = 2.65 * (
        (supplier_reliability < 0.78) & (carrier_on_time < 0.80)
    ).astype(float)

    return (
        linear_core
        + sea_congestion_cliff
        + compound_port_storm
        + hub_overflow_cliff
        + fast_track_clearance
        + air_port_bypass
        + air_storm_groundstop
        + q4_partner_crunch
        + partner_failure_cascade
    )


def generate_suppliers() -> pd.DataFrame:
    """Return the deterministic suppliers reference table."""
    return pd.DataFrame(SUPPLIER_SPECS)


def generate_carriers() -> pd.DataFrame:
    """Return the deterministic carriers reference table."""
    return pd.DataFrame(CARRIER_SPECS)


def generate_warehouses() -> pd.DataFrame:
    """Return the deterministic warehouses reference table."""
    return pd.DataFrame(WAREHOUSE_SPECS)


def generate_shipments(
    suppliers: pd.DataFrame,
    carriers: pd.DataFrame,
    warehouses: pd.DataFrame,
    *,
    n_rows: int = 2500,
    seed: int = 42,
) -> pd.DataFrame:
    """Generate realistic shipments with engineered delay risk signal (no target leakage)."""
    rng = np.random.default_rng(seed)

    sup_idx = rng.integers(0, len(suppliers), size=n_rows)
    wh_idx = rng.integers(0, len(warehouses), size=n_rows)

    sup_rows = suppliers.iloc[sup_idx].reset_index(drop=True)
    wh_rows = warehouses.iloc[wh_idx].reset_index(drop=True)

    # Compute corridor distance + controlled noise
    distances = np.empty(n_rows, dtype=float)
    for i in range(n_rows):
        macro = _COUNTRY_MACRO[str(sup_rows.at[i, "country"])]
        region = str(wh_rows.at[i, "region"])
        base_km = _CORRIDOR_KM[(macro, region)]
        distances[i] = max(250.0, base_km * float(rng.normal(1.0, 0.08)))
    distances = np.round(distances, 1)

    # Mode selection realistically biased by corridor length (Road/Rail for shorter corridors)
    car_idx = np.empty(n_rows, dtype=int)
    for i in range(n_rows):
        if distances[i] <= 3500.0:
            probs = np.array([0.12, 0.10, 0.10, 0.08, 0.22, 0.18, 0.10, 0.10])
        else:
            probs = np.array([0.14, 0.12, 0.24, 0.22, 0.04, 0.04, 0.10, 0.10])
        car_idx[i] = int(rng.choice(len(carriers), p=probs))
    car_rows = carriers.iloc[car_idx].reset_index(drop=True)

    # Order dates spanning 2024-01-01 to 2025-11-30
    start_date = date(2024, 1, 1)
    day_offsets = rng.integers(0, 700, size=n_rows)
    order_dates = [start_date + timedelta(days=int(d)) for d in day_offsets]

    # Shipment weights (log-normal, lighter for Air, heavier for Sea/Rail)
    mode_series = car_rows["mode"].to_numpy()
    weight_scale = np.where(
        mode_series == "Air",
        220.0,
        np.where(mode_series == "Sea", 1650.0, np.where(mode_series == "Rail", 1100.0, 620.0)),
    )
    weights = np.clip(weight_scale * rng.lognormal(mean=0.0, sigma=0.55, size=n_rows), 25.0, 9500.0)
    weights = np.round(weights, 1)

    # Weather risk [0, 1] (seasonal winter/monsoon bump)
    months = np.array([d.month for d in order_dates])
    seasonal_bump = np.where(np.isin(months, [1, 2, 7, 8, 11, 12]), 0.14, 0.0)
    weather_risk = np.clip(rng.beta(2.0, 4.2, size=n_rows) + seasonal_bump, 0.02, 0.99)
    weather_risk = np.round(weather_risk, 3)

    # Port congestion [0, 1] (elevated for Sea shipments and high-utilization coastal hubs)
    wh_util = wh_rows["capacity_utilization_pct"].to_numpy(dtype=float)
    is_sea = (mode_series == "Sea").astype(float)
    is_air = (mode_series == "Air").astype(float)
    congestion_base = rng.beta(2.2, 3.6, size=n_rows)
    congestion_shift = (
        0.18 * is_sea + 0.12 * np.clip((wh_util - 75.0) / 20.0, 0.0, 1.0) - 0.10 * is_air
    )
    port_congestion = np.clip(congestion_base + congestion_shift, 0.02, 0.99)
    port_congestion = np.round(port_congestion, 3)

    # Shipping cost USD (deterministic model with minor market variance ±6%)
    base_costs = car_rows["base_cost_per_kg"].to_numpy(dtype=float)
    cost_noise = rng.normal(1.0, 0.06, size=n_rows)
    shipping_costs = np.array(
        [
            round(
                estimate_shipping_cost(
                    float(weights[i]),
                    float(distances[i]),
                    float(base_costs[i]),
                    str(mode_series[i]),
                )
                * float(np.clip(cost_noise[i], 0.85, 1.15)),
                2,
            )
            for i in range(n_rows)
        ]
    )

    # Engineered delay probability model with non-linear regime thresholds (zero target leakage)
    sup_rel = sup_rows["reliability_score"].to_numpy(dtype=float)
    car_ot = car_rows["on_time_rate"].to_numpy(dtype=float)
    sup_lead = sup_rows["avg_lead_time_days"].to_numpy(dtype=float)

    logit = compute_structural_delay_logit(
        port_congestion=port_congestion,
        weather_risk=weather_risk,
        supplier_reliability=sup_rel,
        carrier_on_time=car_ot,
        warehouse_utilization=wh_util,
        distance_km=distances,
        weight_kg=weights,
        carrier_mode=mode_series,
        order_month=months,
    )
    delay_prob = 1.0 / (1.0 + np.exp(-logit))
    is_delayed = rng.random(n_rows) < delay_prob

    # Delivery dates (derived strictly AFTER target sampling; actual_delivery_date never in ML X)
    promised_dates: list[date] = []
    actual_dates: list[date] = []
    for i in range(n_rows):
        mode_days = _MODE_BASE_TRANSIT_DAYS[str(mode_series[i])]
        dist_days = distances[i] / (2500.0 if mode_series[i] == "Air" else 900.0)
        promised_days = max(2, int(round(0.35 * sup_lead[i] + mode_days + dist_days)))
        promised_dt = order_dates[i] + timedelta(days=promised_days)
        if bool(is_delayed[i]):
            late_days = int(rng.integers(1, 10))
            actual_dt = promised_dt + timedelta(days=late_days)
        else:
            early_days = int(rng.integers(0, 3))
            earliest_ok = order_dates[i] + timedelta(days=1)
            actual_dt = max(earliest_ok, promised_dt - timedelta(days=early_days))
        promised_dates.append(promised_dt)
        actual_dates.append(actual_dt)

    return pd.DataFrame(
        {
            "shipment_id": [f"SHP-{i + 1:05d}" for i in range(n_rows)],
            "supplier_id": sup_rows["supplier_id"].tolist(),
            "carrier_id": car_rows["carrier_id"].tolist(),
            "warehouse_id": wh_rows["warehouse_id"].tolist(),
            "order_date": order_dates,
            "promised_delivery_date": promised_dates,
            "actual_delivery_date": actual_dates,
            "weight_kg": weights.tolist(),
            "shipping_cost_usd": shipping_costs.tolist(),
            "distance_km": distances.tolist(),
            "weather_risk_index": weather_risk.tolist(),
            "port_congestion_index": port_congestion.tolist(),
            "is_delayed": [bool(v) for v in is_delayed],
        }
    )


def generate_synthetic_dataset(*, seed: int = 42, n_shipments: int = 2500) -> SyntheticDataset:
    """Generate the complete deterministic supply chain relational dataset."""
    suppliers = generate_suppliers()
    carriers = generate_carriers()
    warehouses = generate_warehouses()
    shipments = generate_shipments(
        suppliers,
        carriers,
        warehouses,
        n_rows=n_shipments,
        seed=seed,
    )
    return SyntheticDataset(
        suppliers=suppliers,
        carriers=carriers,
        warehouses=warehouses,
        shipments=shipments,
    )


def build_rag_documents() -> dict[str, str]:
    """Return 10 deterministic SLA, SOP, and playbook Markdown docs aligned with DB entities."""
    return {
        "sla_shenzhen_volta.md": (
            "# Supplier SLA — Shenzhen Volta Components (SUP-002)\n\n"
            "## Contract Scope & Reliability Target\n"
            "This Service Level Agreement governs all Tier-1 electronics component orders "
            "fulfilled by **Shenzhen Volta Components** (`SUP-002`, China). The contractual "
            "On-Time In-Full (OTIF) target is **90.0%** across rolling 90-day windows, with a "
            "standard contractual lead time of **14 calendar days**.\n\n"
            "## Late Delivery Penalty Clauses\n"
            "- **Grace Period:** Up to 48 hours past `promised_delivery_date` incurs no financial "
            "penalty if proactive carrier notice is issued.\n"
            "- **Daily Penalty Rate:** Beyond 48 hours, Shenzhen Volta Components grants an "
            "automatic **2.5% invoice credit per late calendar day**, capped at **15.0% of total "
            "PO value**.\n"
            "- **Chronic Delay Remediation:** If rolling delay rate exceeds **25%** in any "
            "quarter, the supplier must co-fund 50% of expedited freight upgrades on critical "
            "SKUs.\n\n"
            "## Expedited Shipping & Mode-Switch Rules\n"
            "When predictive delay probability exceeds **0.65** on Sea shipments routed through "
            "**Los Angeles Gateway DC** or **Rotterdam EuroHub**, operations must evaluate "
            "shifting cargo from **Pacific Horizon Maritime** (`CAR-004`) to **SkyBridge Air "
            "Cargo** (`CAR-001`) or **TransEurasia Rail Cargo** (`CAR-007`). Orders under "
            "1,000 kg with delay risk >= 0.70 qualify for pre-approved Air expedite up to $5,000 "
            "incremental freight cost.\n"
        ),
        "sla_pacific_rim_polymers.md": (
            "# Supplier SLA — Pacific Rim Polymers Ltd (SUP-005)\n\n"
            "## Contract Scope & Lead Time\n"
            "**Pacific Rim Polymers Ltd** (`SUP-005`, Vietnam) is a Tier-2 industrial resin and "
            "polymer supplier with a contractual average lead time of **15.5 days** and minimum "
            "OTIF target of **85.0%**.\n\n"
            "## Penalty & Buffer Stock Clauses\n"
            "- Late deliveries exceeding **72 hours** trigger a **1.5% invoice credit per day** "
            "up to a **12.0% cap**.\n"
            "- When `port_congestion_index` at destination hubs (**Singapore Strait Logistics** "
            "or **Hamburg Port Distribution**) exceeds **0.70**, Pacific Rim Polymers must "
            "release safety stock from its bonded Ho Chi Minh staging facility within 24 hours.\n"
            "- Split-lot shipping (30% Air via **SkyBridge Air Cargo**, 70% Sea via **MaerskLine "
            "Ocean Freight**) is authorized whenever production line stockout is within 10 days.\n"
        ),
        "sla_tier1_precision_suppliers.md": (
            "# Master Tier-1 SLA — Apex Precision, Bavaria Mechatronics & Osaka MicroSensors\n\n"
            "## Covered Suppliers\n"
            "This Master Tier-1 Agreement covers our highest-reliability strategic suppliers:\n"
            "1. **Apex Precision Electronics** (`SUP-001`, Taiwan) — target OTIF **95%**, lead "
            "time 8.5 days.\n"
            "2. **Bavaria Mechatronics GmbH** (`SUP-004`, Germany) — target OTIF **96%**, lead "
            "time 5.5 days.\n"
            "3. **Osaka MicroSensors Corp** (`SUP-006`, Japan) — target OTIF **96%**, lead time "
            "6.5 days.\n"
            "4. **Nordic Steel & Alloys AB** (`SUP-003`, Sweden) — target OTIF **93%**, lead "
            "time 7.0 days.\n\n"
            "## Priority Allocation & Penalty Remedies\n"
            "- Tier-1 suppliers receive priority forecast visibility (12-week rolling horizon) "
            "and guarantee reserved capacity during Q4 peak season.\n"
            "- Any unexcused delay beyond **24 hours** triggers a **2.0% daily service credit** "
            "(cap **10%**) plus mandatory root-cause corrective action (8D report) within 5 "
            "business days.\n"
            "- For intra-EU shipments from **Bavaria Mechatronics GmbH** and **Nordic Steel & "
            "Alloys AB**, default mode is **EuroTrans Road Logistics** (`CAR-005`) or **NordRail "
            "Intermodal** (`CAR-008`), avoiding ocean port congestion exposure.\n"
        ),
        "sla_emerging_corridor_suppliers.md": (
            "# Risk-Managed SLA — Mumbai ChemTech, Santos BioMaterials & Busan Marine\n\n"
            "## Covered Suppliers\n"
            "- **Mumbai ChemTech Industries** (`SUP-007`, India, Tier-2) — lead time 17.0 days.\n"
            "- **Santos BioMaterials Ltda** (`SUP-012`, Brazil, Tier-3) — lead time 19.5 days.\n"
            "- **Busan Marine Composites** (`SUP-010`, South Korea, Tier-2) — 11.5 days.\n"
            "- **Gdansk Packaging Systems** (`SUP-011`, Poland, Tier-3) — lead time 8.0 days.\n\n"
            "## Risk Mitigation & Penalty Terms\n"
            "- Because South Asia and South America ocean lanes experience elevated weather and "
            "customs variance, purchase orders require a mandatory **4-day scheduling buffer** "
            "and pre-shipment quality inspection certificates 72 hours before vessel cutoff.\n"
            "- Late shipments beyond **72 hours** incur a **1.75% per-day penalty** (cap 12%).\n"
            "- If **Santos BioMaterials Ltda** or **Mumbai ChemTech Industries** shipments "
            "exceed **0.75** predicted delay risk, procurement may divert urgent batches to "
            "**AeroSwift Express Freight** (`CAR-002`) with Operations Manager sign-off.\n"
        ),
        "sop_ocean_carriers_incoterms.md": (
            "# Ocean Freight Carrier SOP & Incoterms 2020\n\n"
            "## Approved Ocean Carriers\n"
            "- **MaerskLine Ocean Freight** (`CAR-003`): Preferred Tier-1 ocean partner "
            "(`base_cost_per_kg`: $0.85, historical on-time rate ~74%). Priority berthing at "
            "**Rotterdam EuroHub** and **Singapore Strait Logistics**.\n"
            "- **Pacific Horizon Maritime** (`CAR-004`): Economy ocean partner "
            "(`base_cost_per_kg`: $0.72, historical on-time rate ~67%). Suitable only for "
            "non-urgent replenishment when destination `port_congestion_index < 0.55`.\n\n"
            "## Standard Incoterms 2020 Rules\n"
            "- **FOB (Free On Board):** Default term for APAC suppliers (**Apex Precision "
            "Electronics**, **Shenzhen Volta Components**, **Busan Marine Composites**). Buyer "
            "controls main ocean carriage and marine insurance.\n"
            "- **CIF (Cost, Insurance, Freight):** Used selectively for **Mumbai ChemTech "
            "Industries** and **Santos BioMaterials Ltda**; supplier arranges ocean freight to "
            "port of destination, risk transfers at loading port.\n"
            "- **DDP (Delivered Duty Paid):** Preferred for intra-EU road and rail deliveries "
            "from **Bavaria Mechatronics GmbH** and **Rotterdam Maritime Hardware** (`SUP-009`)."
            "\n\n"
            "## Demurrage & Detention Policy\n"
            "Standard ocean contracts include **5 free demurrage days** at destination ports "
            "(**Los Angeles Gateway DC**, **Rotterdam EuroHub**, **Hamburg Port Distribution**). "
            "Containers uncleared past Day 5 incur $185/day escalating to $310/day after Day 9.\n"
        ),
        "sop_expedite_mode_switching.md": (
            "# Expedite & Intermodal Mode-Switching SOP\n\n"
            "## Carrier Comparison & Use Cases\n"
            "- **Air:** **SkyBridge Air Cargo** (`CAR-001`), **AeroSwift Express Freight** "
            "(`CAR-002`) — critical stockout prevention, high-value electronics, delay risk >= "
            "0.70.\n"
            "- **Rail:** **TransEurasia Rail Cargo** (`CAR-007`), **NordRail Intermodal** "
            "(`CAR-008`) — cost-balanced Sea-to-Rail shift on APAC-EU and intra-EU lanes.\n"
            "- **Road:** **EuroTrans Road Logistics** (`CAR-005`), **Continental Freightways** "
            "(`CAR-006`) — regional distribution under 3,500 km (EU and North America).\n\n"
            "## Cost-Delta Approval Thresholds\n"
            "When running a What-If Scenario simulation (`simulate_scenario`) to switch carriers "
            "or modes:\n"
            "1. **Incremental cost <= $5,000:** Auto-approved by Supply Chain Operations if "
            "delay probability drops by at least **20 percentage points**.\n"
            "2. **Incremental cost $5,001 – $15,000:** Requires **Regional Operations Manager** "
            "approval and documented customer SLA exposure.\n"
            "3. **Incremental cost > $15,000:** Requires **VP of Supply Chain** approval; "
            "consider partial Air split-shipment instead of full load conversion.\n"
        ),
        "playbook_port_congestion.md": (
            "# Disruption Playbook — Port Congestion & Berth Backlogs\n\n"
            "## Alert Triggers\n"
            "- **Amber Alert (`port_congestion_index` 0.55 – 0.69):** Increase container "
            "tracking frequency to twice daily; pre-file customs declarations 96 hours prior to "
            "vessel ETA.\n"
            "- **Red Alert (`port_congestion_index` >= 0.70):** Activate mandatory routing "
            "review for all Sea shipments (**MaerskLine Ocean Freight**, **Pacific Horizon "
            "Maritime**) inbound to congested hubs.\n\n"
            "## Hub-Specific Diversion Corridors\n"
            "- **Los Angeles Gateway DC (`WH-003`, US-West):** Highest historical utilization "
            "(~91.6%). Under Red Alert, divert non-West-Coast demand to **Savannah Atlantic Hub** "
            "(`WH-004`, US-East) or upgrade critical electronics loads to **SkyBridge Air "
            "Cargo**.\n"
            "- **Rotterdam EuroHub (`WH-001`, EU-West):** Overflow containers route to **Hamburg "
            "Port Distribution** (`WH-002`) with inland drayage via **EuroTrans Road Logistics** "
            "(`CAR-005`) or **NordRail Intermodal** (`CAR-008`).\n"
            "- **Singapore Strait Logistics (`WH-005`, APAC-South):** Consolidate priority "
            "feeder shipments onto **TransEurasia Rail Cargo** (`CAR-007`) for EU destinations "
            "or **Tokyo Bay Fulfillment** (`WH-006`) for East Asia buffer stock.\n"
        ),
        "playbook_severe_weather.md": (
            "# Disruption Playbook — Severe Weather & Seasonal Corridors\n\n"
            "## Risk Thresholds (`weather_risk_index`)\n"
            "- **Moderate Risk (0.50 – 0.64):** Add 48-hour transit buffer to customer delivery "
            "commitments; enable moisture-barrier packaging on electronics from **Apex Precision "
            "Electronics** and **Osaka MicroSensors Corp**.\n"
            "- **Severe Risk (>= 0.65):** High probability of port closures, typhoon diversions "
            "(July–August APAC), or North Atlantic/European winter storms (November–February).\n\n"
            "## Mitigation Actions\n"
            "1. Re-score all active shipments with `weather_risk_index >= 0.65` using the XGBoost "
            "delay risk model and review SHAP top contributors.\n"
            "2. Shift temperature- or moisture-sensitive freight off **Pacific Horizon "
            "Maritime** (`CAR-004`) onto enclosed **NordRail Intermodal** (`CAR-008`) or "
            "**AeroSwift Express Freight** (`CAR-002`).\n"
            "3. Notify downstream warehouse managers at **Hamburg Port Distribution** and "
            "**Savannah Atlantic Hub** 72 hours ahead of storm landfall to reserve staging bays.\n"
        ),
        "sop_customs_clearance.md": (
            "# Global Customs Clearance & Trade Compliance SOP\n\n"
            "## Pre-Arrival Documentation Checklist\n"
            "All international shipments must submit electronic customs packages at least **48 "
            "hours before arrival** (Air) or **96 hours before arrival** (Sea):\n"
            "- Commercial Invoice with 10-digit HS Tariff Classification codes\n"
            "- Packing List matching exact `weight_kg` and carton count\n"
            "- Certificate of Origin:\n"
            "  - **USMCA Certificate** for **Monterrey AutoParts SA** (`SUP-008`, Mexico) "
            "entering **Los Angeles Gateway DC** or **Savannah Atlantic Hub** via **Continental "
            "Freightways** (`CAR-006`).\n"
            "  - **EUR.1 / Origin Declaration** for **Nordic Steel & Alloys AB** (`SUP-003`) and "
            "**Bavaria Mechatronics GmbH** (`SUP-004`).\n\n"
            "## Customs Hold Escalation\n"
            "Shipments held in customs inspection longer than **24 hours** are flagged "
            "automatically as delay risk escalations. Brokers must resolve HS classification "
            "disputes within 12 hours to avoid ocean demurrage fees.\n"
        ),
        "policy_warehouse_capacity_overflow.md": (
            "# Warehouse Capacity Management & Overflow Policy\n\n"
            "## Capacity Utilization Thresholds (`capacity_utilization_pct`)\n"
            "- **Normal (< 75%):** Standard inbound receiving dock allocation (**Savannah "
            "Atlantic Hub** 72.5%, **Tokyo Bay Fulfillment** 66.4%).\n"
            "- **Elevated (75% – 84.9%):** Prioritize Tier-1 supplier unloading slots (**Hamburg "
            "Port Distribution** 76.8%).\n"
            "- **Critical (>= 85%):** Trigger automatic overflow balancing (**Los Angeles "
            "Gateway DC** 91.6%, **Singapore Strait Logistics** 88.2%, **Rotterdam EuroHub** "
            "85.4%).\n\n"
            "## Overflow Routing Pairs\n"
            "- **US Corridor:** Divert excess inbound volume from **Los Angeles Gateway DC** "
            "(`WH-003`) to **Savannah Atlantic Hub** (`WH-004`).\n"
            "- **EU Corridor:** Balance overflow from **Rotterdam EuroHub** (`WH-001`) to "
            "**Hamburg Port Distribution** (`WH-002`) via **EuroTrans Road Logistics** or "
            "**NordRail Intermodal**.\n"
            "- **APAC Corridor:** Shift staging inventory from **Singapore Strait Logistics** "
            "(`WH-005`) to **Tokyo Bay Fulfillment** (`WH-006`).\n"
        ),
    }


def write_rag_documents(docs_dir: Path = DEFAULT_DOCS_DIR) -> list[Path]:
    """Write all deterministic Markdown documents to docs_dir and return sorted paths."""
    docs_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for filename, content in sorted(build_rag_documents().items()):
        path = docs_dir / filename
        path.write_text(content.strip() + "\n", encoding="utf-8")
        written.append(path)
    return written


def load_dataset_to_db(dataset: SyntheticDataset, engine: Engine) -> dict[str, int]:
    """Idempotently load all 4 relational tables into the configured database."""
    init_schema(engine)
    with engine.begin() as conn:
        # Delete in FK-safe child-to-parent order
        conn.execute(delete(shipments_table))
        conn.execute(delete(suppliers_table))
        conn.execute(delete(carriers_table))
        conn.execute(delete(warehouses_table))

        conn.execute(suppliers_table.insert(), dataset.suppliers.to_dict(orient="records"))
        conn.execute(carriers_table.insert(), dataset.carriers.to_dict(orient="records"))
        conn.execute(warehouses_table.insert(), dataset.warehouses.to_dict(orient="records"))
        conn.execute(shipments_table.insert(), dataset.shipments.to_dict(orient="records"))

    return {
        "suppliers": len(dataset.suppliers),
        "carriers": len(dataset.carriers),
        "warehouses": len(dataset.warehouses),
        "shipments": len(dataset.shipments),
    }


def main() -> None:
    """CLI entrypoint for generating synthetic data, Markdown docs, and optional DB seeding."""
    parser = argparse.ArgumentParser(description="Generate synthetic supply chain data & RAG docs.")
    parser.add_argument("--seed", type=int, default=None, help="Deterministic RNG seed")
    parser.add_argument("--n-shipments", type=int, default=2500, help="Number of shipment rows")
    parser.add_argument("--docs-dir", type=Path, default=DEFAULT_DOCS_DIR, help="Output docs dir")
    parser.add_argument("--load-db", action="store_true", help="Load relational data into DB")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)
    seed = settings.seed if args.seed is None else args.seed

    dataset = generate_synthetic_dataset(seed=seed, n_shipments=args.n_shipments)
    doc_paths = write_rag_documents(args.docs_dir)
    delay_rate = float(dataset.shipments["is_delayed"].mean())
    logger.info(
        "Generated %d shipments (delay_rate=%.3f) and %d RAG docs in %s",
        len(dataset.shipments),
        delay_rate,
        len(doc_paths),
        args.docs_dir,
    )

    if args.load_db:
        counts = load_dataset_to_db(dataset, get_engine())
        logger.info("Loaded relational dataset into database: %s", counts)


if __name__ == "__main__":
    main()
