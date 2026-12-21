# Architecture & Engineering Decisions

This document details the architectural boundaries, security controls, RAG/ML specifications, API/MCP contracts, and public-demo threat model for **AI Supply Chain Copilot**.

---

## 1. Service Boundaries & Thin-Client Enforcement

Both frontends — the primary **React 19 Operations Control Tower** (`frontend/`) and the legacy/secondary **Streamlit UI** (`ui/`) — operate strictly as thin HTTP clients communicating exclusively with the FastAPI gateway (`src/api/`).

- **Why:** Centralizing Pydantic validation, CORS, rate limiting, ML inference, and database access behind FastAPI keeps business logic testable and prevents UI layers from leaking DB sessions or model artifacts.
- **Automated AST Enforcement (`tests/test_ui_and_docs.py`):**
  - Verifies no file under `ui/*.py` imports `sqlalchemy`, `xgboost`, `shap`, `mlflow`, `langgraph`, `langchain`, `sentence_transformers`, `sqlglot`, `src.*`, or `data.*`.
  - Verifies internal `src/` layering: `src/core` never imports higher layers; `src/ml` and `src/rag` never import `mcp_server`, `agent`, or `api`; `src/mcp_server` never imports `agent` or `api`; `src/agent` never imports `api`.

```mermaid
flowchart LR
    subgraph Clients["Thin Clients (HTTP / SSE only)"]
        React["React 19 Control Tower\n(:3000 Docker / :5173 dev / Vercel)"]
        Streamlit["Streamlit UI [Legacy]\n(:8501)"]
    end

    subgraph Gateway["FastAPI Gateway (:8000 / Render Free)"]
        RL["Sliding-Window Rate Limiter\n(429 + Retry-After on writes)"]
        Predict["XGBoost + TreeSHAP\n+ Live PSI Drift (/model/health)"]
        Overlay["In-Memory Disruption Overlay\n(4 shock presets)"]
        Ledger["Approval Ledger\n(atomic WHERE status='pending')"]
        Agent["LangGraph StateGraph\n(Ollama / OpenAI / Demo Mode)"]
    end

    subgraph MCP["FastMCP Trust Boundary (:8001 SSE / in-process fallback)"]
        SQLGuard["Layer 1: sqlglot AST Guardrail\n(SELECT-only, allowlist, LIMIT<=500)"]
        Tools["4 Typed Tools\nquery_sql | search_docs | predict | simulate"]
    end

    subgraph Data["Data & Tracking Layer"]
        RO[("PostgreSQL 16 (Docker) / 17 (Supabase)\nLayer 2: readonly_user\ndefault_transaction_read_only=on\nstatement_timeout=5000ms")]
        RW[("PostgreSQL RW / SQLite local\nreroute_proposals + pgvector HNSW")]
        MLflow["MLflow Tracking (:5000)"]
    end

    React --> Gateway
    Streamlit --> Gateway
    RL --> Ledger
    RL --> Overlay
    Ledger --> RW
    Predict --> MLflow
    Agent --> Tools
    Tools --> SQLGuard --> RO
    Tools --> RW
    Tools --> Predict
```

---

## 2. Defense-in-Depth Read-Only Text-to-SQL

Allowing an LLM to generate arbitrary SQL against an operational database requires layered enforcement so no single bypass can mutate data or degrade availability:

1. **Layer 1 — AST Guardrail (`src/mcp_server/sql_guardrail.py`):**
   - Parses every query with `sqlglot` (`read="postgres"`) instead of brittle regexes.
   - Rejects multi-statement queries, non-`SELECT` top-level statements, nested write/DDL sub-expressions (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `GRANT`, `COPY`, `SELECT INTO`), unsafe functions (`pg_sleep`, `dblink`, `pg_read_file`), and any table outside the domain allowlist (`suppliers`, `carriers`, `warehouses`, `shipments`).
   - Injects a default `LIMIT 50` when omitted and caps explicit limits at `500`.
2. **Layer 2 — Database Role Isolation (`scripts/init_db.sql`, `src/core/db.py`):**
   - Text-to-SQL executes exclusively over `get_readonly_engine()`, bound to PostgreSQL's `readonly_user` role (`SELECT`-only grants, `default_transaction_read_only = on`, `statement_timeout = '5000ms'`).
   - On local SQLite (`make dev` and unit tests), the engine attaches a SQLAlchemy `connect` listener executing `PRAGMA query_only = ON`.

---

## 3. Concrete RAG & ML Specifications

