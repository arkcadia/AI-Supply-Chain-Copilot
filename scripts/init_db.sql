-- =============================================================================
-- AI Supply Chain Copilot — PostgreSQL 16 + pgvector Schema & Role Isolation
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS vector;

-- 1. Suppliers
CREATE TABLE IF NOT EXISTS suppliers (
    supplier_id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    country TEXT NOT NULL,
    reliability_score DOUBLE PRECISION NOT NULL CHECK (reliability_score >= 0.0 AND reliability_score <= 1.0),
    avg_lead_time_days DOUBLE PRECISION NOT NULL CHECK (avg_lead_time_days > 0.0),
    tier TEXT NOT NULL CHECK (tier IN ('Tier-1', 'Tier-2', 'Tier-3'))
);

-- 2. Carriers
CREATE TABLE IF NOT EXISTS carriers (
    carrier_id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    mode TEXT NOT NULL CHECK (mode IN ('Air', 'Sea', 'Road', 'Rail')),
    base_cost_per_kg DOUBLE PRECISION NOT NULL CHECK (base_cost_per_kg > 0.0),
    on_time_rate DOUBLE PRECISION NOT NULL CHECK (on_time_rate >= 0.0 AND on_time_rate <= 1.0)
);

-- 3. Warehouses
CREATE TABLE IF NOT EXISTS warehouses (
    warehouse_id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    region TEXT NOT NULL,
    capacity_utilization_pct DOUBLE PRECISION NOT NULL CHECK (capacity_utilization_pct >= 0.0 AND capacity_utilization_pct <= 100.0)
);

