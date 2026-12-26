"""SQLAlchemy table definitions aligned with scripts/init_db.sql.

Supports PostgreSQL + pgvector natively and SQLite JSON fallback for lightweight local tests.
"""

import json

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.engine import Engine
from sqlalchemy.types import TypeDecorator


class EmbeddingVector(TypeDecorator):
    """Stores 384-dim vectors as pgvector on PostgreSQL and JSON text on SQLite."""

    impl = Text
    cache_ok = True

    def __init__(self, dim: int = 384) -> None:
        super().__init__()
        self.dim = dim

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(Vector(self.dim))
        return dialect.type_descriptor(Text())

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if dialect.name == "postgresql":
            return [float(x) for x in value]
        return json.dumps([float(x) for x in value])

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, str):
            return [float(x) for x in json.loads(value)]
        return [float(x) for x in value]


metadata = MetaData()

suppliers_table = Table(
    "suppliers",
    metadata,
    Column("supplier_id", String, primary_key=True),
    Column("name", String, nullable=False, unique=True),
    Column("country", String, nullable=False),
    Column("reliability_score", Float, nullable=False),
    Column("avg_lead_time_days", Float, nullable=False),
    Column("tier", String, nullable=False),
    CheckConstraint("reliability_score >= 0.0 AND reliability_score <= 1.0", name="ck_sup_rel"),
    CheckConstraint("avg_lead_time_days > 0.0", name="ck_sup_lead"),
    CheckConstraint("tier IN ('Tier-1', 'Tier-2', 'Tier-3')", name="ck_sup_tier"),
)

carriers_table = Table(
    "carriers",
    metadata,
    Column("carrier_id", String, primary_key=True),
    Column("name", String, nullable=False, unique=True),
    Column("mode", String, nullable=False),
    Column("base_cost_per_kg", Float, nullable=False),
    Column("on_time_rate", Float, nullable=False),
    CheckConstraint("mode IN ('Air', 'Sea', 'Road', 'Rail')", name="ck_car_mode"),
    CheckConstraint("base_cost_per_kg > 0.0", name="ck_car_cost"),
    CheckConstraint("on_time_rate >= 0.0 AND on_time_rate <= 1.0", name="ck_car_ot"),
)

warehouses_table = Table(
    "warehouses",
    metadata,
    Column("warehouse_id", String, primary_key=True),
    Column("name", String, nullable=False, unique=True),
    Column("region", String, nullable=False),
    Column("capacity_utilization_pct", Float, nullable=False),
    CheckConstraint(
        "capacity_utilization_pct >= 0.0 AND capacity_utilization_pct <= 100.0",
        name="ck_wh_util",
    ),
)

shipments_table = Table(
    "shipments",
    metadata,
    Column("shipment_id", String, primary_key=True),
    Column("supplier_id", String, ForeignKey("suppliers.supplier_id"), nullable=False),
    Column("carrier_id", String, ForeignKey("carriers.carrier_id"), nullable=False),
    Column("warehouse_id", String, ForeignKey("warehouses.warehouse_id"), nullable=False),
    Column("order_date", Date, nullable=False),
    Column("promised_delivery_date", Date, nullable=False),
    Column("actual_delivery_date", Date, nullable=False),
    Column("weight_kg", Float, nullable=False),
    Column("shipping_cost_usd", Float, nullable=False),
    Column("distance_km", Float, nullable=False),
    Column("weather_risk_index", Float, nullable=False),
    Column("port_congestion_index", Float, nullable=False),
    Column("is_delayed", Boolean, nullable=False),
    CheckConstraint("weight_kg > 0.0", name="ck_shp_weight"),
    CheckConstraint("shipping_cost_usd > 0.0", name="ck_shp_cost"),
    CheckConstraint("distance_km > 0.0", name="ck_shp_dist"),
    CheckConstraint("weather_risk_index >= 0.0 AND weather_risk_index <= 1.0", name="ck_shp_wx"),
    CheckConstraint(
        "port_congestion_index >= 0.0 AND port_congestion_index <= 1.0",
        name="ck_shp_port",
    ),
)

