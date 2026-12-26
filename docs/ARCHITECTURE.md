# Architecture & Engineering Decisions

This document details the architectural boundaries, security controls, Hybrid RAG & ML specifications, API/MCP contracts, and public-demo threat model for **AI Supply Chain Copilot**.

---

## 1. Service Boundaries & Thin-Client Enforcement

Both frontends — the primary **React 19 Operations Control Tower** (`frontend/`) and the legacy/secondary **Streamlit UI** (`ui/`) — operate strictly as thin HTTP clients communicating exclusively with the FastAPI gateway (`src/api/`).

- **Why:** Centralizing Pydantic validation, CORS, rate limiting, ML inference, and database access behind FastAPI keeps business logic testable and prevents UI layers from leaking DB sessions or model artifacts.
- **Automated AST Enforcement (`tests/test_ui_and_docs.py`):**
  - Verifies no file under `ui/*.py` imports `sqlalchemy`, `xgboost`, `shap`, `mlflow`, `langgraph`, `langchain`, `sentence_transformers`, `sqlglot`, `src.*`, or `data.*`.
  - Verifies internal `src/` layering: `src/core` never imports higher layers; `src/signals` imports only `src/core`; `src/ml` and `src/rag` never import `mcp_server`, `agent`, or `api`; `src/mcp_server` never imports `agent` or `api`; `src/agent` never imports `api`.

```mermaid
flowchart LR
    subgraph Clients["Thin Clients (HTTP / SSE only)"]
        React["React 19 Control Tower\n(:3000 Docker / :5173 dev / Vercel)"]
        Streamlit["Streamlit UI [Legacy]\n(:8501)"]
    end

    subgraph Gateway["FastAPI Gateway (:8000 / Render Free)"]
        RL["Sliding-Window Rate Limiter\n(429 + Retry-After on writes)"]
        Predict["XGBoost + TreeSHAP\n+ Live PSI Drift (/model/health)"]
        Overlay["Non-Destructive Overlay Engine\n(Live World Mode + 4 shock presets)"]
        Ledger["Approval Ledger\n(atomic WHERE status='pending')"]
        Agent["LangGraph StateGraph + interrupt()\n(Ollama qwen2.5:7b / OpenAI / Demo Router)"]
    end

    subgraph Ingestion["Decoupled Ingestion (3h GitHub Actions)"]
        Worker["scripts/ingest_live_signals.py\nGDACS | Open-Meteo | GDELT | IMF PortWatch"]
    end

    subgraph MCP["FastMCP Trust Boundary (:8001 SSE / in-process — ZERO RW DB creds)"]
        SQLGuard["Layer 1: sqlglot AST Guardrail\n(SELECT-only, 7-table allowlist, LIMIT<=500)"]
        Tools["6 Typed Tools\nquery_sql | search_docs | predict | simulate | optimize_portfolio | live_signals"]
    end

    subgraph Data["Data & Tracking Layer"]
        RO[("PostgreSQL 16 (Docker) / 17 (Supabase)\nLayer 2: readonly_user (SELECT-only, read_only=on, 5s timeout)\nRelational + live_world_signals + Hybrid RAG\n(pgvector HNSW + tsvector GIN -> RRF k=60)")]
        RW[("PostgreSQL RW / SQLite local\nreroute_proposals + signal/doc ingestion writes")]
        MLflow["MLflow Tracking (:5000)"]
    end

    React --> Gateway
    Streamlit --> Gateway
    Worker --> RW
    RL --> Ledger
    RL --> Overlay
    Overlay -->|"GET /signals/live (RO)"| RO
    Ledger --> RW
    Predict --> MLflow
    Agent --> Tools
    Tools --> SQLGuard --> RO
    Tools -->|"search_docs / simulate / optimize / live_signals (RO)"| RO
    Tools --> Predict
```

---

## 2. Defense-in-Depth Read-Only Text-to-SQL & MCP Isolation

