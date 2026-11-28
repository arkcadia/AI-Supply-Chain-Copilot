"""Thin Streamlit Portfolio UI for AI Supply Chain Copilot.

Strictly communicates with the FastAPI gateway over HTTP (zero direct DB, ML, or LLM imports).
"""

from __future__ import annotations

import os
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ui.api_client import APIError, CopilotAPIClient

SAMPLE_PROMPTS: list[str] = [
    "Which top 3 suppliers have the most delayed shipments?",
    "What is the late delivery penalty clause in Shenzhen Volta Components' SLA?",
    "Simulate switching shipment SHP-00055 from Sea to Air freight.",
    "What actions apply when Los Angeles Gateway DC hits port congestion Red Alert?",
]


def _render_shap_chart(factors: list[dict[str, Any]], title: str) -> go.Figure:
    """Create a horizontal diverging Plotly bar chart for top SHAP risk drivers."""
    ordered = list(reversed(factors))
    features = [item["feature"] for item in ordered]
    values = [float(item["shap_value"]) for item in ordered]
    colors = ["#dc2626" if v >= 0 else "#059669" for v in values]

    fig = go.Figure(
        go.Bar(
            x=values,
            y=features,
            orientation="h",
            marker_color=colors,
            text=[f"{v:+.3f}" for v in values],
            textposition="outside",
        )
    )
    fig.update_layout(
        title=title,
        xaxis_title="SHAP Log-Odds Impact (+ increases delay risk, - reduces risk)",
        yaxis_title="",
        height=320,
        margin={"l": 20, "r": 40, "t": 40, "b": 40},
        template="plotly_white",
    )
    return fig


def _render_chat_tab(client: CopilotAPIClient) -> None:
    st.subheader("Copilot Chat (LangGraph + FastMCP + pgvector RAG)")
    st.caption(
        "Ask analytics questions (Read-Only SQL), contract/SOP questions (pgvector RAG), "
        "delay risk scores (XGBoost + SHAP), or What-If rerouting scenarios."
    )

    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []

    cols = st.columns(2)
    selected_prompt: str | None = None
    for idx, sample in enumerate(SAMPLE_PROMPTS):
        if cols[idx % 2].button(sample, key=f"sample_prompt_{idx}", use_container_width=True):
            selected_prompt = sample

    for turn in st.session_state.chat_history:
        with st.chat_message(turn["role"]):
            st.markdown(turn["content"])
            meta = turn.get("meta")
            if meta:
                _render_chat_metadata(meta)

    user_input = st.chat_input("Ask the AI Supply Chain Copilot...") or selected_prompt
    if user_input:
        st.session_state.chat_history.append({"role": "user", "content": user_input})
        with st.chat_message("user"):
            st.markdown(user_input)

        with st.chat_message("assistant"), st.spinner("Running LangGraph + MCP tools..."):
            try:
                reply = client.chat(user_input)
                st.markdown(reply["answer"])
                _render_chat_metadata(reply)
                st.session_state.chat_history.append(
                    {"role": "assistant", "content": reply["answer"], "meta": reply}
                )
            except APIError as exc:
                st.error(str(exc))


def _render_chat_metadata(meta: dict[str, Any]) -> None:
    tools = meta.get("tools_invoked") or []
    citations = meta.get("citations") or []
    sql_executed = meta.get("sql_executed")
    latency_ms = meta.get("latency_ms", 0.0)

    c1, c2, c3 = st.columns(3)
    c1.caption(f"**Tools:** {', '.join(tools) if tools else 'None'}")
    c2.caption(f"**Citations:** {', '.join(citations) if citations else 'None'}")
    c3.caption(f"**Latency:** {latency_ms:.1f} ms")

    if sql_executed:
        with st.expander("Executed SQL (Two-Layer Read-Only Guardrail)", expanded=False):
            st.code(sql_executed, language="sql")

    trace = meta.get("tool_trace") or []
    if trace:
        with st.expander("MCP Tool Execution Trace", expanded=False):
            st.dataframe(pd.DataFrame(trace), use_container_width=True, hide_index=True)


