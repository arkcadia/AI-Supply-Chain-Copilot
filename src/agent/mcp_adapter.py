"""MCP client adapters bridging FastMCP tools into LangGraph via langchain-mcp-adapters."""

from __future__ import annotations

import json
from typing import Literal

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field
from sqlalchemy.engine import Engine

from src.core.config import Settings, get_settings
from src.core.logging import get_logger
from src.mcp_server.optimizer import OptimizePortfolioInput, optimize_reroute_portfolio
from src.mcp_server.schema_linker import format_linked_schema_prompt
from src.mcp_server.schemas import (
    DocSearchInput,
    LiveSignalsQueryInput,
    SimulateScenarioInput,
    SQLQueryInput,
)
from src.mcp_server.sql_guardrail import SQLGuardrailError
from src.mcp_server.tools import (
    execute_delay_prediction,
    execute_doc_search,
    execute_live_world_signals,
    execute_readonly_sql,
    execute_scenario_simulation,
)
from src.ml.features import ShipmentFeatures
from src.ml.predict import DelayPredictor
from src.rag.embeddings import EmbeddingProvider
from src.signals.schemas import SignalSource

logger = get_logger(__name__)


class PredictDelayToolInput(BaseModel):
    """LLM-friendly tool schema for predict_shipment_delay with realistic domain defaults."""

    weight_kg: float = Field(default=1000.0, description="Shipment weight in kg.")
    carrier_mode: Literal["Air", "Sea", "Road", "Rail"] = Field(
        default="Sea", description="Freight transport mode."
    )
    weather_risk_index: float = Field(
        default=0.35, ge=0.0, le=1.0, description="Weather disruption risk [0, 1]."
    )
    port_congestion_index: float = Field(
        default=0.45, ge=0.0, le=1.0, description="Destination port congestion [0, 1]."
    )
    supplier_reliability_score: float = Field(
        default=0.85, ge=0.0, le=1.0, description="Supplier reliability score [0, 1]."
    )
    supplier_tier: Literal["Tier-1", "Tier-2", "Tier-3"] = Field(
        default="Tier-1", description="Supplier tier."
    )
    shipping_cost_usd: float = Field(default=2500.0, description="Estimated freight cost (USD).")
    distance_km: float = Field(default=6000.0, description="Route distance in km.")
    supplier_avg_lead_time_days: float = Field(
        default=10.0, description="Supplier average lead time in days."
    )
    carrier_base_cost_per_kg: float = Field(
        default=1.5, description="Carrier base freight rate per kg (USD)."
    )
    carrier_on_time_rate: float = Field(
        default=0.82, ge=0.0, le=1.0, description="Carrier historical on-time rate [0, 1]."
    )
    warehouse_capacity_utilization_pct: float = Field(
        default=80.0, ge=0.0, le=100.0, description="Destination warehouse utilization (%)."
    )
    order_month: int = Field(default=6, description="Order calendar month (1-12).")