Allowing an LLM to query an operational database requires layered enforcement so no single bypass can mutate data or degrade availability:

1. **Layer 1 — AST Guardrail (`src/mcp_server/sql_guardrail.py`):**
   - Parses every query with `sqlglot` (`read="postgres"`) instead of brittle regexes.
   - Rejects multi-statement queries, non-`SELECT` top-level statements, nested write/DDL sub-expressions (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `GRANT`, `COPY`, `SELECT INTO`), unsafe functions (`pg_sleep`, `dblink`, `pg_read_file`), and any table outside the domain allowlist (`suppliers`, `carriers`, `warehouses`, `shipments`, `document_chunks`, `live_world_signals`, `signal_ingestion_runs`).
   - Injects a default `LIMIT 50` when omitted and caps explicit limits at `500`.
2. **Layer 2 — Database Role & Container Isolation (`scripts/init_db.sql`, `src/core/db.py`, `docker-compose.yml`):**
   - All read-only MCP database operations (`query_supply_chain_sql`, `search_supply_chain_docs`, `simulate_scenario`, `optimize_reroute_portfolio`) execute exclusively over `get_readonly_engine()`, bound to PostgreSQL's `readonly_user` role (`SELECT`-only grants across all public tables including `document_chunks`, `default_transaction_read_only = on`, `statement_timeout = '5000ms'`).
   - In `docker-compose.yml`, the `mcp_server` container does **not** receive `POSTGRES_USER` or `POSTGRES_PASSWORD` — it holds zero write credentials.
   - On local SQLite (`make dev` and unit tests), the engine attaches a SQLAlchemy `connect` listener executing `PRAGMA query_only = ON`.

---

## 3. Concrete Hybrid RAG & ML Specifications

### Hybrid RAG Pipeline (`src/rag/`, `scripts/init_db.sql`)
| Parameter | Value | Source |
| :--- | :--- | :--- |
| **Primary Embedding Model** | `sentence-transformers/all-MiniLM-L6-v2` (384-dim, L2-normalized, CPU) | `src/rag/embeddings.py`, `src/core/config.py` |
| **Offline / Demo Fallback** | `DeterministicHashEmbedder` (384-dim Blake2b unigram+bigram hashing via `USE_HASH_EMBEDDER=true`); lexical branch of Hybrid RRF provides semantic-free keyword/entity retrieval in 512 MB cloud deployments | `src/rag/embeddings.py`, `src/rag/retriever.py`, `Dockerfile.demo` |
| **Chunking & Versioning** | Markdown `##` section-aware splitting (`max_chars=650`, `overlap_chars=100`, parent `# Title` prepended) with `effective_date`, `superseded_by`, and default `is_active = TRUE` filtering | `src/rag/chunker.py`, `src/rag/retriever.py` |
| **Dense Index (PostgreSQL)** | `pgvector` HNSW index (`USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)`, cosine `<=>`) | `scripts/init_db.sql` |
| **Lexical Index (PostgreSQL)** | Generated `tsvector` column (`content_tsv`) with GIN index (`idx_document_chunks_tsv`) scored via `ts_rank_cd` | `scripts/init_db.sql`, `src/rag/retriever.py` |
| **Fusion & Optional Reranker** | **Reciprocal Rank Fusion (`RRF`, `k = 60`)** over dense + lexical top candidates (`FULL OUTER JOIN` on Postgres, NumPy cosine + title-weighted lexical on SQLite), plus optional `reranker` hook (disabled by default for Render 512 MB budget) | `src/rag/retriever.py` |
| **Database Versions** | **PostgreSQL 16** (`pgvector/pgvector:pg16` in local Docker Compose) and **PostgreSQL 17** (Supabase Free cloud demo); SQLite fallback for `make dev` / unit tests | `docker-compose.yml`, `scripts/init_db.sql` |

