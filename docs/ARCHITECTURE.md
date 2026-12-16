# Architecture & Engineering Decisions

This document explains the core architectural boundaries, safety mechanisms, and trade-offs in **AI Supply Chain Copilot**.

---

## 1. Service Boundaries & Thin-Client Enforcement

Both frontends — the primary **React Operations Control Tower** (`frontend/`) and the lightweight **Streamlit UI** (`ui/`) — operate strictly as thin HTTP clients communicating exclusively with the FastAPI gateway (`src/api/`).

- **Why:** Centralizing validation, authentication/CORS, ML inference, and database access behind FastAPI keeps business logic testable and prevents UI layers from leaking database sessions or model artifacts.
- **Enforcement:** `tests/test_ui_and_docs.py` runs an AST import check over `ui/*.py` to guarantee no UI module directly imports `sqlalchemy`, `xgboost`, `shap`, `mlflow`, `langgraph`, `sqlglot`, or `src.*`.

```text
React Control Tower (:3000 / :5173)  ──┐
                                       ├──▶ FastAPI Gateway (:8000)
Streamlit UI (:8501)                 ──┘       │
                                               ├──▶ XGBoost + TreeSHAP + PSI Drift
                                               ├──▶ Reroute Action Ledger (RW DB)
                                               └──▶ LangGraph Agent ──▶ FastMCP (:8001)
                                                                           ├──▶ sqlglot + readonly_user (RO DB)
                                                                           └──▶ pgvector RAG Retriever
```

---

## 2. Defense-in-Depth Read-Only Text-to-SQL

Allowing an LLM to generate arbitrary SQL against an operational database requires layered enforcement so no single bypass can mutate data or degrade database availability.

1. **Layer 1 — AST Guardrail (`src/mcp_server/sql_guardrail.py`):**
   - Parses every query with `sqlglot` (PostgreSQL dialect) instead of brittle regexes.
   - Rejects multi-statement queries, non-`SELECT` top-level statements, nested write/DDL sub-expressions (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `GRANT`, `COPY`, `SELECT INTO`), dangerous functions (`pg_sleep`, `dblink`, `pg_read_file`), and any table outside the domain allowlist (`suppliers`, `carriers`, `warehouses`, `shipments`).
   - Injects a default `LIMIT 50` when omitted and caps explicit limits at `500`.
2. **Layer 2 — Database Role Isolation (`scripts/init_db.sql`, `src/core/db.py`):**
   - Text-to-SQL executes exclusively over `get_readonly_engine()`, bound to PostgreSQL's `readonly_user` role (`SELECT`-only grants, `default_transaction_read_only = on`, `statement_timeout = '5000ms'`).
   - On local SQLite (`make dev` and unit tests), the engine attaches a SQLAlchemy `connect` listener executing `PRAGMA query_only = ON`.

---

## 3. Tabular ML, Explainability & Non-Destructive Drift Monitoring

- **Leakage-free features (`src/ml/features.py`):** Engineered features combine carrier mode, port congestion, weather risk, supplier reliability/lead time, and warehouse utilization without leaking post-delivery outcomes.
- **Per-prediction explainability (`src/ml/predict.py`):** Every `/api/v1/predict` and `/api/v1/simulate` call computes exact `TreeSHAP` log-odds contributions so operators see *why* a shipment is flagged (`+1.24 Port congestion`, `+1.21 Sea × port congestion`) rather than an opaque score.
- **Non-destructive Disruption Replay (`src/api/disruption_state.py`):** Applying a shock scenario (`east_asia_typhoon`, `us_west_port_strike`, `red_sea_reroute`, `peak_season_surge`) overlays perturbations in memory over `GET /api/v1/shipments`, `GET /api/v1/warehouses`, and `GET /api/v1/model/health`. This guarantees the seeded database is never corrupted and resets cleanly in one click.
- **Live Feature Drift (`GET /api/v1/model/health`):** Computes 10-bin Population Stability Index (PSI) and mean shifts comparing baseline database distributions against live (or shocked) telemetry (`< 0.10` nominal, `0.10–0.25` watch, `>= 0.25` drift detected).

---

## 4. Human-in-the-Loop Action Writeback (`reroute_proposals`)

When an operator clicks **Stage Reroute** in the Object Inspector:

1. The client sends only `shipment_id` and target mode/carrier (`POST /api/v1/proposals`).
2. The backend re-executes `execute_scenario_simulation` deterministically on the server so clients cannot spoof cost deltas, risk deltas, or SOP approval tiers (`auto_approved`, `regional_ops_manager`, `vp_supply_chain`).
3. The persisted row enters the **Approval Ledger** (`reroute_proposals` table) as `pending`. Approvers record `approved` or `rejected` with reviewer attribution, optional notes, and a UTC timestamp (`PATCH /api/v1/proposals/{id}`), with `409 Conflict` enforcement preventing double-decisions.

---

## 5. Offline Geospatial Corridor Map (`frontend/src/components/map/CorridorMap.tsx`)

Instead of requiring third-party map tiles or API keys (Mapbox, Google Maps), the Control Tower renders a self-contained SVG map using `d3-geo` (`NaturalEarth1` projection + `30°` graticule) and `world-atlas` TopoJSON:

- **Performance:** Country paths and graticule geometry are projected once at module load (`STATIC_GEO`) and memoized (`WorldBaseLayer`), keeping pan/zoom and corridor selection smooth.
- **Zoom legibility:** Stroke widths, hit targets, marker radii, and label offsets scale inversely (`1 / transform.scale`) so labels stay crisp and non-overlapping at up to `3.6x` zoom.
- **Cross-filtering:** Clicking any warehouse hub node filters both visible corridor arcs and the TanStack exception table to inbound lanes for that hub.

---

## 6. Streaming Agent Provenance & Deterministic CI

- **SSE Streaming (`POST /api/v1/chat/stream`):** `SupplyChainCopilotAgent.astream_events` consumes LangGraph `stream_mode="updates"` and emits typed SSE frames (`status`, `tool_result`, `token`, `done`). Nginx disables proxy buffering (`proxy_buffering off`) on `/api/` so tool traces, read-only SQL, and RAG citations stream live in Docker deployments.
- **CI & Eval Parity (`.github/workflows/ci.yml`):**
  - `quality-and-evals` runs `ruff`, 53 `pytest` tests, an XGBoost training smoke check (`ROC-AUC > 0.78`), the 18-case golden evaluation benchmark (`--mode mock` with per-category breakdown and JSON artifact export), and `docker compose config`.
  - `frontend-ci` runs 19 Vitest unit/component tests, TypeScript checks, and the production Vite build.
  - `frontend-e2e` runs 6 Playwright Chromium browser tests covering hub cross-filtering, Custom Stress-Test sliders, persistent Approval Ledger sign-off, SSE AIP Assist streaming, Disruption Replay + PSI drift detection, and light/dark theming.