def _render_shap_inspector_tab(client: CopilotAPIClient, shipments: list[dict[str, Any]]) -> None:
    st.subheader("Delay Risk & SHAP Inspector (XGBoost + TreeSHAP)")

    input_mode = st.radio(
        "Feature Input Source",
        options=["Select Shipment from Database", "Custom Feature Sliders"],
        horizontal=True,
    )

    features: dict[str, Any]
    if input_mode == "Select Shipment from Database" and shipments:
        labels = {
            f"{s['shipment_id']} — {s['supplier_name']} ({s['carrier_mode']}, "
            f"port={s['port_congestion_index']})": s
            for s in shipments
        }
        chosen_label = st.selectbox("Select Shipment", list(labels.keys()))
        s = labels[chosen_label]
        order_month = int(str(s["order_date"]).split("-")[1])
        features = {
            "weight_kg": float(s["weight_kg"]),
            "shipping_cost_usd": float(s["shipping_cost_usd"]),
            "distance_km": float(s["distance_km"]),
            "weather_risk_index": float(s["weather_risk_index"]),
            "port_congestion_index": float(s["port_congestion_index"]),
            "supplier_reliability_score": float(s["supplier_reliability_score"]),
            "supplier_avg_lead_time_days": float(s["supplier_avg_lead_time_days"]),
            "supplier_tier": s["supplier_tier"],
            "carrier_mode": s["carrier_mode"],
            "carrier_base_cost_per_kg": float(s["carrier_base_cost_per_kg"]),
            "carrier_on_time_rate": float(s["carrier_on_time_rate"]),
            "warehouse_capacity_utilization_pct": float(s["warehouse_capacity_utilization_pct"]),
            "order_month": order_month,
        }
        st.caption(
            f"Warehouse: **{s['warehouse_name']}** | Carrier: **{s['carrier_name']}** | "
            f"Observed Delayed: **{s['is_delayed']}**"
        )
    else:
        if input_mode == "Select Shipment from Database" and not shipments:
            st.info("Database shipments unavailable via API; showing custom feature sliders.")
        c1, c2, c3 = st.columns(3)
        carrier_mode = c1.selectbox("Carrier Mode", ["Sea", "Air", "Rail", "Road"])
        supplier_tier = c2.selectbox("Supplier Tier", ["Tier-1", "Tier-2", "Tier-3"])
        order_month = c3.slider("Order Month", 1, 12, 11)

        c4, c5, c6 = st.columns(3)
        port_cong = c4.slider("Port Congestion Index", 0.0, 1.0, 0.85, 0.01)
        weather_risk = c5.slider("Weather Risk Index", 0.0, 1.0, 0.72, 0.01)
        wh_util = c6.slider("Warehouse Utilization (%)", 20.0, 100.0, 91.0, 0.5)

        c7, c8, c9 = st.columns(3)
        sup_rel = c7.slider("Supplier Reliability", 0.40, 1.0, 0.74, 0.01)
        car_ot = c8.slider("Carrier On-Time Rate", 0.50, 1.0, 0.74, 0.01)
        sup_lead = c9.number_input("Supplier Avg Lead Time (days)", 1.0, 60.0, 14.0, 0.5)

        c10, c11, c12 = st.columns(3)
        weight_kg = c10.number_input("Weight (kg)", 25.0, 20000.0, 1800.0, 50.0)
        distance_km = c11.number_input("Distance (km)", 200.0, 20000.0, 11200.0, 100.0)
        shipping_cost = c12.number_input("Shipping Cost (USD)", 50.0, 100000.0, 2950.0, 50.0)

        base_rate_map = {"Air": 6.40, "Sea": 0.85, "Road": 1.95, "Rail": 1.35}
        features = {
            "weight_kg": float(weight_kg),
            "shipping_cost_usd": float(shipping_cost),
            "distance_km": float(distance_km),
            "weather_risk_index": float(weather_risk),
            "port_congestion_index": float(port_cong),
            "supplier_reliability_score": float(sup_rel),
            "supplier_avg_lead_time_days": float(sup_lead),
            "supplier_tier": supplier_tier,
            "carrier_mode": carrier_mode,
            "carrier_base_cost_per_kg": base_rate_map[carrier_mode],
            "carrier_on_time_rate": float(car_ot),
            "warehouse_capacity_utilization_pct": float(wh_util),
            "order_month": int(order_month),
        }

    if st.button("Predict Delay Risk & Explain (SHAP)", type="primary"):
        try:
            pred = client.predict(features)
            k1, k2, k3 = st.columns(3)
            k1.metric("Delay Probability", f"{pred['delay_probability']:.1%}")
            k2.metric("Risk Tier", str(pred["risk_tier"]).upper())
            k3.metric("Model Version", str(pred["model_version"]))

            factors = pred["top_shap_factors"]
            st.plotly_chart(
                _render_shap_chart(factors, "Top-5 SHAP Delay Risk Drivers"),
                use_container_width=True,
            )
            st.dataframe(pd.DataFrame(factors), use_container_width=True, hide_index=True)
        except APIError as exc:
            st.error(str(exc))