### RAG Pipeline (`src/rag/`, `scripts/init_db.sql`)
| Parameter | Value | Source |
| :--- | :--- | :--- |
| **Primary Embedding Model** | `sentence-transformers/all-MiniLM-L6-v2` (384-dim, L2-normalized, CPU) | `src/rag/embeddings.py`, `src/core/config.py` |
| **Offline / Demo Fallback** | `DeterministicHashEmbedder` (384-dim token unigram + bigram Blake2b hashing, enabled via `USE_HASH_EMBEDDER=true`) | `src/rag/embeddings.py`, `Dockerfile.demo` |
| **Chunking Strategy** | Markdown `##` section-aware splitting with parent `# Title` prepended to every chunk | `src/rag/chunker.py` |
| **Chunk Size / Overlap** | `max_chars = 650`, `overlap_chars = 100` | `src/rag/chunker.py` |
| **Vector Index (PostgreSQL)** | `pgvector` HNSW index (`USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)`) | `scripts/init_db.sql` |
| **Distance Metric** | Cosine distance (`<=>`, converted to similarity `1 - distance`), with exact NumPy cosine fallback on SQLite | `src/rag/retriever.py` |
| **Database Versions** | **PostgreSQL 16** (`pgvector/pgvector:pg16` in local Docker Compose) and **PostgreSQL 17** (Supabase Free cloud demo); SQLite fallback for `make dev` / unit tests | `docker-compose.yml`, `scripts/init_db.sql` |

### Tabular ML, Explainability & Non-Destructive Drift Monitoring (`src/ml/`, `src/api/disruption_state.py`)
- **Leakage-free features (`src/ml/features.py`):** Engineered features combine carrier mode, port congestion, weather risk, supplier reliability/lead time, and warehouse utilization without leaking post-delivery outcomes.
- **Per-prediction explainability (`src/ml/predict.py`):** Every `/api/v1/predict` and `/api/v1/simulate` call computes exact `TreeSHAP` log-odds contributions so operators see *why* a shipment is flagged (`+1.24 Port congestion`, `+1.21 Sea × port congestion`).
- **Non-destructive Disruption Replay (`src/api/disruption_state.py`):** Applying a shock scenario (`east_asia_typhoon`, `us_west_port_strike`, `red_sea_reroute`, `peak_season_surge`) overlays perturbations in memory over `GET /api/v1/shipments`, `GET /api/v1/warehouses`, and `GET /api/v1/model/health` without mutating the seeded database.
- **Live Feature Drift (`GET /api/v1/model/health`):** Computes 10-bin Population Stability Index (PSI) and mean shifts comparing baseline database distributions against live (or shocked) telemetry (`< 0.10` nominal, `0.10–0.25` watch, `>= 0.25` drift detected / retrain trigger).
- **Synthetic DGP & Leakage Audit (`data/generator.py`, `src/ml/evaluate.py`):** Labels are sampled as `Bernoulli(sigmoid(logit))` over port congestion, `sea * port_congestion`, weather risk (seasonal winter/monsoon bump), supplier reliability, carrier on-time rate, warehouse utilization, corridor distance (with `N(1.0, 0.08)` noise), log-normal weight, and air-mode offset; shipping cost adds `N(1.0, 0.06)` market variance. `promised_delivery_date` and `actual_delivery_date` are generated strictly after `is_delayed` and excluded from `FEATURE_COLUMNS`. Running `uv run python -m scripts.evaluate_ml_and_drift` verifies Majority, LogisticRegression, and XGBoost across both stratified 80/20 and temporal 80/20 (`order_date >= 2025-07-12`) splits with Brier + 10-bin ECE calibration diagnostics, and shows why localized single-hub shocks (`us_west_port_strike`, global `max_psi=0.0744`, Brier `0.0816 -> 0.1218`) warrant slice-level drift monitoring alongside global PSI (`peak_season_surge`, `max_psi=2.6115`).

---

## 4. Human-in-the-Loop Action Writeback & Public Demo Threat Model

When an operator clicks **Stage Reroute** in the Entity Inspector:

1. The client sends only `shipment_id` and target mode/carrier (`POST /api/v1/proposals`).
2. The backend re-executes `execute_scenario_simulation` deterministically on the server so clients cannot spoof cost deltas, risk deltas, or SOP approval tiers (`auto_approved`, `regional_ops_manager`, `vp_supply_chain`).
3. The persisted row enters the **Approval Ledger** (`reroute_proposals`) as `pending`. Approvers record `approved` or `rejected` with reviewer attribution, optional notes, and a UTC timestamp (`PATCH /api/v1/proposals/{id}`).

