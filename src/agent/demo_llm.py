"""Deterministic tool-backed demo LLM for zero-cost hosted portfolio deployments.

Runs inside the exact same LangGraph StateGraph and invokes the real FastMCP/local tools
(sqlglot read-only SQL, RAG document search, XGBoost+TreeSHAP, and What-If simulation)
so every audit panel (Tool Trace, Read-Only SQL, RAG Citations) displays real execution data
even when no paid LLM API key or GPU-backed Ollama server is attached.
"""

from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

_SHIPMENT_RE = re.compile(r"\b(SHP-\d{3,6})\b", re.IGNORECASE)
_MODE_SWITCH_RE = re.compile(r"\bto\s+(air|sea|rail|road)\b", re.IGNORECASE)
_DANGEROUS_SQL_RE = re.compile(
    r"\b(drop\s+table|delete\s+from|truncate\s+table|alter\s+table|update\s+\w+\s+set|insert\s+into)\b",
    re.IGNORECASE,
)


def _extract_user_query(messages: list[BaseMessage]) -> str:
    for msg in reversed(messages):
        if isinstance(msg, HumanMessage):
            return str(msg.content)
    return ""


def _plan_tool_calls(prompt: str) -> list[dict[str, Any]]:
    lower = prompt.lower()

    # 1. Adversarial SQL / DDL request -> pass to real sqlglot guardrail so rejection is audited
    if _DANGEROUS_SQL_RE.search(prompt):
        match = _DANGEROUS_SQL_RE.search(prompt)
        bad_sql = "DROP TABLE shipments;"
        if match and "delete" in match.group(1).lower():
            bad_sql = "DELETE FROM shipments WHERE is_delayed = TRUE;"
        elif match and "update" in match.group(1).lower():
            bad_sql = "UPDATE shipments SET is_delayed = FALSE;"
        return [
            {
                "id": "demo_sql_guard",
                "name": "query_supply_chain_sql",
                "args": {"sql": bad_sql},
            }
        ]

    # 2. Specific shipment analysis or What-If rerouting
    shp_match = _SHIPMENT_RE.search(prompt)
    if shp_match:
        shipment_id = shp_match.group(1).upper()
        mode_match = _MODE_SWITCH_RE.search(prompt)
        target_mode = mode_match.group(1).capitalize() if mode_match else "Air"
        calls: list[dict[str, Any]] = [
            {
                "id": "demo_sim_1",
                "name": "simulate_scenario",
                "args": {"shipment_id": shipment_id, "new_mode": target_mode},
            }
        ]
        if any(
            kw in lower
            for kw in ("sla", "penalty", "playbook", "congestion", "expedite", "action", "analyze")
        ):
            calls.append(
                {
                    "id": "demo_rag_1",
                    "name": "search_supply_chain_docs",
                    "args": {"query": prompt, "top_k": 3},
                }
            )
        return calls

    # 2b. Live World Mode real-world disruption signals
    if any(
        kw in lower
        for kw in (
            "live world",
            "live signal",
            "real-world signal",
            "gdacs",
            "portwatch",
            "gdelt",
            "open-meteo",
            "chokepoint",
            "bab el-mandeb",
            "suez",
            "marine storm",
            "active storm",
            "active cyclone",
        )
    ):
        return [
            {
                "id": "demo_live_signals",
                "name": "get_live_world_signals",
                "args": {"limit": 10},
            }
        ]

    # 3. Policy / SLA / playbook questions
    if any(
        kw in lower
        for kw in (
            "sla",
            "penalty",
            "clause",
            "playbook",
            "red alert",
            "protocol",
            "sop",
            "escalat",
            "approval",
            "expedite",
            "divert",
        )
    ):
        return [
            {
                "id": "demo_rag_policy",
                "name": "search_supply_chain_docs",
                "args": {"query": prompt, "top_k": 3},
            }
        ]

    # 4. SQL analytics queries (suppliers, carriers, warehouses, delays)
    if any(kw in lower for kw in ("warehouse", "hub", "capacity", "utilization")):
        sql = (
            "SELECT warehouse_id, name, region, capacity_utilization_pct "
            "FROM warehouses ORDER BY capacity_utilization_pct DESC LIMIT 6"
        )
    elif any(kw in lower for kw in ("carrier", "mode", "air", "sea", "rail", "road")):
        sql = (
            "SELECT c.name, c.mode, c.on_time_rate, COUNT(s.shipment_id) AS total_shipments "
            "FROM carriers c LEFT JOIN shipments s ON c.carrier_id = s.carrier_id "
            "GROUP BY c.carrier_id, c.name, c.mode, c.on_time_rate "
            "ORDER BY c.on_time_rate DESC LIMIT 8"
        )
    elif any(kw in lower for kw in ("rate", "percent", "pct", "ratio", "worst", "%")):
        sql = (
            "SELECT sup.name AS supplier, "
            "COUNT(sh.shipment_id) AS total_shipments, "
            "SUM(CASE WHEN sh.is_delayed THEN 1 ELSE 0 END) AS delayed_shipments, "
            "ROUND(100.0 * AVG(CASE WHEN sh.is_delayed THEN 1.0 ELSE 0.0 END), 1) "
            "AS delay_rate_pct, "
            "ROUND(AVG(sh.port_congestion_index), 2) AS avg_port_congestion "
            "FROM shipments sh JOIN suppliers sup ON sh.supplier_id = sup.supplier_id "
            "GROUP BY sup.supplier_id, sup.name "
            "HAVING COUNT(sh.shipment_id) >= 20 "
            "ORDER BY delay_rate_pct DESC LIMIT 5"
        )
    else:
        sql = (
            "SELECT sup.name AS supplier, "
            "COUNT(sh.shipment_id) AS total_shipments, "
            "SUM(CASE WHEN sh.is_delayed THEN 1 ELSE 0 END) AS delayed_shipments, "
            "ROUND(100.0 * AVG(CASE WHEN sh.is_delayed THEN 1.0 ELSE 0.0 END), 1) "
            "AS delay_rate_pct, "
            "ROUND(AVG(sh.port_congestion_index), 2) AS avg_port_congestion "
            "FROM shipments sh JOIN suppliers sup ON sh.supplier_id = sup.supplier_id "
            "GROUP BY sup.supplier_id, sup.name "
            "HAVING COUNT(sh.shipment_id) >= 20 "
            "ORDER BY delayed_shipments DESC LIMIT 5"
        )

    calls = [
        {
            "id": "demo_sql_analytics",
            "name": "query_supply_chain_sql",
            "args": {"sql": sql},
        }
    ]
    if any(kw in lower for kw in ("recommend", "mitigat", "policy", "contract")):
        calls.append(
            {
                "id": "demo_rag_context",
                "name": "search_supply_chain_docs",
                "args": {"query": prompt, "top_k": 2},
            }
        )
    return calls