-- 4. Shipments
CREATE TABLE IF NOT EXISTS shipments (
    shipment_id TEXT PRIMARY KEY,
    supplier_id TEXT NOT NULL REFERENCES suppliers(supplier_id),
    carrier_id TEXT NOT NULL REFERENCES carriers(carrier_id),
    warehouse_id TEXT NOT NULL REFERENCES warehouses(warehouse_id),
    order_date DATE NOT NULL,
    promised_delivery_date DATE NOT NULL,
    actual_delivery_date DATE NOT NULL,
    weight_kg DOUBLE PRECISION NOT NULL CHECK (weight_kg > 0.0),
    shipping_cost_usd DOUBLE PRECISION NOT NULL CHECK (shipping_cost_usd > 0.0),
    distance_km DOUBLE PRECISION NOT NULL CHECK (distance_km > 0.0),
    weather_risk_index DOUBLE PRECISION NOT NULL CHECK (weather_risk_index >= 0.0 AND weather_risk_index <= 1.0),
    port_congestion_index DOUBLE PRECISION NOT NULL CHECK (port_congestion_index >= 0.0 AND port_congestion_index <= 1.0),
    is_delayed BOOLEAN NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_shipments_supplier ON shipments(supplier_id);
CREATE INDEX IF NOT EXISTS idx_shipments_carrier ON shipments(carrier_id);
CREATE INDEX IF NOT EXISTS idx_shipments_warehouse ON shipments(warehouse_id);
CREATE INDEX IF NOT EXISTS idx_shipments_is_delayed ON shipments(is_delayed);
CREATE INDEX IF NOT EXISTS idx_shipments_order_date ON shipments(order_date);

-- 5. RAG Document Chunks (384-dim all-MiniLM-L6-v2 embeddings + tsvector hybrid search + versioning)
CREATE TABLE IF NOT EXISTS document_chunks (
    id SERIAL PRIMARY KEY,
    source_file TEXT NOT NULL,
    title TEXT NOT NULL,
    chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
    content TEXT NOT NULL,
    effective_date TEXT NOT NULL DEFAULT '2025-01-01',
    superseded_by TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    content_tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', title || ' ' || content)) STORED,
    embedding vector(384) NOT NULL,
    UNIQUE (source_file, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_document_chunks_source ON document_chunks(source_file);
CREATE INDEX IF NOT EXISTS idx_document_chunks_active ON document_chunks(is_active);
CREATE INDEX IF NOT EXISTS idx_document_chunks_tsv ON document_chunks USING gin (content_tsv);
CREATE INDEX IF NOT EXISTS idx_document_chunks_embedding_hnsw
    ON document_chunks USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

-- 6. Reroute Action Proposals & Human-in-the-Loop Approval Ledger
CREATE TABLE IF NOT EXISTS reroute_proposals (
    proposal_id TEXT PRIMARY KEY,
    shipment_id TEXT NOT NULL REFERENCES shipments(shipment_id),
    supplier_name TEXT NOT NULL,
    warehouse_name TEXT NOT NULL,
    baseline_carrier_id TEXT NOT NULL,
    baseline_carrier_name TEXT NOT NULL,
    baseline_mode TEXT NOT NULL,
    target_carrier_id TEXT NOT NULL REFERENCES carriers(carrier_id),
    target_carrier_name TEXT NOT NULL,
    target_mode TEXT NOT NULL,
    baseline_delay_probability DOUBLE PRECISION NOT NULL,
    projected_delay_probability DOUBLE PRECISION NOT NULL,
    delay_probability_delta DOUBLE PRECISION NOT NULL,
    baseline_cost_usd DOUBLE PRECISION NOT NULL,
    projected_cost_usd DOUBLE PRECISION NOT NULL,
    cost_delta_usd DOUBLE PRECISION NOT NULL,
    approval_level TEXT NOT NULL,
    recommendation TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    requested_by TEXT NOT NULL DEFAULT 'Control Tower Operator',
    decided_by TEXT,
    decision_note TEXT,
    created_at TEXT NOT NULL,
    decided_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_reroute_proposals_status ON reroute_proposals(status);
CREATE INDEX IF NOT EXISTS idx_reroute_proposals_shipment ON reroute_proposals(shipment_id);

-- 7. Live World Mode Global Signals (GDACS, Open-Meteo, GDELT, IMF PortWatch)
CREATE TABLE IF NOT EXISTS live_world_signals (
    signal_id TEXT PRIMARY KEY,
    source TEXT NOT NULL CHECK (source IN ('gdacs', 'open_meteo', 'gdelt', 'portwatch')),
    hazard_type TEXT NOT NULL CHECK (
        hazard_type IN (
            'cyclone',
            'flood',
            'earthquake',
            'marine_storm',
            'port_strike',
            'chokepoint_drop'
        )
    ),
    title TEXT NOT NULL,
    severity DOUBLE PRECISION NOT NULL CHECK (severity >= 0.0 AND severity <= 1.0),
    lat DOUBLE PRECISION NOT NULL CHECK (lat >= -90.0 AND lat <= 90.0),
    lon DOUBLE PRECISION NOT NULL CHECK (lon >= -180.0 AND lon <= 180.0),
    blast_radius_km DOUBLE PRECISION NOT NULL CHECK (
        blast_radius_km > 0.0 AND blast_radius_km <= 2500.0
    ),
    affected_chokepoint_id TEXT,
    observed_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    source_url TEXT NOT NULL,
    raw_metrics TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_live_signals_source ON live_world_signals(source);
CREATE INDEX IF NOT EXISTS idx_live_signals_expires ON live_world_signals(expires_at);
CREATE INDEX IF NOT EXISTS idx_live_signals_chokepoint ON live_world_signals(affected_chokepoint_id);

-- 8. Signal Ingestion Run Watermarks (Freshness & Graceful Degradation Telemetry)
CREATE TABLE IF NOT EXISTS signal_ingestion_runs (
    id SERIAL PRIMARY KEY,
    source TEXT NOT NULL CHECK (source IN ('gdacs', 'open_meteo', 'gdelt', 'portwatch')),
    last_success_at TEXT,
    last_attempt_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ok', 'degraded', 'error')),
    records_ingested INTEGER NOT NULL DEFAULT 0,
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_signal_runs_source ON signal_ingestion_runs(source);

-- =============================================================================
-- Dedicated Read-Only SQL Role (Layer 2 Guardrail for Text-to-SQL MCP Tool)
-- =============================================================================
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'readonly_user') THEN
        CREATE ROLE readonly_user LOGIN PASSWORD 'readonly_dev_pass';
    END IF;
END
$$;

REVOKE ALL ON SCHEMA public FROM readonly_user;
GRANT USAGE ON SCHEMA public TO readonly_user;

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM readonly_user;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO readonly_user;

ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT ON TABLES TO readonly_user;

ALTER ROLE readonly_user SET default_transaction_read_only = on;
ALTER ROLE readonly_user SET statement_timeout = '5000ms';