### Public Demo Write-Endpoint Hardening (`src/api/rate_limit.py`, `src/api/routes/proposals.py`)
- **Sliding-Window Rate Limiting:** All state-mutating endpoints (`POST /api/v1/proposals`, `PATCH /api/v1/proposals/{id}`, `POST /api/v1/disruptions/apply`, `POST /api/v1/disruptions/reset`) enforce a per-client-IP, per-route sliding window (default `30 req / 60s`, configurable via `WRITE_RATE_LIMIT_REQUESTS` and `WRITE_RATE_LIMIT_WINDOW_SECONDS`), returning `429 Too Many Requests` with a `Retry-After` header.
- **Atomic Optimistic Concurrency:** `PATCH /api/v1/proposals/{id}` performs a conditional `UPDATE reroute_proposals ... WHERE proposal_id = :id AND status = 'pending'` and checks `rowcount == 0`, guaranteeing only one concurrent reviewer can transition a proposal and all stale/concurrent writes receive `409 Conflict`.
- **Honest Threat Model:** The hosted public demo has no user authentication or per-tenant session isolation; rate limiting is process-local (in-memory) and resets on Render container recycle. In a production multi-tenant deployment, these endpoints would sit behind SSO/JWT auth, RBAC checks per `approval_level`, and a shared Redis rate limiter.

---

## 5. Offline Geospatial Corridor Map (`frontend/src/components/map/CorridorMap.tsx`)

Instead of requiring third-party map tiles or API keys, the Control Tower renders a self-contained SVG map using `d3-geo` (`NaturalEarth1` projection + `30°` graticule) and `world-atlas` TopoJSON:
- Country paths and graticule geometry are projected once at module load (`STATIC_GEO`) and memoized (`WorldBaseLayer`).
- Stroke widths, hit targets, marker radii, and label offsets scale inversely (`1 / transform.scale`) up to `3.6x` zoom.
- Clicking any warehouse hub node cross-filters both visible corridor arcs and the TanStack exception queue.

---

## 6. Complete API & FastMCP Surface

### FastAPI Gateway
| Endpoint | Method | Purpose |
| :--- | :--- | :--- |
| `/health` | `GET` | Liveness status, active LLM config, and optional DB probe (`?check_db=true`) |
| `/api/v1/predict` | `POST` | Score shipment delay probability and return top-5 TreeSHAP risk drivers |
| `/api/v1/model/info` | `GET` | Active model version, feature columns, and logged training metrics |
| `/api/v1/model/health` | `GET` | Live Population Stability Index (PSI) feature drift diagnostics and telemetry |
| `/api/v1/chat` | `POST` | Run the LangGraph copilot and return answer, SQL, citations, and tool trace |
| `/api/v1/chat/stream` | `POST` | Stream live LangGraph tool steps, SQL, citations, and answer chunks over SSE |
| `/api/v1/simulate` | `POST` | Compare baseline vs. alternative carrier/mode cost, delay risk, and SOP approval tier |
| `/api/v1/proposals` | `GET` / `POST` | List or create persisted reroute proposals (rate-limited write) |
| `/api/v1/proposals/{id}` | `PATCH` | Approve or reject a pending proposal with atomic `409 Conflict` guard (rate-limited) |
| `/api/v1/disruptions` | `GET` | List disruption scenario presets and active shock overlay state |
| `/api/v1/disruptions/apply` | `POST` | Activate a non-destructive disruption scenario overlay (rate-limited) |
| `/api/v1/disruptions/reset` | `POST` | Clear the active disruption overlay and restore baseline telemetry (rate-limited) |
| `/api/v1/shipments` | `GET` | Read-only shipment summaries with origin country & destination hub metadata |
| `/api/v1/carriers` | `GET` | Read-only carrier catalog for What-If simulation controls |
| `/api/v1/warehouses` | `GET` | Read-only warehouse capacity utilization, shipment counts, and congestion aggregates |

### FastMCP Tools
| Tool | Backed by | Description |
| :--- | :--- | :--- |
| `query_supply_chain_sql` | `sqlglot` + `readonly_user` | Runs sanitized read-only `SELECT` queries over the supply chain schema |
| `search_supply_chain_docs` | `pgvector` HNSW cosine search | Retrieves ranked SLA/SOP/playbook excerpts with exact source filenames |
| `predict_shipment_delay` | XGBoost + TreeSHAP | Predicts delay probability, risk tier, and top-5 SHAP factors |
| `simulate_scenario` | Cost model + XGBoost | Evaluates a carrier or transport-mode switch and assigns the SOP approval tier |