document_chunks_table = Table(
    "document_chunks",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("source_file", String, nullable=False),
    Column("title", String, nullable=False),
    Column("chunk_index", Integer, nullable=False),
    Column("content", Text, nullable=False),
    Column("effective_date", String, nullable=False, default="2025-01-01"),
    Column("superseded_by", String, nullable=True),
    Column("is_active", Boolean, nullable=False, default=True),
    Column("embedding", EmbeddingVector(384), nullable=False),
    UniqueConstraint("source_file", "chunk_index", name="uq_doc_chunk"),
)

reroute_proposals_table = Table(
    "reroute_proposals",
    metadata,
    Column("proposal_id", String, primary_key=True),
    Column("shipment_id", String, ForeignKey("shipments.shipment_id"), nullable=False),
    Column("supplier_name", String, nullable=False),
    Column("warehouse_name", String, nullable=False),
    Column("baseline_carrier_id", String, nullable=False),
    Column("baseline_carrier_name", String, nullable=False),
    Column("baseline_mode", String, nullable=False),
    Column("target_carrier_id", String, ForeignKey("carriers.carrier_id"), nullable=False),
    Column("target_carrier_name", String, nullable=False),
    Column("target_mode", String, nullable=False),
    Column("baseline_delay_probability", Float, nullable=False),
    Column("projected_delay_probability", Float, nullable=False),
    Column("delay_probability_delta", Float, nullable=False),
    Column("baseline_cost_usd", Float, nullable=False),
    Column("projected_cost_usd", Float, nullable=False),
    Column("cost_delta_usd", Float, nullable=False),
    Column("approval_level", String, nullable=False),
    Column("recommendation", Text, nullable=False),
    Column("status", String, nullable=False, default="pending"),
    Column("requested_by", String, nullable=False, default="Control Tower Operator"),
    Column("decided_by", String, nullable=True),
    Column("decision_note", Text, nullable=True),
    Column("created_at", String, nullable=False),
    Column("decided_at", String, nullable=True),
    CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="ck_prop_status"),
)

live_world_signals_table = Table(
    "live_world_signals",
    metadata,
    Column("signal_id", String, primary_key=True),
    Column("source", String, nullable=False),
    Column("hazard_type", String, nullable=False),
    Column("title", String, nullable=False),
    Column("severity", Float, nullable=False),
    Column("lat", Float, nullable=False),
    Column("lon", Float, nullable=False),
    Column("blast_radius_km", Float, nullable=False),
    Column("affected_chokepoint_id", String, nullable=True),
    Column("observed_at", String, nullable=False),
    Column("expires_at", String, nullable=False),
    Column("source_url", Text, nullable=False),
    Column("raw_metrics", Text, nullable=False, default="{}"),
    CheckConstraint(
        "source IN ('gdacs', 'open_meteo', 'gdelt', 'portwatch')",
        name="ck_live_sig_source",
    ),
    CheckConstraint(
        "hazard_type IN ('cyclone', 'flood', 'earthquake', 'marine_storm', "
        "'port_strike', 'chokepoint_drop')",
        name="ck_live_sig_hazard",
    ),
    CheckConstraint("severity >= 0.0 AND severity <= 1.0", name="ck_live_sig_sev"),
    CheckConstraint("lat >= -90.0 AND lat <= 90.0", name="ck_live_sig_lat"),
    CheckConstraint("lon >= -180.0 AND lon <= 180.0", name="ck_live_sig_lon"),
    CheckConstraint(
        "blast_radius_km > 0.0 AND blast_radius_km <= 2500.0",
        name="ck_live_sig_radius",
    ),
)

signal_ingestion_runs_table = Table(
    "signal_ingestion_runs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("source", String, nullable=False),
    Column("last_success_at", String, nullable=True),
    Column("last_attempt_at", String, nullable=False),
    Column("status", String, nullable=False),
    Column("records_ingested", Integer, nullable=False, default=0),
    Column("error_message", Text, nullable=True),
    CheckConstraint(
        "source IN ('gdacs', 'open_meteo', 'gdelt', 'portwatch')",
        name="ck_sig_run_source",
    ),
    CheckConstraint("status IN ('ok', 'degraded', 'error')", name="ck_sig_run_status"),
)


def init_schema(engine: Engine) -> None:
    """Create pgvector extension (on Postgres) and ensure all schema tables exist."""
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    metadata.create_all(engine)
