"""MCP client adapters bridging FastMCP tools into LangGraph via langchain-mcp-adapters."""

from __future__ import annotations

import json
from typing import Literal

from langchain_core.tools import BaseTool, StructuredTool
from sqlalchemy.engine import Engine

from src.core.config import Settings, get_settings
from src.core.logging import get_logger
from src.mcp_server.optimizer import OptimizePortfolioInput, optimize_reroute_portfolio
from src.mcp_server.schemas import DocSearchInput, SimulateScenarioInput, SQLQueryInput
from src.mcp_server.tools import (
    execute_delay_prediction,
    execute_doc_search,
    execute_readonly_sql,
    execute_scenario_simulation,
)
from src.ml.features import ShipmentFeatures
from src.ml.predict import DelayPredictor
from src.rag.embeddings import EmbeddingProvider

logger = get_logger(__name__)


def build_local_tools(
    *,
    readonly_engine: Engine | None = None,
    predictor: DelayPredictor | None = None,
    embedder: EmbeddingProvider | None = None,
    default_limit: int = 50,
) -> list[BaseTool]:
    """Create in-process LangChain StructuredTools backed by the exact same MCP tool logic."""

    def _query_sql(sql: str) -> str:
        res = execute_readonly_sql(
            SQLQueryInput(sql=sql),
            engine=readonly_engine,
            default_limit=default_limit,
        )
        return json.dumps(res.model_dump())

    def _search_docs(query: str, top_k: int = 4) -> str:
        res = execute_doc_search(
            DocSearchInput(query=query, top_k=top_k),
            engine=readonly_engine,
            embedder=embedder,
        )
        return json.dumps(res.model_dump())

    def _predict_delay(
        weight_kg: float,
        shipping_cost_usd: float,
        distance_km: float,
        weather_risk_index: float,
        port_congestion_index: float,
        supplier_reliability_score: float,
        supplier_avg_lead_time_days: float,
        carrier_mode: Literal["Air", "Sea", "Road", "Rail"],
        carrier_base_cost_per_kg: float,
        carrier_on_time_rate: float,
        warehouse_capacity_utilization_pct: float,
        supplier_tier: Literal["Tier-1", "Tier-2", "Tier-3"] = "Tier-1",
        order_month: int = 6,
    ) -> str:
        features = ShipmentFeatures(
            weight_kg=weight_kg,
            shipping_cost_usd=shipping_cost_usd,
            distance_km=distance_km,
            weather_risk_index=weather_risk_index,
            port_congestion_index=port_congestion_index,
            supplier_reliability_score=supplier_reliability_score,
            supplier_avg_lead_time_days=supplier_avg_lead_time_days,
            supplier_tier=supplier_tier,
            carrier_mode=carrier_mode,
            carrier_base_cost_per_kg=carrier_base_cost_per_kg,
            carrier_on_time_rate=carrier_on_time_rate,
            warehouse_capacity_utilization_pct=warehouse_capacity_utilization_pct,
            order_month=order_month,
        )
        res = execute_delay_prediction(features, predictor=predictor)
        return json.dumps(res.model_dump())

    def _simulate(
        shipment_id: str,
        new_carrier_id: str | None = None,
        new_mode: Literal["Air", "Sea", "Road", "Rail"] | None = None,
    ) -> str:
        payload = SimulateScenarioInput(
            shipment_id=shipment_id,
            new_carrier_id=new_carrier_id,
            new_mode=new_mode,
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

    return [
        StructuredTool.from_function(
            func=_query_sql,
            name="query_supply_chain_sql",
            description=(
                "Execute a read-only PostgreSQL SELECT query against suppliers, carriers, "
                "warehouses, shipments, or document_chunks. Auto-enforces LIMIT 50."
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
            args_schema=ShipmentFeatures,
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
