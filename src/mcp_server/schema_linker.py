"""Dynamic schema linking for Text-to-SQL context selection."""

from __future__ import annotations

import re
from dataclasses import dataclass

_TOKEN_RE = re.compile(r"[a-z0-9_]+")


@dataclass(frozen=True)
class TableSchemaSpec:
    """Compact schema descriptor for dynamic table/column selection."""

    name: str
    ddl: str
    keywords: frozenset[str]


SCHEMA_CATALOG: tuple[TableSchemaSpec, ...] = (
    TableSchemaSpec(
        name="shipments",
        ddl=(
            "shipments(shipment_id, supplier_id, carrier_id, warehouse_id, order_date, "
            "promised_delivery_date, actual_delivery_date, weight_kg, shipping_cost_usd, "
            "distance_km, weather_risk_index, port_congestion_index, is_delayed)"
        ),
        keywords=frozenset(
            {
                "shipment",
                "shipments",
                "delay",
                "delayed",
                "late",
                "cost",
                "spend",
                "weight",
                "distance",
                "weather",
                "congestion",
                "port",
                "order",
                "delivery",
                "shp",
            }
        ),
    ),
    TableSchemaSpec(
        name="suppliers",
        ddl="suppliers(supplier_id, name, country, reliability_score, avg_lead_time_days, tier)",
        keywords=frozenset(
            {
                "supplier",
                "suppliers",
                "vendor",
                "country",
                "origin",
                "reliability",
                "lead",
                "tier",
                "shenzhen",
                "volta",
                "monterrey",
                "pacific",
                "polymers",
            }
        ),
    ),
    TableSchemaSpec(
        name="carriers",
        ddl="carriers(carrier_id, name, mode, base_cost_per_kg, on_time_rate)",
        keywords=frozenset(
            {
                "carrier",
                "carriers",
                "mode",
                "air",
                "sea",
                "road",
                "rail",
                "freight",
                "on_time",
                "maersk",
                "skybridge",
                "aeroswift",
                "nordrail",
            }
        ),
    ),
    TableSchemaSpec(
        name="warehouses",
        ddl="warehouses(warehouse_id, name, region, capacity_utilization_pct)",
        keywords=frozenset(
            {
                "warehouse",
                "warehouses",
                "hub",
                "hubs",
                "capacity",
                "utilization",
                "overflow",
                "region",
                "rotterdam",
                "hamburg",
                "los",
                "angeles",
                "savannah",
                "singapore",
                "tokyo",
            }
        ),
    ),
    TableSchemaSpec(
        name="live_world_signals",
        ddl=(
            "live_world_signals(signal_id, source, hazard_type, title, severity, "
            "lat, lon, blast_radius_km, affected_chokepoint_id, observed_at, "
            "expires_at, source_url, raw_metrics)"
        ),
        keywords=frozenset(
            {
                "live",
                "world",
                "signal",
                "signals",
                "gdacs",
                "cyclone",
                "typhoon",
                "flood",
                "earthquake",
                "storm",
                "wave",
                "marine",
                "gdelt",
                "strike",
                "chokepoint",
                "suez",
                "panama",
                "mandeb",
                "portwatch",
                "hazard",
            }
        ),
    ),
)


def select_relevant_schema(query: str, *, max_tables: int = 3) -> list[TableSchemaSpec]:
    """Select the most relevant tables for a natural-language SQL query."""
    tokens = set(_TOKEN_RE.findall(query.lower()))
    scored: list[tuple[int, int, TableSchemaSpec]] = []
    for idx, spec in enumerate(SCHEMA_CATALOG):
        overlap = len(tokens & spec.keywords)
        scored.append((overlap, -idx, spec))

    scored.sort(reverse=True)
    selected = [spec for score, _, spec in scored if score > 0][:max_tables]
    if not selected:
        return list(SCHEMA_CATALOG[:max_tables])
    return selected


def format_linked_schema_prompt(query: str, *, max_tables: int = 3) -> str:
    """Render compact linked DDL context for only the tables relevant to ``query``."""
    selected = select_relevant_schema(query, max_tables=max_tables)
    lines = ["Relevant read-only tables:"]
    for spec in selected:
        lines.append(f"- {spec.ddl}")
    return "\n".join(lines)
