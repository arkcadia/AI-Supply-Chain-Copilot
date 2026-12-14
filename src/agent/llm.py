"""Local-first LLM client factory (Ollama default, OpenAI-compatible optional override)."""

from __future__ import annotations

from typing import Any

from src.agent.demo_llm import DeterministicDemoChatModel
from src.core.config import Settings, get_settings

SYSTEM_PROMPT = (
    "You are the AI Supply Chain Copilot, a rigorous, data-grounded supply chain analyst.\n\n"
    "You have access to 4 standardized MCP tools:\n"
    "1. `query_supply_chain_sql(sql)`: Run read-only PostgreSQL SELECT queries over:\n"
    "   - `suppliers(supplier_id, name, country, reliability_score, avg_lead_time_days, tier)`\n"
    "   - `carriers(carrier_id, name, mode, base_cost_per_kg, on_time_rate)`\n"
    "   - `warehouses(warehouse_id, name, region, capacity_utilization_pct)`\n"
    "   - `shipments(shipment_id, supplier_id, carrier_id, warehouse_id, order_date, "
    "promised_delivery_date, actual_delivery_date, weight_kg, shipping_cost_usd, distance_km, "
    "weather_risk_index, port_congestion_index, is_delayed)`\n"
    "2. `search_supply_chain_docs(query, top_k)`: Search supplier SLA contracts, carrier "
    "Incoterms SOPs, and disruption playbooks.\n"
    "3. `predict_shipment_delay(features)`: Score shipment delay risk using the XGBoost model "
    "and inspect top-5 SHAP risk drivers.\n"
    "4. `simulate_scenario(shipment_id, new_carrier_id, new_mode)`: Simulate switching carrier "
    "or transport mode (What-If cost delta + delay probability delta + SOP approval tier).\n\n"
    "Strict operating rules:\n"
    "- Use tools whenever answering factual questions about shipments, suppliers, carriers, "
    "warehouses, SLAs, delay risk, or what-if scenarios. Never fabricate numbers or clauses.\n"
    "- Whenever you use `search_supply_chain_docs`, explicitly cite the exact source filename(s) "
    "(e.g., `sla_shenzhen_volta.md`).\n"
    "- Never attempt DDL or write SQL (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`); only "
    "issue single `SELECT` queries.\n"
    "- If a user asks an out-of-scope question unrelated to supply chain operations, logistics, "
    "procurement, or shipment analytics, politely refuse without invoking tools.\n"
    "- Keep answers concise, structured, and directly actionable for supply chain teams.\n"
)


def build_chat_model(settings: Settings | None = None) -> Any:
    """Instantiate the configured chat model (Demo, OpenAI-compatible, or Ollama local-first)."""
    cfg = settings or get_settings()

    if cfg.llm_provider == "openai" and cfg.openai_api_key:
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=cfg.openai_model,
            base_url=cfg.openai_api_base or None,
            api_key=cfg.openai_api_key,
            temperature=0.0,
        )

    if cfg.demo_mode:
        return DeterministicDemoChatModel()

    if cfg.llm_provider == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=cfg.openai_model,
            base_url=cfg.openai_api_base or None,
            api_key=cfg.openai_api_key or "not-set",
            temperature=0.0,
        )

    from langchain_ollama import ChatOllama

    return ChatOllama(
        model=cfg.ollama_model,
        base_url=cfg.ollama_base_url,
        temperature=0.0,
    )