### Tabular ML, Explainability & Non-Destructive Drift Monitoring (`src/ml/`, `src/api/disruption_state.py`)
- **Leakage-free features (`src/ml/features.py`):** Engineered features combine carrier mode, port congestion, weather risk, supplier reliability/lead time, and warehouse utilization without leaking post-delivery outcomes.
- **Per-prediction explainability (`src/ml/predict.py`):** Every `/api/v1/predict` and `/api/v1/simulate` call computes exact `TreeSHAP` log-odds contributions so operators see *why* a shipment is flagged.
- **Non-destructive Disruption Replay (`src/api/disruption_state.py`):** Applying a shock scenario (`east_asia_typhoon` / *East Asia Typhoon Surge*, `us_west_port_strike` / *US-West Port Labor Disruption*, `red_sea_reroute` / *Maritime Corridor Chokepoint*, `peak_season_surge` / *Q4 Peak Capacity Crunch*) overlays perturbations in memory over `/shipments`, `/warehouses`, and `/model/health` without mutating the seeded database.
- **Live Feature Drift (`GET /api/v1/model/health`):** Computes 10-bin Population Stability Index (PSI) and mean shifts comparing baseline database distributions against live (or shocked) telemetry (`< 0.10` nominal, `0.10–0.25` watch, `>= 0.25` drift detected / retrain trigger).
- **Synthetic DGP, Non-Linear Regimes & Held-Out Leakage Audit (`data/generator.py`, `src/ml/evaluate.py`, `scripts/evaluate_ml_and_drift.py`):** Labels are sampled as `Bernoulli(sigmoid(logit))` via the shared `compute_structural_delay_logit()` function combining continuous baseline drivers with non-linear regime thresholds (Sea × port congestion Red-Alert cliff, compound port + storm closure cliff, `>= 86%` hub overflow × heavy cargo gridlock, Air freight port-bypass vs. severe-weather ground-stop cliff, Q4 peak partner crunch, and partner failure cascade). `promised_delivery_date` and `actual_delivery_date` are generated strictly after `is_delayed` and excluded from `FEATURE_COLUMNS`. Running `uv run python -m scripts.evaluate_ml_and_drift` verifies Majority, LogisticRegression, and XGBoost across stratified 80/20 and temporal 80/20 (`order_date >= 2025-07-12`) splits — XGBoost beats LogisticRegression across every metric on both splits (`0.9369` vs. `0.9083` stratified ROC-AUC; `0.9420` vs. `0.8953` temporal ROC-AUC) — and evaluates disruption Brier/ECE strictly on the held-out stratified 20% test split (`n = 500`, baseline Brier `0.0917`, baseline ECE `0.0345`, zero train-set leakage).

---

## 4. Human-in-the-Loop Action Writeback & Public Demo Threat Model

When an operator clicks **Stage Reroute** in the Entity Inspector (or triggers an agent-initiated reroute via LangGraph `interrupt()`):

1. The client sends only `shipment_id` and target mode/carrier (`POST /api/v1/proposals`).
2. The backend re-executes `execute_scenario_simulation` deterministically on the server so clients cannot spoof cost deltas, risk deltas, or SOP approval tiers (`auto_approved`, `regional_ops_manager`, `vp_supply_chain`).
3. The persisted row enters the **Approval Ledger** (`reroute_proposals`) as `pending`. Approvers record `approved` or `rejected` with reviewer attribution, optional notes, and a UTC timestamp (`PATCH /api/v1/proposals/{id}` or `POST /api/v1/chat/resume` for paused LangGraph threads).