def build_local_tools(
    *,
    readonly_engine: Engine | None = None,
    predictor: DelayPredictor | None = None,
    embedder: EmbeddingProvider | None = None,
    default_limit: int = 50,
) -> list[BaseTool]:
    """Create in-process LangChain StructuredTools backed by the exact same MCP tool logic."""

    def _query_sql(sql: str) -> str:
        try:
            res = execute_readonly_sql(
                SQLQueryInput(sql=sql),
                engine=readonly_engine,
                default_limit=default_limit,
            )
            return json.dumps(res.model_dump())
        except SQLGuardrailError:
            raise
        except Exception as exc:
            hint = format_linked_schema_prompt(sql, max_tables=4)
            raise RuntimeError(
                f"{exc}\nSchema hint — fix column/JOIN names and retry:\n{hint}"
            ) from exc

    def _search_docs(query: str, top_k: int = 4) -> str:
        res = execute_doc_search(
            DocSearchInput(query=query, top_k=top_k),
            engine=readonly_engine,
            embedder=embedder,
        )
        return json.dumps(res.model_dump())

    def _predict_delay(
        weight_kg: float = 1000.0,
        shipping_cost_usd: float = 2500.0,
        distance_km: float = 6000.0,
        weather_risk_index: float = 0.35,
        port_congestion_index: float = 0.45,
        supplier_reliability_score: float = 0.85,
        supplier_avg_lead_time_days: float = 10.0,
        carrier_mode: Literal["Air", "Sea", "Road", "Rail"] = "Sea",
        carrier_base_cost_per_kg: float = 1.5,
        carrier_on_time_rate: float = 0.82,
        warehouse_capacity_utilization_pct: float = 80.0,
        supplier_tier: Literal["Tier-1", "Tier-2", "Tier-3"] = "Tier-1",
        order_month: int = 6,
    ) -> str:
        mode_defaults = {"Air": 6.8, "Sea": 0.8, "Road": 1.85, "Rail": 1.4}
        safe_weight = weight_kg if weight_kg > 0 else 1000.0
        safe_dist = distance_km if distance_km > 0 else 6000.0
        safe_rate = (
            carrier_base_cost_per_kg
            if carrier_base_cost_per_kg > 0
            else mode_defaults.get(carrier_mode, 1.5)
        )
        safe_cost = (
            shipping_cost_usd
            if shipping_cost_usd > 0
            else round(max(150.0, safe_weight * safe_rate), 2)
        )
        safe_lead = supplier_avg_lead_time_days if supplier_avg_lead_time_days > 0 else 10.0
        safe_month = order_month if 1 <= order_month <= 12 else 6
        features = ShipmentFeatures(
            weight_kg=safe_weight,
            shipping_cost_usd=safe_cost,
            distance_km=safe_dist,
            weather_risk_index=weather_risk_index,
            port_congestion_index=port_congestion_index,
            supplier_reliability_score=supplier_reliability_score,
            supplier_avg_lead_time_days=safe_lead,
            supplier_tier=supplier_tier,
            carrier_mode=carrier_mode,
            carrier_base_cost_per_kg=safe_rate,
            carrier_on_time_rate=carrier_on_time_rate,
            warehouse_capacity_utilization_pct=warehouse_capacity_utilization_pct,
            order_month=safe_month,
        )
        res = execute_delay_prediction(features, predictor=predictor)
        return json.dumps(res.model_dump())

    def _simulate(
        shipment_id: str,
        new_carrier_id: str | None = None,
        new_mode: Literal["Air", "Sea", "Road", "Rail"] | None = None,
    ) -> str:
        clean_carrier = (
            None
            if new_carrier_id is None
            or str(new_carrier_id).strip().lower() in {"", "null", "none"}
            else str(new_carrier_id).strip()
        )
        clean_mode = (
            None
            if new_mode is None or str(new_mode).strip().lower() in {"", "null", "none"}
            else new_mode
        )
        payload = SimulateScenarioInput(
            shipment_id=shipment_id,
            new_carrier_id=clean_carrier,
            new_mode=clean_mode,
        )
        res = execute_scenario_simulation(
            payload,
            engine=readonly_engine,
            predictor=predictor,
        )
        return json.dumps(res.model_dump())

    def _optimize_portfolio(
        shipment_ids: list[str],
        max_budget_usd: float = 25000.0,
        sla_penalty_per_delayed_shipment_usd: float = 4500.0,
        max_hub_utilization_pct: float = 90.0,
        carrier_capacity_limits: dict[str, int] | None = None,
        candidate_modes: list[Literal["Air", "Sea", "Road", "Rail"]] | None = None,
    ) -> str:
        payload = OptimizePortfolioInput(
            shipment_ids=shipment_ids,
            max_budget_usd=max_budget_usd,
            sla_penalty_per_delayed_shipment_usd=sla_penalty_per_delayed_shipment_usd,
            max_hub_utilization_pct=max_hub_utilization_pct,
            carrier_capacity_limits=carrier_capacity_limits,
            candidate_modes=candidate_modes or ["Air", "Sea", "Road", "Rail"],
        )
        res = optimize_reroute_portfolio(
            payload,
            engine=readonly_engine,
            predictor=predictor,
        )
        return json.dumps(res.model_dump())

    def _get_live_signals(
        source: SignalSource | None = None,
        limit: int = 25,
    ) -> str:
        payload = LiveSignalsQueryInput(source=source, limit=limit)
        res = execute_live_world_signals(payload, engine=readonly_engine)
        return json.dumps(res.model_dump(mode="json"))

    return [
        StructuredTool.from_function(
            func=_query_sql,
            name="query_supply_chain_sql",
            description=(
                "Execute a read-only PostgreSQL SELECT query against suppliers, carriers, "
                "warehouses, shipments, live_world_signals, or document_chunks. "
                "Auto-enforces LIMIT 50."
            ),
            args_schema=SQLQueryInput,
        ),
        StructuredTool.from_function(
            func=_search_docs,
            name="search_supply_chain_docs",
            description=(
                "Semantic search over supplier SLA contracts, carrier Incoterms SOPs, "
                "and port/weather disruption playbooks. Returns excerpts and citations."
            ),
            args_schema=DocSearchInput,
        ),
        StructuredTool.from_function(
            func=_predict_delay,
            name="predict_shipment_delay",
            description=(
                "Predict shipment delay probability and top-5 SHAP risk drivers via XGBoost."
            ),
            args_schema=PredictDelayToolInput,
        ),
        StructuredTool.from_function(
            func=_simulate,
            name="simulate_scenario",
            description=(
                "Simulate switching a shipment's carrier or transport mode to compare "
                "cost delta, delay probability delta, SHAP factors, and SOP approval tier."
            ),
            args_schema=SimulateScenarioInput,
        ),
        StructuredTool.from_function(
            func=_optimize_portfolio,
            name="optimize_reroute_portfolio",
            description=(
                "Constrained MILP (HiGHS) portfolio optimizer: jointly reallocate multiple "
                "critical shipments under budget, carrier capacity, and hub overflow limits."
            ),
            args_schema=OptimizePortfolioInput,
        ),
        StructuredTool.from_function(
            func=_get_live_signals,
            name="get_live_world_signals",
            description=(
                "Retrieve active real-world disruption signals from GDACS, Open-Meteo Marine, "
                "GDELT port-strike feeds, and IMF PortWatch maritime chokepoints."
            ),
            args_schema=LiveSignalsQueryInput,
        ),
    ]


async def load_mcp_tools(
    settings: Settings | None = None,
    *,
    allow_local_fallback: bool = True,
) -> list[BaseTool]:
    """Load tools from the FastMCP server via langchain-mcp-adapters (SSE/stdio)."""
    cfg = settings or get_settings()
    try:
        from langchain_mcp_adapters.client import MultiServerMCPClient

        connection: dict[str, object]
        if cfg.mcp_transport == "stdio":
            connection = {
                "transport": "stdio",
                "command": "python",
                "args": ["-m", "src.mcp_server.server"],
            }
        else:
            connection = {
                "transport": "sse",
                "url": cfg.mcp_server_url,
            }

        client = MultiServerMCPClient({"supply_chain": connection})
        tools = await client.get_tools()
        if tools:
            return tools
    except Exception as exc:
        if not allow_local_fallback:
            raise
        logger.warning(
            "MCP server unreachable at %s (%s); falling back to in-process guardrailed tools.",
            cfg.mcp_server_url,
            exc,
        )

    return build_local_tools(default_limit=cfg.sql_default_limit)
