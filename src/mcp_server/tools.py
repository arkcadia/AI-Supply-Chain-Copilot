"""Core dependency-injectable implementations of the 4 guardrailed supply chain tools."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from data.generator import estimate_shipping_cost
from src.core.config import get_settings
from src.core.db import get_readonly_engine
from src.core.tracing import trace_span
from src.mcp_server.schemas import (
    DocSearchInput,
    DocSearchResult,
    LiveSignalsQueryInput,
    ScenarioSnapshot,
    SimulateScenarioInput,
    SimulationResult,
    SQLQueryInput,
    SQLQueryResult,
)
from src.mcp_server.sql_guardrail import validate_and_sanitize_sql
from src.ml.features import ShipmentFeatures
from src.ml.predict import DelayPrediction, DelayPredictor, get_predictor
from src.rag.embeddings import EmbeddingProvider
from src.rag.retriever import search_documents
from src.signals.repository import get_live_signals_snapshot
from src.signals.schemas import LiveSignalsSnapshot


def _json_safe(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def execute_readonly_sql(
    payload: SQLQueryInput,
    *,
    engine: Engine | None = None,
    default_limit: int | None = None,
) -> SQLQueryResult:
    """Validate SQL via sqlglot AST guardrail and execute on the dedicated read-only engine."""
    settings = get_settings()
    limit = default_limit or settings.sql_default_limit
    active_engine = engine or get_readonly_engine()
    output_dialect = "sqlite" if active_engine.dialect.name == "sqlite" else "postgres"

    sanitized_sql = validate_and_sanitize_sql(
        payload.sql,
        default_limit=limit,
        output_dialect=output_dialect,
    )

    with trace_span("sql.execute", dialect=output_dialect), active_engine.connect() as conn:
        result = conn.execute(text(sanitized_sql))
        columns = list(result.keys())
        rows = [
            {col: _json_safe(val) for col, val in zip(columns, raw_row, strict=True)}
            for raw_row in result.fetchall()
        ]

    return SQLQueryResult(
        executed_sql=sanitized_sql,
        columns=columns,
        rows=rows,
        row_count=len(rows),
        truncated=len(rows) >= limit,
    )


def execute_readonly_sql_with_retry(
    payload: SQLQueryInput,
    *,
    repair_fn: Callable[[str, str], str] | None = None,
    max_retries: int = 2,
    engine: Engine | None = None,
    default_limit: int | None = None,
) -> tuple[SQLQueryResult, int]:
    """Execute read-only SQL with bounded self-correction on DB execution errors.

    Every attempt (initial + up to ``max_retries``) is validated through ``sqlglot`` AST
    guardrails and executed strictly on the read-only engine. Guardrail violations
    (``SQLGuardrailError``) are raised immediately and never retried.
    """
    from src.mcp_server.sql_guardrail import SQLGuardrailError

    bounded_retries = max(0, min(max_retries, 2))
    current_sql = payload.sql
    last_exc: Exception | None = None

    for attempt in range(bounded_retries + 1):
        try:
            result = execute_readonly_sql(
                SQLQueryInput(sql=current_sql),
                engine=engine,
                default_limit=default_limit,
            )
            return result, attempt
        except SQLGuardrailError:
            raise
        except Exception as exc:
            last_exc = exc
            if repair_fn is None or attempt >= bounded_retries:
                raise
            current_sql = repair_fn(current_sql, str(exc))

    assert last_exc is not None  # pragma: no cover
    raise last_exc


def execute_doc_search(
    payload: DocSearchInput,
    *,
    engine: Engine | None = None,
    embedder: EmbeddingProvider | None = None,
) -> DocSearchResult:
    """Run cosine-similarity RAG retrieval over embedded SLA/SOP/playbook documents."""
    hits = search_documents(
        payload.query,
        top_k=payload.top_k,
        engine=engine,
        embedder=embedder,
    )
    citations = list(dict.fromkeys(hit.source_file for hit in hits))
    return DocSearchResult(query=payload.query, hits=hits, citations=citations)


def execute_delay_prediction(
    features: ShipmentFeatures,
    *,
    predictor: DelayPredictor | None = None,
) -> DelayPrediction:
    """Compute XGBoost delay risk probability and top-5 SHAP feature attributions."""
    active_predictor = predictor or get_predictor(auto_train=True)
    return active_predictor.predict(features)


def execute_live_world_signals(
    payload: LiveSignalsQueryInput,
    *,
    engine: Engine | None = None,
) -> LiveSignalsSnapshot:
    """Read cached Live World Mode signals & source freshness watermarks via readonly_user."""
    active_engine = engine or get_readonly_engine()
    snapshot = get_live_signals_snapshot(active_engine, source=payload.source)
    if len(snapshot.signals) > payload.limit:
        return snapshot.model_copy(
            update={
                "signals": snapshot.signals[: payload.limit],
                "active_count": len(snapshot.signals[: payload.limit]),
            }
        )
    return snapshot


def _determine_approval_and_recommendation(
    cost_delta: float,
    prob_delta: float,
    alt_carrier_name: str,
    alt_mode: str,
) -> tuple[str, str]:
    risk_reduction = -prob_delta
    risk_reduction_pp = risk_reduction * 100.0
    if risk_reduction <= 0.01:
        return (
            "not_recommended",
            f"Switching to {alt_carrier_name} ({alt_mode}) does not materially reduce delay risk "
            f"(delta {prob_delta * 100.0:+.1f} pp) with cost change {cost_delta:+,.2f} USD.",
        )

    if cost_delta <= 5000.0 and risk_reduction >= 0.20:
        return (
            "auto_approved",
            f"Auto-approved per Expedite SOP: switching to {alt_carrier_name} ({alt_mode}) "
            f"cuts delay risk by {risk_reduction_pp:.1f} pp for {cost_delta:+,.2f} USD.",
        )
    if cost_delta <= 15000.0:
        return (
            "regional_ops_manager",
            f"Requires Regional Operations Manager approval: switching to {alt_carrier_name} "
            f"({alt_mode}) reduces delay risk by {risk_reduction_pp:.1f} pp "
            f"at {cost_delta:+,.2f} USD.",
        )
    return (
        "vp_supply_chain",
        f"Requires VP of Supply Chain approval: switching to {alt_carrier_name} ({alt_mode}) "
        f"reduces delay risk by {risk_reduction_pp:.1f} pp at {cost_delta:+,.2f} USD; "
        "consider a partial split-lot expedite.",
    )


def execute_scenario_simulation(
    payload: SimulateScenarioInput,
    *,
    engine: Engine | None = None,
    predictor: DelayPredictor | None = None,
) -> SimulationResult:
    """Compare baseline shipment cost/delay risk against an alternative carrier or mode."""
    active_engine = engine or get_readonly_engine()
    active_predictor = predictor or get_predictor(auto_train=True)

    shipment_sql = text(
        """
        SELECT
            sh.shipment_id,
            sh.order_date,
            sh.weight_kg,
            sh.shipping_cost_usd,
            sh.distance_km,
            sh.weather_risk_index,
            sh.port_congestion_index,
            sup.name AS supplier_name,
            sup.reliability_score AS supplier_reliability_score,
            sup.avg_lead_time_days AS supplier_avg_lead_time_days,
            sup.tier AS supplier_tier,
            car.carrier_id AS carrier_id,
            car.name AS carrier_name,
            car.mode AS carrier_mode,
            car.base_cost_per_kg AS carrier_base_cost_per_kg,
            car.on_time_rate AS carrier_on_time_rate,
            wh.name AS warehouse_name,
            wh.capacity_utilization_pct AS warehouse_capacity_utilization_pct
        FROM shipments sh
        JOIN suppliers sup ON sh.supplier_id = sup.supplier_id
        JOIN carriers car ON sh.carrier_id = car.carrier_id
        JOIN warehouses wh ON sh.warehouse_id = wh.warehouse_id
        WHERE sh.shipment_id = :shipment_id
        """
    )

    with active_engine.connect() as conn:
        row = conn.execute(shipment_sql, {"shipment_id": payload.shipment_id}).mappings().first()
        if row is None:
            raise ValueError(f"Shipment '{payload.shipment_id}' not found.")

        if payload.new_carrier_id:
            alt_row = (
                conn.execute(
                    text("SELECT * FROM carriers WHERE carrier_id = :cid"),
                    {"cid": payload.new_carrier_id},
                )
                .mappings()
                .first()
            )
            if alt_row is None:
                raise ValueError(f"Carrier '{payload.new_carrier_id}' not found.")
        else:
            alt_row = (
                conn.execute(
                    text(
                        """
                        SELECT * FROM carriers
                        WHERE mode = :mode
                        ORDER BY on_time_rate DESC, base_cost_per_kg ASC
                        LIMIT 1
                        """
                    ),
                    {"mode": payload.new_mode},
                )
                .mappings()
                .first()
            )
            if alt_row is None:
                raise ValueError(f"No carrier found for transport mode '{payload.new_mode}'.")

    raw_order_date = row["order_date"]
    if isinstance(raw_order_date, str):
        order_month = int(raw_order_date.split("-")[1])
    else:
        order_month = int(raw_order_date.month)

    baseline_features = ShipmentFeatures(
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
    baseline_pred = active_predictor.predict(baseline_features)

    alt_mode = str(alt_row["mode"])
    alt_cost = estimate_shipping_cost(
        weight_kg=float(row["weight_kg"]),
        distance_km=float(row["distance_km"]),
        base_cost_per_kg=float(alt_row["base_cost_per_kg"]),
        mode=alt_mode,
    )

    alt_features = baseline_features.model_copy(
        update={
            "shipping_cost_usd": alt_cost,
            "carrier_mode": alt_mode,
            "carrier_base_cost_per_kg": float(alt_row["base_cost_per_kg"]),
            "carrier_on_time_rate": float(alt_row["on_time_rate"]),
        }
    )
    alt_pred = active_predictor.predict(alt_features)

    cost_delta = round(alt_cost - float(row["shipping_cost_usd"]), 2)
    prob_delta = round(alt_pred.delay_probability - baseline_pred.delay_probability, 4)
    approval, recommendation = _determine_approval_and_recommendation(
        cost_delta,
        prob_delta,
        str(alt_row["name"]),
        alt_mode,
    )

    return SimulationResult(
        shipment_id=str(row["shipment_id"]),
        supplier_name=str(row["supplier_name"]),
        warehouse_name=str(row["warehouse_name"]),
        weight_kg=float(row["weight_kg"]),
        distance_km=float(row["distance_km"]),
        baseline=ScenarioSnapshot(
            carrier_id=str(row["carrier_id"]),
            carrier_name=str(row["carrier_name"]),
            mode=row["carrier_mode"],
            shipping_cost_usd=round(float(row["shipping_cost_usd"]), 2),
            delay_probability=baseline_pred.delay_probability,
            risk_tier=baseline_pred.risk_tier,
            top_shap_factors=baseline_pred.top_shap_factors,
        ),
        alternative=ScenarioSnapshot(
            carrier_id=str(alt_row["carrier_id"]),
            carrier_name=str(alt_row["name"]),
            mode=alt_row["mode"],
            shipping_cost_usd=round(alt_cost, 2),
            delay_probability=alt_pred.delay_probability,
            risk_tier=alt_pred.risk_tier,
            top_shap_factors=alt_pred.top_shap_factors,
        ),
        cost_delta_usd=cost_delta,
        delay_probability_delta=prob_delta,
        approval_level=approval,
        recommendation=recommendation,
    )