def _render_whatif_tab(
    client: CopilotAPIClient,
    shipments: list[dict[str, Any]],
    carriers: list[dict[str, Any]],
) -> None:
    st.subheader("What-If Scenario Simulator (Carrier & Mode Rerouting)")
    st.caption(
        "Compare baseline shipment cost and XGBoost delay risk against an alternative carrier "
        "or transport mode, automatically mapped to Expedite SOP approval tiers."
    )

    c1, c2 = st.columns(2)
    if shipments:
        shipment_options = [
            f"{s['shipment_id']} ({s['carrier_mode']} | {s['supplier_name']} | "
            f"port={s['port_congestion_index']})"
            for s in shipments
        ]
        chosen = c1.selectbox("Baseline Shipment", shipment_options)
        shipment_id = chosen.split(" ")[0]
    else:
        shipment_id = c1.text_input("Shipment ID", value="SHP-00055")

    switch_by = c2.radio("Target Selection", ["By Transport Mode", "By Specific Carrier"])
    new_mode: str | None = None
    new_carrier_id: str | None = None
    if switch_by == "By Transport Mode" or not carriers:
        new_mode = st.selectbox("Alternative Transport Mode", ["Air", "Rail", "Road", "Sea"])
    else:
        car_map = {
            f"{c['carrier_id']} — {c['name']} ({c['mode']}, on-time={c['on_time_rate']:.0%}, "
            f"${c['base_cost_per_kg']:.2f}/kg)": c["carrier_id"]
            for c in carriers
        }
        selected_car = st.selectbox("Alternative Carrier", list(car_map.keys()))
        new_carrier_id = car_map[selected_car]

    if st.button("Run What-If Simulation", type="primary"):
        try:
            sim = client.simulate(
                shipment_id=shipment_id,
                new_carrier_id=new_carrier_id,
                new_mode=new_mode,
            )
            base = sim["baseline"]
            alt = sim["alternative"]

            st.info(
                f"**Approval Tier:** `{sim['approval_level']}` — {sim['recommendation']}"
            )

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Baseline Risk", f"{base['delay_probability']:.1%}", base["mode"])
            m2.metric(
                "Alternative Risk",
                f"{alt['delay_probability']:.1%}",
                f"{sim['delay_probability_delta']:+.1%}",
                delta_color="inverse",
            )
            m3.metric("Baseline Cost", f"${base['shipping_cost_usd']:,.2f}")
            m4.metric(
                "Alternative Cost",
                f"${alt['shipping_cost_usd']:,.2f}",
                f"{sim['cost_delta_usd']:+,.2f} USD",
                delta_color="inverse",
            )

            fig = go.Figure(
                data=[
                    go.Bar(
                        name=f"Baseline ({base['carrier_name']})",
                        x=["Delay Probability (%)"],
                        y=[base["delay_probability"] * 100.0],
                        marker_color="#64748b",
                    ),
                    go.Bar(
                        name=f"Alternative ({alt['carrier_name']})",
                        x=["Delay Probability (%)"],
                        y=[alt["delay_probability"] * 100.0],
                        marker_color="#0284c7",
                    ),
                ]
            )
            fig.update_layout(
                barmode="group",
                yaxis_title="Delay Probability (%)",
                height=300,
                template="plotly_white",
            )
            st.plotly_chart(fig, use_container_width=True)

            sc1, sc2 = st.columns(2)
            sc1.markdown(f"**Baseline Top SHAP ({base['mode']})**")
            sc1.dataframe(
                pd.DataFrame(base["top_shap_factors"]),
                use_container_width=True,
                hide_index=True,
            )
            sc2.markdown(f"**Alternative Top SHAP ({alt['mode']})**")
            sc2.dataframe(
                pd.DataFrame(alt["top_shap_factors"]),
                use_container_width=True,
                hide_index=True,
            )
        except APIError as exc:
            st.error(str(exc))


def main() -> None:
    """Streamlit application entrypoint."""
    st.set_page_config(
        page_title="AI Supply Chain Copilot",
        page_icon="📦",
        layout="wide",
    )

    default_api = os.getenv("API_BASE_URL", "http://localhost:8000")
    with st.sidebar:
        st.title("AI Supply Chain Copilot")
        st.caption("Local-first ML + FastMCP + LangGraph + pgvector")
        api_url = st.text_input("FastAPI Gateway URL", value=default_api)
        client = CopilotAPIClient(base_url=api_url)

        try:
            health = client.health(check_db=True)
            st.success(
                f"API Online | LLM: `{health['llm_provider']}/{health['llm_model']}` | "
                f"DB: `{'connected' if health['database_connected'] else 'offline'}`"
            )
        except APIError as exc:
            st.warning(f"API offline: {exc}")

        try:
            info = client.model_info()
            auc = info.get("metrics", {}).get("roc_auc")
            if auc is not None:
                st.metric("XGBoost Test ROC-AUC", f"{auc:.4f}")
        except APIError:
            pass

    shipments: list[dict[str, Any]] = []
    carriers: list[dict[str, Any]] = []
    try:
        shipments = client.list_shipments(limit=50)
        carriers = client.list_carriers()
    except APIError:
        pass

    st.title("AI Supply Chain Copilot")
    tab_chat, tab_shap, tab_whatif = st.tabs(
        [
            "Copilot Chat",
            "Delay Risk & SHAP Inspector",
            "What-If Scenario Simulator",
        ]
    )

    with tab_chat:
        _render_chat_tab(client)
    with tab_shap:
        _render_shap_inspector_tab(client, shipments)
    with tab_whatif:
        _render_whatif_tab(client, shipments, carriers)


if __name__ == "__main__":
    main()
