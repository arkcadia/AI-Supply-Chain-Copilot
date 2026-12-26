"""FastMCP server exposing 5 strictly validated, guardrailed supply chain tools."""

from __future__ import annotations

from typing import Any, Literal

from mcp.server.fastmcp import FastMCP
from sqlalchemy.engine import Engine

from src.core.config import Settings, get_settings
from src.core.logging import configure_logging, get_logger
from src.mcp_server.optimizer import OptimizePortfolioInput, optimize_reroute_portfolio
from src.mcp_server.schemas import (
    DocSearchInput,
    LiveSignalsQueryInput,
    SimulateScenarioInput,
    SQLQueryInput,
)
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


def create_mcp_server(
    *,
    settings: Settings | None = None,
    readonly_engine: Engine | None = None,
    predictor: DelayPredictor | None = None,
    embedder: EmbeddingProvider | None = None,
) -> FastMCP:
    """Construct the FastMCP server with the 5 standardized supply chain tools."""
    cfg = settings or get_settings()
    mcp = FastMCP(
        name="ai-supply-chain-copilot",
        instructions=(
            "Supply Chain Copilot MCP server providing two-layer read-only SQL analytics, "
            "hybrid pgvector+tsvector RRF SLA/SOP retrieval, XGBoost+SHAP delay risk prediction, "
            "What-If carrier/mode simulation, and HiGHS MILP constrained portfolio optimization."
        ),
        host=cfg.mcp_host,
        port=cfg.mcp_port,
    )

    @mcp.tool()
    def query_supply_chain_sql(sql: str) -> dict[str, Any]:
        """Execute a read-only PostgreSQL SELECT query over supply chain tables.

        Tables: suppliers, carriers, warehouses, shipments, document_chunks.
        Enforces sqlglot AST validation, automatic LIMIT 50, and PostgreSQL readonly_user.
        """
        validated = SQLQueryInput(sql=sql)
        result = execute_readonly_sql(
            validated,
            engine=readonly_engine,
            default_limit=cfg.sql_default_limit,
        )
        return result.model_dump()

    @mcp.tool()
    def search_supply_chain_docs(query: str, top_k: int = 4) -> dict[str, Any]:
        """Semantic search over supply chain SLA contracts, SOPs, and disruption playbooks.

        Returns ranked excerpts and exact Markdown source file citations.
        """
        validated = DocSearchInput(query=query, top_k=top_k)
        result = execute_doc_search(validated, engine=readonly_engine, embedder=embedder)
        return result.model_dump()

    @mcp.tool()
    def predict_shipment_delay(features: ShipmentFeatures) -> dict[str, Any]:
        """Predict shipment delay probability and top-5 SHAP risk drivers via XGBoost."""
        result = execute_delay_prediction(features, predictor=predictor)
        return result.model_dump()

    @mcp.tool()
    def simulate_scenario(
        shipment_id: str,
        new_carrier_id: str | None = None,
        new_mode: Literal["Air", "Sea", "Road", "Rail"] | None = None,
    ) -> dict[str, Any]:
        """Simulate switching a shipment's carrier or transport mode (What-If analysis).

        Returns deterministic freight cost delta, XGBoost delay risk delta, SHAP drivers,
        and SOP approval tier.
        """
        validated = SimulateScenarioInput(
            shipment_id=shipment_id,
            new_carrier_id=new_carrier_id,
            new_mode=new_mode,
        )
        result = execute_scenario_simulation(
            validated,
            engine=readonly_engine,
            predictor=predictor,
        )
        return result.model_dump()

    @mcp.tool(name="optimize_reroute_portfolio")
    def optimize_reroute_portfolio_tool(
        shipment_ids: list[str],
        max_budget_usd: float = 25000.0,
        sla_penalty_per_delayed_shipment_usd: float = 4500.0,
        max_hub_utilization_pct: float = 90.0,
        carrier_capacity_limits: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        """Solve a constrained MILP (HiGHS) to jointly reallocate multiple critical shipments.

        Optimizes total freight + expected SLA penalty under hard budget, carrier capacity,
        and warehouse hub utilization (90% Overflow) constraints.
        """
        validated = OptimizePortfolioInput(
            shipment_ids=shipment_ids,
            max_budget_usd=max_budget_usd,
            sla_penalty_per_delayed_shipment_usd=sla_penalty_per_delayed_shipment_usd,
            max_hub_utilization_pct=max_hub_utilization_pct,
            carrier_capacity_limits=carrier_capacity_limits,
        )
        result = optimize_reroute_portfolio(
            validated,
            engine=readonly_engine,
            predictor=predictor,
        )
        return result.model_dump()

    @mcp.tool()
    def get_live_world_signals(
        source: SignalSource | None = None,
        limit: int = 25,
    ) -> dict[str, Any]:
        """Fetch cached real-world global signals (GDACS, Open-Meteo, GDELT, IMF PortWatch).

        Reads strictly from live_world_signals via readonly_user (<10 ms, zero external HTTP).
        """
        validated = LiveSignalsQueryInput(source=source, limit=limit)
        result = execute_live_world_signals(validated, engine=readonly_engine)
        return result.model_dump(mode="json")

    return mcp


mcp_server = create_mcp_server()


def main() -> None:
    """CLI entrypoint for `python -m src.mcp_server.server`."""
    settings = get_settings()
    configure_logging(settings.log_level)
    logger.info(
        "Starting FastMCP server on %s:%s (transport=%s)",
        settings.mcp_host,
        settings.mcp_port,
        settings.mcp_transport,
    )
    mcp_server.run(transport=settings.mcp_transport)


if __name__ == "__main__":
    main()