### Public Demo Write-Endpoint Hardening (`src/api/rate_limit.py`, `src/api/routes/proposals.py`)
- **Sliding-Window Rate Limiting:** All state-mutating endpoints (`POST /api/v1/proposals`, `PATCH /api/v1/proposals/{id}`, `POST /api/v1/disruptions/apply`, `POST /api/v1/disruptions/reset`) enforce a per-client-IP, per-route sliding window (default `30 req / 60s`, configurable via `WRITE_RATE_LIMIT_REQUESTS` and `WRITE_RATE_LIMIT_WINDOW_SECONDS`), returning `429 Too Many Requests` with a `Retry-After` header.
- **Atomic Optimistic Concurrency:** `PATCH /api/v1/proposals/{id}` performs a conditional `UPDATE reroute_proposals ... WHERE proposal_id = :id AND status = 'pending'` and checks `rowcount == 0`, guaranteeing only one concurrent reviewer can transition a proposal and all stale/concurrent writes receive `409 Conflict`.
- **Honest Threat Model:** The hosted public demo has no user authentication or per-tenant session isolation; rate limiting is process-local (in-memory) and resets on Render container recycle. In a production multi-tenant deployment, these endpoints would sit behind SSO/JWT auth, RBAC checks per `approval_level`, and a shared Redis rate limiter.

---

## 5. Live World Mode — Real-World Global Signals (`src/signals/`, `.github/workflows/ingest-signals.yml`)

Instead of relying solely on static synthetic disruption presets, **Live World Mode** ingests four free, keyless external feeds on a decoupled 3-hour GitHub Actions schedule (`scripts/ingest_live_signals.py`):

| Upstream Feed | Signal Normalized | Key Engineering Safeguard | ML Feature Delta |
| :--- | :--- | :--- | :--- |
| **GDACS (UN / EU)** | Orange (`0.65`) & Red (`0.95`) cyclones, floods, earthquakes, tsunamis | Filters Green alerts; stores GDACS attribution + clickable report URL | Boosts `weather_risk_index` & `port_congestion_index` by Haversine decay $w = \max(0, 1 - d / R)$ |
| **Open-Meteo Marine + Forecast** | Wave height (`> 3.0 m`) & wind gusts (`> 55 km/h`) over next 48h | Queries dedicated offshore `anchorage_lat`/`anchorage_lon` for all 6 hubs (inland port coords return `null` on marine API) | Boosts `weather_risk_index` proportionally (capped at `1.0`) |
| **GDELT 2.0 DOC API** | Port strike / terminal slowdown clusters near hub ports | Enforces HTTP-200 HTML error rejection, trusted maritime/news domain allowlist, and `timelinevol` `z > 2.5σ` spike gate | Boosts `port_congestion_index` & `warehouse_capacity_utilization_pct` |
| **IMF PortWatch** | 7-day rolling transit drop `> 15%` vs. 90-day baseline across Suez, Panama, Bab el-Mandeb, Malacca, Hormuz | Weekly cadence watermark (`9d` freshness threshold); sea-freight corridor mapping only | Boosts `port_congestion_index` on ocean shipments traversing the affected chokepoint |

- **Zero Upstream Calls in FastAPI:** `GET /api/v1/signals/live` and `POST /api/v1/disruptions/apply` (`preset_id="live_world"`) query only cached rows in `live_world_signals` / `signal_ingestion_runs` via `readonly_user` (`< 10 ms`, 512 MB Render Free safe).
- **End-to-End Provenance & Offline CI:** `LiveWorldOverlay` attaches sorted `live_signal_provenance` links to every impacted shipment so the Entity Inspector renders clickable external URLs right below TreeSHAP bars. `scripts/bootstrap.py` seeds recorded offline snapshots (`tests/fixtures/signals/`) marked `CACHED` (`status="degraded"`) so `make dev`, `Dockerfile.demo`, `pytest`, and Playwright E2E remain 100% deterministic offline.

---

## 6. Offline Geospatial Corridor Map (`frontend/src/components/map/CorridorMap.tsx`)

Instead of requiring third-party map tiles or API keys, the Control Tower renders a self-contained SVG map using `d3-geo` (`NaturalEarth1` projection + `30°` graticule) and `world-atlas` TopoJSON:
- Country paths and graticule geometry are projected once at module load (`STATIC_GEO`) and memoized (`WorldBaseLayer`).
- Stroke widths, hit targets, marker radii, Live World hazard blast rings, and label offsets scale inversely (`1 / transform.scale`) up to `3.6x` zoom.
- Clicking any warehouse hub node cross-filters both visible corridor arcs and the TanStack exception queue.