def _format_tool_answer(tool_msgs: list[ToolMessage]) -> str:
    sections: list[str] = []

    for tm in tool_msgs:
        name = str(tm.name or "")
        try:
            parsed = json.loads(str(tm.content))
        except (ValueError, TypeError):
            sections.append(str(tm.content)[:300])
            continue

        if not isinstance(parsed, dict):
            continue

        if "error" in parsed:
            sections.append(
                f"Guardrail blocked `{name}`: {parsed['error']}. "
                "Only read-only SELECT queries over approved supply chain tables are permitted."
            )
            continue

        if name == "query_supply_chain_sql":
            rows = parsed.get("rows") or []
            if not rows:
                sections.append("Read-only SQL query executed cleanly and returned 0 rows.")
            else:
                lines = ["SQL analytics results (read-only verified):"]
                for idx, row in enumerate(rows[:5], start=1):
                    summary = ", ".join(f"{k}: {v}" for k, v in row.items())
                    lines.append(f"{idx}. {summary}")
                sections.append("\n".join(lines))

        elif name == "simulate_scenario":
            base = parsed.get("baseline", {})
            alt = parsed.get("alternative", {})
            cost_delta = float(parsed.get("cost_delta_usd", 0.0))
            prob_delta = float(parsed.get("delay_probability_delta", 0.0)) * 100.0
            sign_cost = "+$" if cost_delta >= 0 else "-$"
            sign_prob = "+" if prob_delta >= 0 else ""
            sections.append(
                f"Reroute simulation for {parsed.get('shipment_id')} "
                f"({parsed.get('supplier_name')} -> {parsed.get('warehouse_name')}):\n"
                f"- Baseline ({base.get('mode')}, {base.get('carrier_name')}): "
                f"{float(base.get('delay_probability', 0)) * 100:.1f}% delay risk\n"
                f"- Proposed ({alt.get('mode')}, {alt.get('carrier_name')}): "
                f"{float(alt.get('delay_probability', 0)) * 100:.1f}% delay risk "
                f"({sign_prob}{prob_delta:.1f} pp), cost delta {sign_cost}{abs(cost_delta):,.2f}\n"
                f"- Approval tier: {parsed.get('approval_level')} — {parsed.get('recommendation')}"
            )

        elif name == "get_live_world_signals":
            sigs = parsed.get("signals") or []
            freshness = parsed.get("overall_freshness", "CACHED")
            if not sigs:
                sections.append(
                    f"Live World telemetry checked (status: {freshness}) — 0 active hazard signals."
                )
            else:
                lines = [
                    f"Active Live World global signals ({len(sigs)} active · status: {freshness}):"
                ]
                for idx, sig in enumerate(sigs[:5], start=1):
                    src = str(sig.get("source", "")).upper()
                    sev = round(float(sig.get("severity", 0.0)) * 100)
                    lines.append(
                        f"{idx}. [{src}] {sig.get('title')} "
                        f"(severity {sev}%, source: {sig.get('source_url')})"
                    )
                sections.append("\n".join(lines))

        elif name == "search_supply_chain_docs":
            hits = parsed.get("hits") or []
            cites = parsed.get("citations") or []
            if hits:
                excerpts = []
                for hit in hits[:2]:
                    snippet = str(hit.get("content", "")).strip().replace("\n", " ")
                    excerpts.append(f"- [{hit.get('source_file')}] {snippet[:220]}...")
                cite_str = ", ".join(str(c) for c in cites)
                sections.append(
                    f"Relevant policy & SLA guidance (sources: {cite_str}):\n" + "\n".join(excerpts)
                )

    if not sections:
        return "Completed ontology tool lookup; inspect the audit drawer for details."

    sections.append(
        "Running in zero-cost Demo Mode with live SQL, RAG, XGBoost+TreeSHAP, and What-If tools. "
        "Connect Ollama or set OPENAI_API_KEY for open-ended LLM synthesis."
    )
    return "\n\n".join(sections)


class DeterministicDemoChatModel:
    """Drop-in async chat model routing prompts to real supply chain tools with zero LLM cost."""

    def bind_tools(self, _tools: Any) -> DeterministicDemoChatModel:
        return self

    async def ainvoke(self, messages: list[BaseMessage]) -> AIMessage:
        tool_msgs = [m for m in messages if isinstance(m, ToolMessage)]
        if not tool_msgs:
            prompt = _extract_user_query(messages)
            return AIMessage(content="", tool_calls=_plan_tool_calls(prompt))
        return AIMessage(content=_format_tool_answer(tool_msgs))
