"""Constrained multi-shipment reroute portfolio optimizer backed by scipy.optimize.milp (HiGHS).

Zero extra dependencies beyond scipy (already bundled with scikit-learn/xgboost), keeping the
512 MB Render Free container footprint unchanged while providing exact MILP optimality.
"""

from __future__ import annotations

from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, Field
from scipy.optimize import Bounds, LinearConstraint, milp
from sqlalchemy import text
from sqlalchemy.engine import Engine

from data.generator import estimate_shipping_cost
from src.core.db import get_readonly_engine
from src.core.tracing import trace_span
from src.ml.features import ShipmentFeatures
from src.ml.predict import DelayPredictor, get_predictor

TransportMode = Literal["Air", "Sea", "Road", "Rail"]


class OptimizePortfolioInput(BaseModel):
    """Pydantic v2 input contract for multi-shipment constrained reroute optimization."""

    shipment_ids: list[str] = Field(
        ...,
        min_length=1,
        max_length=30,
        description="List of critical/disrupted shipment IDs to jointly optimize.",
    )
    max_budget_usd: float = Field(
        default=25000.0,
        ge=0.0,
        le=5_000_000.0,
        description="Hard cap on total incremental reroute spend (USD).",
    )
    sla_penalty_per_delayed_shipment_usd: float = Field(
        default=4500.0,
        ge=0.0,
        le=500_000.0,
        description="Expected SLA penalty cost per delayed shipment (USD).",
    )
    max_hub_utilization_pct: float = Field(
        default=90.0,
        ge=50.0,
        le=100.0,
        description="Hard destination warehouse capacity threshold (90% Overflow policy).",
    )
    carrier_capacity_limits: dict[str, int] | None = Field(
        default=None,
        description="Optional per-carrier max shipment count cap (e.g. {'CAR-001': 2}).",
    )
    candidate_modes: list[TransportMode] = Field(
        default_factory=lambda: ["Air", "Sea", "Road", "Rail"],
        min_length=1,
        description="Allowed transport modes for reallocation.",
    )


class ShipmentAllocation(BaseModel):
    """Optimized carrier & warehouse assignment for a single shipment."""

    shipment_id: str
    baseline_carrier_id: str
    assigned_carrier_id: str
    assigned_carrier_name: str
    assigned_mode: TransportMode
    assigned_warehouse_id: str
    rerouted: bool
    cost_delta_usd: float
    delay_prob_before: float
    delay_prob_after: float


class PortfolioOptimizationResult(BaseModel):
    """Result of MILP portfolio reallocation under budget, carrier, and hub constraints."""

    status: Literal["optimal", "infeasible"]
    solver: str = "scipy-highs-milp"
    shipments_evaluated: int
    shipments_rerouted: int
    baseline_expected_delay_count: float
    optimized_expected_delay_count: float
    total_incremental_cost_usd: float
    expected_sla_savings_usd: float
    net_expected_benefit_usd: float
    budget_cap_usd: float
    max_hub_utilization_pct: float
    allocations: list[ShipmentAllocation]
    summary: str