---

## 7. Complete API & FastMCP Surface

### FastAPI Gateway
| Endpoint | Method | Purpose |
| :--- | :--- | :--- |
| `/health` | `GET` | Liveness status, active LLM config, and optional DB probe (`?check_db=true`) |
| `/api/v1/predict` | `POST` | Score shipment delay probability and return top-5 TreeSHAP risk drivers |
| `/api/v1/model/info` | `GET` | Active model version, feature columns, and logged training metrics |
| `/api/v1/model/health` | `GET` | Live Population Stability Index (PSI) feature drift diagnostics and telemetry |
| `/api/v1/chat` | `POST` | Run the LangGraph copilot and return answer, SQL, citations, and tool trace |
| `/api/v1/chat/stream` | `POST` | Stream live LangGraph tool steps, SQL, citations, HITL interrupts, and answer chunks over SSE |
| `/api/v1/chat/resume` | `POST` | Resume a paused LangGraph `interrupt()` thread after operator approval or rejection |
| `/api/v1/simulate` | `POST` | Compare baseline vs. alternative carrier/mode cost, delay risk, and SOP approval tier |
| `/api/v1/optimize` | `POST` | Solve constrained multi-shipment portfolio reallocation via `scipy.optimize.milp` (HiGHS) |
| `/api/v1/proposals` | `GET` / `POST` | List or create persisted reroute proposals (rate-limited write) |
| `/api/v1/proposals/{id}` | `PATCH` | Approve or reject a pending proposal with atomic `409 Conflict` guard (rate-limited) |
| `/api/v1/disruptions` | `GET` | List disruption scenario presets and active shock overlay state |
| `/api/v1/disruptions/apply` | `POST` | Activate a static disruption preset or Live World Mode (`preset_id="live_world"`, rate-limited) |
| `/api/v1/disruptions/reset` | `POST` | Clear the active disruption overlay and restore baseline telemetry (rate-limited) |
| `/api/v1/signals/live` | `GET` | Read cached Live World signals (`gdacs`, `open_meteo`, `gdelt`, `portwatch`) & freshness telemetry (`< 10 ms` read-only) |
| `/api/v1/shipments` | `GET` | Read-only shipment summaries with origin country & destination hub metadata |
| `/api/v1/carriers` | `GET` | Read-only carrier catalog for What-If simulation controls |
| `/api/v1/warehouses` | `GET` | Read-only warehouse capacity utilization, shipment counts, and congestion aggregates |

### FastMCP Tools (Read-Only DB Boundary)
| Tool | Backed by | Description |
| :--- | :--- | :--- |
| `query_supply_chain_sql` | `sqlglot` + bounded retry + `readonly_user` | Runs sanitized read-only `SELECT` queries over the supply chain schema |
| `search_supply_chain_docs` | Hybrid `pgvector` HNSW + `tsvector` GIN RRF (`readonly_user`) | Retrieves active-version SLA/SOP/playbook excerpts with exact source filenames |
| `predict_shipment_delay` | XGBoost + TreeSHAP | Predicts delay probability, risk tier, and top-5 SHAP factors |
| `simulate_scenario` | Cost model + XGBoost (`readonly_user`) | Evaluates a carrier or transport-mode switch and assigns the SOP approval tier |
| `optimize_reroute_portfolio` | `scipy.optimize.milp` (HiGHS) + XGBoost (`readonly_user`) | Solves joint multi-shipment reallocation under budget, carrier, and `<= 90%` hub caps |
| `get_live_world_signals` | `live_world_signals` + `signal_ingestion_runs` (`readonly_user`) | Returns cached real-world global hazard signals and per-feed freshness telemetry |