def optimize_reroute_portfolio(
    payload: OptimizePortfolioInput,
    *,
    engine: Engine | None = None,
    predictor: DelayPredictor | None = None,
) -> PortfolioOptimizationResult:
    """Solve a binary MILP to jointly reallocate shipments under budget, carrier, and hub caps."""
    active_engine = engine or get_readonly_engine()
    active_predictor = predictor or get_predictor(auto_train=True)
    unique_ids = list(dict.fromkeys(payload.shipment_ids))

    with trace_span("optimizer.milp", shipments=len(unique_ids)), active_engine.connect() as conn:
        carriers = [
            dict(r)
            for r in conn.execute(
                text("SELECT * FROM carriers ORDER BY on_time_rate DESC, base_cost_per_kg ASC")
            )
            .mappings()
            .all()
        ]
        warehouses = [
            dict(r)
            for r in conn.execute(
                text("SELECT * FROM warehouses ORDER BY capacity_utilization_pct ASC")
            )
            .mappings()
            .all()
        ]
        wh_by_id = {str(w["warehouse_id"]): w for w in warehouses}

        best_carrier_by_mode: dict[str, dict[str, Any]] = {}
        for car in carriers:
            mode = str(car["mode"])
            if mode in payload.candidate_modes and mode not in best_carrier_by_mode:
                best_carrier_by_mode[mode] = car

        # Fetch requested shipments with full joins
        placeholders = ", ".join(f":id_{i}" for i in range(len(unique_ids)))
        params = {f"id_{i}": sid for i, sid in enumerate(unique_ids)}
        shp_sql = text(
            f"""
            SELECT
                sh.shipment_id,
                sh.order_date,
                sh.weight_kg,
                sh.shipping_cost_usd,
                sh.distance_km,
                sh.weather_risk_index,
                sh.port_congestion_index,
                sup.reliability_score AS supplier_reliability_score,
                sup.avg_lead_time_days AS supplier_avg_lead_time_days,
                sup.tier AS supplier_tier,
                car.carrier_id AS carrier_id,
                car.name AS carrier_name,
                car.mode AS carrier_mode,
                car.base_cost_per_kg AS carrier_base_cost_per_kg,
                car.on_time_rate AS carrier_on_time_rate,
                wh.warehouse_id AS warehouse_id,
                wh.capacity_utilization_pct AS warehouse_capacity_utilization_pct
            FROM shipments sh
            JOIN suppliers sup ON sh.supplier_id = sup.supplier_id
            JOIN carriers car ON sh.carrier_id = car.carrier_id
            JOIN warehouses wh ON sh.warehouse_id = wh.warehouse_id
            WHERE sh.shipment_id IN ({placeholders})
            """
        )
        rows = [dict(r) for r in conn.execute(shp_sql, params).mappings().all()]

    if not rows:
        raise ValueError(f"None of the requested shipments were found: {unique_ids}")

    # Preserve requested ordering
    row_by_id = {str(r["shipment_id"]): r for r in rows}
    ordered_rows = [row_by_id[sid] for sid in unique_ids if sid in row_by_id]

    # Pick lowest-utilization relief hub below max_hub_utilization_pct for overflow diversion
    relief_hub = next(
        (
            w
            for w in warehouses
            if float(w["capacity_utilization_pct"]) < payload.max_hub_utilization_pct
        ),
        None,
    )

    # Build discrete decision options per shipment: (shipment_idx, option_dict)
    options: list[dict[str, Any]] = []
    ship_option_indices: list[list[int]] = []
    baseline_probs: list[float] = []

    for s_idx, row in enumerate(ordered_rows):
        raw_dt = row["order_date"]
        order_month = int(raw_dt.split("-")[1]) if isinstance(raw_dt, str) else int(raw_dt.month)
        base_features = ShipmentFeatures(
            weight_kg=float(row["weight_kg"]),
            shipping_cost_usd=float(row["shipping_cost_usd"]),
            distance_km=float(row["distance_km"]),
            weather_risk_index=float(row["weather_risk_index"]),
            port_congestion_index=float(row["port_congestion_index"]),
            supplier_reliability_score=float(row["supplier_reliability_score"]),
            supplier_avg_lead_time_days=float(row["supplier_avg_lead_time_days"]),
            supplier_tier=row["supplier_tier"],
            carrier_mode=row["carrier_mode"],
            carrier_base_cost_per_kg=float(row["carrier_base_cost_per_kg"]),
            carrier_on_time_rate=float(row["carrier_on_time_rate"]),
            warehouse_capacity_utilization_pct=float(row["warehouse_capacity_utilization_pct"]),
            order_month=order_month,
        )
        base_pred = active_predictor.predict(base_features)
        baseline_probs.append(base_pred.delay_probability)
        base_cost = float(row["shipping_cost_usd"])
        base_car_id = str(row["carrier_id"])
        base_wh_id = str(row["warehouse_id"])
        base_wh_util = float(row["warehouse_capacity_utilization_pct"])

        candidate_carriers: list[dict[str, Any]] = [
            {
                "carrier_id": base_car_id,
                "name": str(row["carrier_name"]),
                "mode": str(row["carrier_mode"]),
                "base_cost_per_kg": float(row["carrier_base_cost_per_kg"]),
                "on_time_rate": float(row["carrier_on_time_rate"]),
                "_is_baseline_carrier": True,
            }
        ]
        for car in best_carrier_by_mode.values():
            if str(car["carrier_id"]) != base_car_id:
                candidate_carriers.append({**car, "_is_baseline_carrier": False})

        # Candidate hubs: baseline hub, plus relief hub if baseline exceeds cap
        candidate_hubs = [wh_by_id[base_wh_id]]
        if (
            base_wh_util > payload.max_hub_utilization_pct
            and relief_hub is not None
            and str(relief_hub["warehouse_id"]) != base_wh_id
        ):
            candidate_hubs.append(relief_hub)

        opt_indices: list[int] = []
        for car in candidate_carriers:
            for hub in candidate_hubs:
                is_baseline = bool(car["_is_baseline_carrier"]) and (
                    str(hub["warehouse_id"]) == base_wh_id
                )
                hub_util = float(hub["capacity_utilization_pct"])
                if is_baseline:
                    opt_cost = base_cost
                    opt_prob = base_pred.delay_probability
                else:
                    opt_cost = estimate_shipping_cost(
                        weight_kg=float(row["weight_kg"]),
                        distance_km=float(row["distance_km"]),
                        base_cost_per_kg=float(car["base_cost_per_kg"]),
                        mode=str(car["mode"]),
                    )
                    if str(hub["warehouse_id"]) != base_wh_id:
                        opt_cost = round(opt_cost + 350.0, 2)  # inter-hub diversion handling fee
                    alt_features = base_features.model_copy(
                        update={
                            "shipping_cost_usd": opt_cost,
                            "carrier_mode": str(car["mode"]),
                            "carrier_base_cost_per_kg": float(car["base_cost_per_kg"]),
                            "carrier_on_time_rate": float(car["on_time_rate"]),
                            "warehouse_capacity_utilization_pct": hub_util,
                        }
                    )
                    opt_prob = active_predictor.predict(alt_features).delay_probability

                cost_delta = round(opt_cost - base_cost, 2)
                inc_spend = max(0.0, cost_delta)
                expected_total_cost = opt_cost + (
                    payload.sla_penalty_per_delayed_shipment_usd * opt_prob
                )

                opt_idx = len(options)
                options.append(
                    {
                        "s_idx": s_idx,
                        "shipment_id": str(row["shipment_id"]),
                        "baseline_carrier_id": base_car_id,
                        "carrier_id": str(car["carrier_id"]),
                        "carrier_name": str(car["name"]),
                        "mode": str(car["mode"]),
                        "warehouse_id": str(hub["warehouse_id"]),
                        "warehouse_util_pct": hub_util,
                        "rerouted": not is_baseline,
                        "cost_delta_usd": cost_delta,
                        "inc_spend": inc_spend,
                        "prob_before": base_pred.delay_probability,
                        "prob_after": opt_prob,
                        "objective": expected_total_cost,
                    }
                )
                opt_indices.append(opt_idx)
        ship_option_indices.append(opt_indices)

    n_vars = len(options)
    c_vec = np.array([opt["objective"] for opt in options], dtype=float)
    integrality = np.ones(n_vars, dtype=int)
    bounds = Bounds(lb=np.zeros(n_vars), ub=np.ones(n_vars))

    constraint_rows: list[np.ndarray] = []
    lb_list: list[float] = []
    ub_list: list[float] = []

    # 1. Exactly one option per shipment
    for opt_indices in ship_option_indices:
        row_vec = np.zeros(n_vars, dtype=float)
        row_vec[opt_indices] = 1.0
        constraint_rows.append(row_vec)
        lb_list.append(1.0)
        ub_list.append(1.0)

    # 2. Hard incremental reroute budget cap
    budget_vec = np.array([opt["inc_spend"] for opt in options], dtype=float)
    constraint_rows.append(budget_vec)
    lb_list.append(-np.inf)
    ub_list.append(float(payload.max_budget_usd))

    # 3. Hard carrier capacity caps (if specified)
    if payload.carrier_capacity_limits:
        for cid, cap in payload.carrier_capacity_limits.items():
            cap_vec = np.array(
                [1.0 if opt["carrier_id"] == cid else 0.0 for opt in options],
                dtype=float,
            )
            constraint_rows.append(cap_vec)
            lb_list.append(-np.inf)
            ub_list.append(float(cap))

    # 4. Hard warehouse overflow constraint (disallow options exceeding max_hub_utilization_pct
    #    when a relief hub exists, or enforce via upper bound = 0)
    if relief_hub is not None:
        for idx, opt in enumerate(options):
            if float(opt["warehouse_util_pct"]) > payload.max_hub_utilization_pct:
                ov_vec = np.zeros(n_vars, dtype=float)
                ov_vec[idx] = 1.0
                constraint_rows.append(ov_vec)
                lb_list.append(0.0)
                ub_list.append(0.0)

    constraints = LinearConstraint(np.vstack(constraint_rows), lb=lb_list, ub=ub_list)
    res = milp(c=c_vec, integrality=integrality, bounds=bounds, constraints=constraints)

    base_expected_delays = round(float(sum(baseline_probs)), 4)
    if not res.success or res.x is None:
        return PortfolioOptimizationResult(
            status="infeasible",
            shipments_evaluated=len(ordered_rows),
            shipments_rerouted=0,
            baseline_expected_delay_count=base_expected_delays,
            optimized_expected_delay_count=base_expected_delays,
            total_incremental_cost_usd=0.0,
            expected_sla_savings_usd=0.0,
            net_expected_benefit_usd=0.0,
            budget_cap_usd=payload.max_budget_usd,
            max_hub_utilization_pct=payload.max_hub_utilization_pct,
            allocations=[],
            summary=(
                f"Infeasible optimization problem under budget=${payload.max_budget_usd:,.2f}, "
                f"hub cap={payload.max_hub_utilization_pct:.1f}%, and carrier capacity limits "
                f"({res.message})."
            ),
        )

    chosen_idx = [i for i, val in enumerate(res.x) if val > 0.5]
    allocations: list[ShipmentAllocation] = []
    total_inc_cost = 0.0
    opt_expected_delays = 0.0
    rerouted_count = 0

    for idx in chosen_idx:
        opt = options[idx]
        if opt["rerouted"]:
            rerouted_count += 1
        total_inc_cost += float(opt["inc_spend"])
        opt_expected_delays += float(opt["prob_after"])
        allocations.append(
            ShipmentAllocation(
                shipment_id=opt["shipment_id"],
                baseline_carrier_id=opt["baseline_carrier_id"],
                assigned_carrier_id=opt["carrier_id"],
                assigned_carrier_name=opt["carrier_name"],
                assigned_mode=opt["mode"],
                assigned_warehouse_id=opt["warehouse_id"],
                rerouted=bool(opt["rerouted"]),
                cost_delta_usd=round(float(opt["cost_delta_usd"]), 2),
                delay_prob_before=round(float(opt["prob_before"]), 4),
                delay_prob_after=round(float(opt["prob_after"]), 4),
            )
        )

    opt_expected_delays = round(opt_expected_delays, 4)
    sla_savings = round(
        (base_expected_delays - opt_expected_delays)
        * payload.sla_penalty_per_delayed_shipment_usd,
        2,
    )
    total_inc_cost = round(total_inc_cost, 2)
    net_benefit = round(sla_savings - total_inc_cost, 2)

    return PortfolioOptimizationResult(
        status="optimal",
        shipments_evaluated=len(ordered_rows),
        shipments_rerouted=rerouted_count,
        baseline_expected_delay_count=base_expected_delays,
        optimized_expected_delay_count=opt_expected_delays,
        total_incremental_cost_usd=total_inc_cost,
        expected_sla_savings_usd=sla_savings,
        net_expected_benefit_usd=net_benefit,
        budget_cap_usd=payload.max_budget_usd,
        max_hub_utilization_pct=payload.max_hub_utilization_pct,
        allocations=allocations,
        summary=(
            f"Optimal HiGHS MILP plan: rerouted {rerouted_count}/{len(ordered_rows)} shipments "
            f"within ${payload.max_budget_usd:,.2f} budget (spend=${total_inc_cost:,.2f}, "
            f"expected delays {base_expected_delays:.2f} -> {opt_expected_delays:.2f}, "
            f"net benefit=${net_benefit:+,.2f})."
        ),
    )
