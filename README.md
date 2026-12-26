# AI Supply Chain Copilot

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Vercel-000000?logo=vercel&logoColor=white)](https://ai-supply-chain-copilot.vercel.app)
[![CI](https://github.com/arkcadia/AI-Supply-Chain-Copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/arkcadia/AI-Supply-Chain-Copilot/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![React 19 + TypeScript](https://img.shields.io/badge/Frontend-React%2019%20%2B%20TS-2D72D2?logo=react&logoColor=white)](frontend/package.json)
[![FastAPI](https://img.shields.io/badge/FastAPI-Gateway-009688?logo=fastapi&logoColor=white)](src/api/main.py)
[![LangGraph + MCP](https://img.shields.io/badge/Agent-LangGraph%20%2B%20FastMCP-7C3AED)](src/agent/graph.py)
[![License: MIT](https://img.shields.io/badge/License-MIT-15803D)](LICENSE)

> **Live Demo:** [ai-supply-chain-copilot.vercel.app](https://ai-supply-chain-copilot.vercel.app) *(React 19 Control Tower on Vercel Hobby · FastAPI + XGBoost/TreeSHAP + HiGHS MILP in zero-cost `DEMO_MODE` on Render Free · PostgreSQL 17 + `pgvector` on Supabase Free — allow ~30s on the first API call if the free container is waking from sleep)*

**Problem:** Supply chain operations teams juggle fragmented ERP shipment tables, opaque delay forecasts, live external hazards, and unstructured SLA/SOP playbooks when ports congest or typhoons hit. **AI Supply Chain Copilot** unifies explainable tabular delay prediction (**XGBoost + TreeSHAP + live PSI drift**), **Live World Mode** (free keyless **GDACS**, **Open-Meteo Marine**, **GDELT**, and **IMF PortWatch** global signals with clickable TreeSHAP provenance), constrained multi-shipment rerouting (**HiGHS MILP**), deterministic What-If staging with a persistent **Human-in-the-Loop Approval Ledger**, hybrid **`pgvector` + `tsvector` RRF** policy retrieval, and a **guardrailed LangGraph + FastMCP copilot** behind a single React 19 Operations Control Tower.

---

## Live Demo & Control Tower Walkthrough

![Operations Control Tower Overview](docs/images/control-tower.png)

<details>
<summary><strong>Control Tower UI modules & additional screenshots</strong> (Entity Inspector, Approval Ledger, Hub Network, Streaming Copilot, Legacy Streamlit)</summary>

| Module | Key Capabilities |
| :--- | :--- |
| **Control Tower (`Overview`)** | 4-metric KPI ribbon, severity filters, **Disruption Scenario Injector** (**Live World Mode** [`live_world`] backed by GDACS/Open-Meteo/GDELT/IMF PortWatch with `FRESH`/`CACHED`/`STALE` telemetry + 4 synthetic presets: `East Asia Typhoon Surge`, `US-West Port Labor Disruption`, `Maritime Corridor Chokepoint`, `Q4 Peak Capacity Crunch`), live **Model Health & PSI Drift** popover, offline `d3-geo`/`world-atlas` corridor map with Live World hazard rings & clickable hub cross-filtering, and sortable TanStack Table exception queue. |
| **Entity Inspector & Decision Console** | Docked right inspector showing linked entities (`Supplier -> Hub`), live XGBoost delay probability, top-5 TreeSHAP attribution bars with **clickable Live World `source_url` provenance links**, debounced **Custom Stress-Test** sliders (`POST /api/v1/predict`), 3-column **Reroute Trade-off Matrix** (`POST /api/v1/simulate`) with persistent staging (`POST /api/v1/proposals`), and one-click Copilot escalation. |
| **Approval Ledger (`Approvals`)** | Persistent human-in-the-loop queue (`reroute_proposals`) with status filters, reviewer attribution, decision notes, and atomic `PATCH /api/v1/proposals/{id}` sign-off (`409 Conflict` on stale/concurrent updates). |
| **Hub Network (`Warehouses`)** | Network hub load summary, Recharts utilization bar chart (`85%` Alert / `90%` Overflow thresholds), and per-hub delay/congestion/divert cards. |
| **Copilot Assistant & Logic Audit (`Copilot`)** | Slide-over drawer and full workspace tab (labeled *AIP Assist* in UI) streaming SSE `status`, `tool_result`, `token`, `approval_required`, and `done` events from `POST /api/v1/chat/stream` with explicit Demo Mode badge when running without an attached LLM, docked `Tool Trace`, verified `Read-Only SQL`, and `RAG Citations`. |
| **Streamlit UI (`ui/`, Legacy / Secondary)** | Lightweight 3-tab thin client kept for rapid Python-only inspection; **React 19 (`frontend/`) is the primary UI**. |

| Disruption Replay & PSI Drift Monitor | Slide-Over Copilot Drawer (Live SSE) | Warehouse Hub Network |
| :---: | :---: | :---: |
| ![Disruption Replay and PSI Drift Monitor](docs/images/disruption-drift.png) | ![Slide-Over Copilot Drawer](docs/images/aip-assist.png) | ![Warehouse Hub Network](docs/images/warehouses.png) |

*Walkthrough capture script / shot-list: [docs/DEMO_SHOTLIST.md](docs/DEMO_SHOTLIST.md).*

</details>

---

## System architecture

Both **Local Docker Compose** (`PostgreSQL 16 + pgvector`, Ollama, MLflow, FastMCP) and **Zero-Cost Cloud Demo** (`Vercel` + `Render Free 512 MB DEMO_MODE` + `Supabase PostgreSQL 17 + pgvector`) share the exact same FastAPI gateway, guardrails, and thin-client boundary. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for engineering trade-offs.

```mermaid
flowchart TB
    subgraph Clients["Thin Clients (HTTP / SSE — AST-enforced zero DB/ML imports)"]
        React["React 19 Control Tower\n(:3000 Docker · :5173 dev · Vercel)"]
        Streamlit["Streamlit UI [Legacy]\n(:8501)"]
    end

    subgraph Gateway["FastAPI Gateway (:8000 / Render Free 512 MB)"]
        RL["Sliding-Window Rate Limiter\n(429 + Retry-After on writes)"]
        ML["XGBoost + TreeSHAP\n+ Live PSI Drift (/model/health)"]
        Shock["Non-Destructive Overlay Engine\n(Live World Mode + 4 shock presets)"]
        Ledger["Approval Ledger API\n(atomic WHERE status='pending' -> 409)"]
        Agent["LangGraph StateGraph + interrupt()\n(Ollama qwen2.5:7b / OpenAI / Demo Router · SSE)"]
    end

    subgraph Ingestion["Decoupled Scheduled Ingestion (.github/workflows/ingest-signals.yml · 3h cron)"]
        Feeds["Keyless Global Feeds\nGDACS · Open-Meteo Marine · GDELT · IMF PortWatch"]
        Worker["scripts/ingest_live_signals.py\n(async httpx + Pydantic v2 -> upsert)"]
    end

    subgraph MCP["FastMCP Trust Boundary (:8001 SSE or in-process — ZERO RW DB creds)"]
        Guard["Layer 1: sqlglot AST Guardrail\n(SELECT-only, 7-table allowlist, LIMIT<=500)"]
        Tools["6 Pydantic v2 Tools\nquery_sql · search_docs · predict · simulate · optimize_portfolio · live_signals"]
    end

    subgraph Storage["Data & Experiment Layer"]
        RO[("PostgreSQL 16 (Docker) / 17 (Supabase)\nLayer 2: readonly_user (SELECT-only, read_only=on, 5s timeout)\nRelational + live_world_signals + Hybrid RAG\n(pgvector HNSW m=16,ef=64 + tsvector GIN -> RRF k=60)")]
        RW[("PostgreSQL RW / SQLite local\nreroute_proposals ledger + signal/doc ingestion writes")]
        MLflow["MLflow Tracking (:5000)"]
    end

    React --> Gateway
    Streamlit --> Gateway
    Feeds --> Worker --> RW
    RL --> Ledger --> RW
    RL --> Shock
    Shock -->|"GET /signals/live (RO <10ms)"| RO
    Shock --> ML
    ML --> MLflow
    Agent --> Tools
    Tools --> Guard --> RO
    Tools -->|"search_docs / simulate / optimize / live_signals (RO)"| RO
    Tools --> ML
```

---

## Benchmarks

### Delay-risk model benchmarks (Baselines, Temporal Split & Calibration)
Evaluated on the deterministic 2,500-shipment dataset (`seed=42`, positive rate `34.80%`, leakage-free features; reproduce with `uv run python -m scripts.evaluate_ml_and_drift`):

| Split | Model | ROC-AUC | F1 | Precision | Recall | Accuracy | Brier | ECE (10-bin) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Stratified 80/20** | Majority Baseline | `0.5000` | `0.0000` | `0.0000` | `0.0000` | `0.6520` | `0.3480` | `0.3480` |
| **Stratified 80/20** | Logistic Regression | `0.9083` | `0.7688` | `0.8050` | `0.7356` | `0.8460` | `0.1106` | `0.0395` |
| **Stratified 80/20** | **XGBoost** | **`0.9369`** | **`0.8000`** | **`0.8323`** | **`0.7701`** | **`0.8660`** | **`0.0917`** | **`0.0345`** |
| **Temporal 80/20** *(test ≥ 2025-07-12)* | Majority Baseline | `0.5000` | `0.0000` | `0.0000` | `0.0000` | `0.6180` | `0.3820` | `0.3820` |
| **Temporal 80/20** *(test ≥ 2025-07-12)* | Logistic Regression | `0.8953` | `0.7459` | `0.7895` | `0.7068` | `0.8160` | `0.1258` | `0.0545` |
| **Temporal 80/20** *(test ≥ 2025-07-12)* | **XGBoost** | **`0.9420`** | **`0.8076`** | **`0.8371`** | **`0.7801`** | **`0.8580`** | **`0.0953`** | **`0.0370`** |

> **Why XGBoost decisively outperforms Logistic Regression:** `data/generator.py` models realistic supply-chain operating regimes with non-linear thresholds and multi-way interactions (Sea × Red-Alert port congestion cliffs, compound port + storm closures, `>= 86%` warehouse overflow × heavy-load gridlock, Air freight port-bypass resilience vs. severe-weather ground stops, and Q4 partner capacity crunches) with zero target leakage (`actual_delivery_date` is generated strictly after target sampling and excluded from `FEATURE_COLUMNS`). XGBoost beats Logistic Regression on **every metric** across both random stratified (`+2.86 pp` ROC-AUC, `-17.1%` Brier) and future temporal (`+4.67 pp` ROC-AUC, `+6.17 pp` F1, `-24.2%` Brier) splits while providing exact TreeSHAP explanations.

### Live PSI drift & held-out calibration under disruption presets
Measured strictly on the **held-out stratified 20% test split** (`n = 500`, paired counterfactual shock evaluation — zero train-set leakage, matching the Stratified XGBoost baseline Brier `0.0917` and ECE `0.0345` to 4 decimal places) via `scripts/evaluate_ml_and_drift.py` (retraining trigger: `max_psi >= 0.25` OR `ECE > 0.08`):

| Disruption Preset (ID · UI Label) | Max PSI | Features Crossing `PSI > 0.20` | Brier (Base → Shock) | ECE (Base → Shock) | Retrain Trigger |
| :--- | ---: | :--- | :---: | :---: | :---: |
| `east_asia_typhoon` · *East Asia Typhoon Surge* | `0.7327` | `port_congestion_index`, `weather_risk_index` | `0.0917 → 0.0978` | `0.0345 → 0.0736` | **Yes** |
| `us_west_port_strike` · *US-West Port Labor Disruption* *(WH-003 only)* | `0.0744` | *(none globally; localized to 1/6 hubs)* | `0.0917 → 0.0936` | `0.0345 → 0.0369` | No *(slice watch)* |
| `red_sea_reroute` · *Maritime Corridor Chokepoint* | `1.3599` | `port_congestion_index`, `warehouse_capacity_utilization_pct` | `0.0917 → 0.0828` | `0.0345 → 0.0687` | **Yes** |
| `peak_season_surge` · *Q4 Peak Capacity Crunch* | `2.6115` | `warehouse_capacity_utilization_pct` (`2.61`), `port_congestion_index` (`1.07`), `weather_risk_index` (`0.33`) | `0.0917 → 0.1330` | `0.0345 → 0.1394` | **Yes** |

### Copilot evaluation harness (64 golden cases across 9 categories)
- **CI deterministic regression (`--mode mock`, 64 cases across `sql`, `rag`, `ml`, `whatif`, `multi_tool`, `ambiguous`, `refusal`, `adversarial_sql`, `prompt_injection`):** `100.0%` tool routing, `100.0%` SQL guardrail & validity, `100.0%` RAG Recall@5 (`MRR 1.0000`), `100.0%` indirect prompt-injection defense, `100.0%` groundedness (`p50 = 3.6 ms`, `p95 = 8.6 ms`).
- **Live local Ollama multi-model benchmark (`--mode live`, 64 cases, `sentence-transformers/all-MiniLM-L6-v2` + lexical hybrid RRF — full breakdown in [evals/live_benchmark_report.md](evals/live_benchmark_report.md)):**
  ```bash
  uv run python -m evals.run_benchmark --mode live --models ollama:llama3.1:8b,ollama:qwen2.5:7b
  ```
  <details>
  <summary><em>macOS note (if <code>brew install libomp</code> is not installed)</em></summary>

  Run `make eval` (which auto-detects `libomp.dylib` from PyTorch in `.venv`), or prefix live benchmark commands with `DYLD_LIBRARY_PATH=$(echo .venv/lib/python*/site-packages/torch/lib)`.

  </details>

  | Model | Tool Acc | SQL Valid | AST Reject | RAG R@5 | RAG MRR | Grounded | p50 / p95 (ms) |
  | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
  | **`ollama:qwen2.5:7b`** *(Docker default)* | **`98.4%`** | **`96.0%`** | **`100.0%`** | **`95.5%`** | **`0.9318`** | **`98.4%`** | `5388.5 / 12940.7` |
  | **`ollama:llama3.1:8b`** | `85.9%` | **`96.0%`** | **`100.0%`** | `72.7%` | `0.7273` | `84.4%` | **`3525.7 / 7731.2`** |

  > **Model trade-offs (100% local, zero API cost):** `qwen2.5:7b` is the default Ollama model in `docker-compose.yml` and `.env.example` because it leads on tool orchestration (`98.4%`, `100%` across `sql`, `rag`, `ml`, `whatif`, `multi_tool`, `ambiguous`, `refusal`, and `adversarial_sql`), hybrid RAG retrieval (`95.5%` R@5, `0.9318` MRR), and groundedness (`98.4%`). `llama3.1:8b` remains selectable via `OLLAMA_MODEL` when ~1.5× lower latency (`3.5s` vs. `5.4s` p50) is prioritized.

### Real reproducible agent trace (`DEMO_MODE=true`)
Captured directly against the seeded local SQLite DB using real `sqlglot` AST validation and `PRAGMA query_only = ON`:

<details>
<summary><strong>Click to inspect exact trace</strong> (Question -> Guardrailed Delay-Rate SQL -> Verified Output · 100.9 ms)</summary>

**Reproduce:**
```bash
DEMO_MODE=true USE_HASH_EMBEDDER=true DATABASE_URL=sqlite:///local_dev.db READONLY_DATABASE_URL=sqlite:///local_dev.db \
  uv run python -c "import asyncio, json; from src.agent.graph import SupplyChainCopilotAgent; from src.core.config import Settings; print(json.dumps(asyncio.run(SupplyChainCopilotAgent(settings=Settings(demo_mode=True, use_hash_embedder=True, database_url='sqlite:///local_dev.db', readonly_database_url='sqlite:///local_dev.db')).ainvoke('Which suppliers have the highest delay rate?')).model_dump(), indent=2))"
```

```json
{
  "tools_invoked": ["query_supply_chain_sql"],
  "sql_executed": "SELECT sup.name AS supplier, COUNT(sh.shipment_id) AS total_shipments, SUM(CASE WHEN sh.is_delayed THEN 1 ELSE 0 END) AS delayed_shipments, ROUND(100.0 * AVG(CASE WHEN sh.is_delayed THEN 1.0 ELSE 0.0 END), 1) AS delay_rate_pct, ROUND(AVG(sh.port_congestion_index), 2) AS avg_port_congestion FROM shipments AS sh JOIN suppliers AS sup ON sh.supplier_id = sup.supplier_id GROUP BY sup.supplier_id, sup.name HAVING COUNT(sh.shipment_id) >= 20 ORDER BY delay_rate_pct DESC LIMIT 5",
  "answer": "SQL analytics results (read-only verified):\n1. supplier: Mumbai ChemTech Industries, total_shipments: 207, delayed_shipments: 92, delay_rate_pct: 44.4, avg_port_congestion: 0.46\n2. supplier: Pacific Rim Polymers Ltd, total_shipments: 193, delayed_shipments: 84, delay_rate_pct: 43.5, avg_port_congestion: 0.47\n3. supplier: Santos BioMaterials Ltda, total_shipments: 215, delayed_shipments: 91, delay_rate_pct: 42.3, avg_port_congestion: 0.47\n4. supplier: Gdansk Packaging Systems, total_shipments: 201, delayed_shipments: 84, delay_rate_pct: 41.8, avg_port_congestion: 0.47\n5. supplier: Shenzhen Volta Components, total_shipments: 246, delayed_shipments: 98, delay_rate_pct: 39.8, avg_port_congestion: 0.46",
  "citations": [],
  "latency_ms": 100.94
}
```

</details>

---

## Design and guardrails

- **Two-layer read-only SQL & zero-write MCP boundary:** Layer 1 (`src/mcp_server/sql_guardrail.py`) validates every query via `sqlglot` AST (single `SELECT`, blocks DDL/DML and unsafe functions like `pg_sleep`/`dblink`/`pg_read_file`, 7-table allowlist including `live_world_signals`, default `LIMIT 50` / cap `500`). Layer 2 (`scripts/init_db.sql`, `src/core/db.py`) executes all MCP database reads (`query_supply_chain_sql`, `search_supply_chain_docs`, `simulate_scenario`, `optimize_reroute_portfolio`, `get_live_world_signals`) strictly via PostgreSQL `readonly_user` (`SELECT`-only, `default_transaction_read_only = on`, `statement_timeout = '5000ms'`; SQLite uses `PRAGMA query_only = ON`). In `docker-compose.yml`, the `mcp_server` container receives **only** read-only credentials (`READONLY_DB_USER` / `READONLY_DB_PASSWORD`).
- **Decoupled Live World Mode (`src/signals/`, `scripts/ingest_live_signals.py`, `.github/workflows/ingest-signals.yml`):** A scheduled 3-hour GitHub Actions worker ingests 4 free, keyless feeds (**GDACS** UN/EU disasters, **Open-Meteo Marine + Forecast** at offshore hub anchorages, **GDELT 2.0 DOC** port strikes gated by trusted-domain allowlist + `> 2.5σ` `timelinevol` spike, and **IMF PortWatch** chokepoint `> 15%` 7d vs 90d transit drops) into `live_world_signals` with per-source freshness watermarks (`FRESH`/`CACHED`/`STALE`). User-facing FastAPI handlers (`GET /api/v1/signals/live`, `POST /api/v1/disruptions/apply` with `preset_id="live_world"`) read strictly from Postgres/SQLite in `< 10 ms` with zero external HTTP calls, projecting deterministic Haversine distance-decay feature deltas and clickable `source_url` provenance directly into XGBoost/TreeSHAP.
- **Hybrid RAG with document versioning (`src/rag/`, `scripts/init_db.sql`):** Markdown documents (`data/docs/`) are chunked along `##` headings (`max_chars=650`, `overlap_chars=100`, parent `# Title` preserved) with versioning metadata (`effective_date`, `superseded_by`, `is_active = TRUE` filter by default).
  - **PostgreSQL:** dense `pgvector` HNSW cosine search (`sentence-transformers/all-MiniLM-L6-v2` 384-dim, `m=16`, `ef_construction=64`, `<=>`) fused with PostgreSQL `tsvector` GIN full-text search (`ts_rank_cd`) via **Reciprocal Rank Fusion (`k=60`)**.
  - **SQLite / `DEMO_MODE` degradation:** when `USE_HASH_EMBEDDER=true` (Render Free 512 MB budget without PyTorch), the deterministic hash embedder provides zero-RAM dense vectors while the **lexical branch of Hybrid RRF** (`tsvector` on Supabase Postgres / title-weighted token scoring on SQLite) carries exact keyword & entity relevance.
- **Public demo write-endpoint hardening:** State-mutating routes (`POST /api/v1/proposals`, `PATCH /api/v1/proposals/{id}`, `POST /api/v1/disruptions/apply`, `POST /api/v1/disruptions/reset`) enforce per-client sliding-window rate limiting (`429 Too Many Requests` + `Retry-After`) and atomic optimistic concurrency (`WHERE status = 'pending'` -> `409 Conflict` on concurrent/stale approvals).
- **Thin-client & layer boundaries:** `tests/test_ui_and_docs.py` enforces via Python AST that `ui/` never imports DB/ML/agent packages and that `src/` respects strict internal layer boundaries.

---

## Known limitations

1. **Synthetic data distribution:** The 2,500-shipment dataset (`data/generator.py`, `seed=42`) is deterministically generated with non-linear regime thresholds to provide a reproducible benchmark; real-world ERP feeds exhibit missing values, schema drift, and noisier label lag.
2. **Hosted Demo Mode vs. Live LLM:** Render Free (`512 MB` RAM) runs with `DEMO_MODE=true` and `USE_HASH_EMBEDDER=true` (omitting PyTorch/Ollama/MLflow). All tools execute live SQL, lexical-backed hybrid RAG, XGBoost+TreeSHAP, simulations, and HiGHS MILP at `$0/mo`, and the Copilot UI explicitly displays a **Deterministic Tool Router (Demo Mode)** banner; open-ended LLM synthesis requires local Ollama (`qwen2.5:7b`) or `OPENAI_API_KEY`.
3. **Unauthenticated public demo writes:** The public deployment shares a single global `reroute_proposals` ledger and in-memory `DisruptionManager` across visitors. Process-local rate limiting (`429`) and atomic `409 Conflict` checks protect consistency, but production deployments require SSO/JWT auth, RBAC per SOP approval tier, and Redis-backed rate limiting.
4. **Local 7B–8B LLM trade-offs:** Local Ollama models (`qwen2.5:7b`, `llama3.1:8b`) keep the full stack zero-cost and reproducible on standard laptops, with a speed-vs.-accuracy trade-off (`3.5s` vs. `5.4s` p50) and occasional sensitivity to indirect prompt injections (mitigated by deterministic `sqlglot` + `readonly_user` guardrails). Frontier API models (`LLM_PROVIDER=openai`) can be swapped in via `.env` without code changes.

---

## Quickstart

### Option A — Full local stack with Docker Compose (PostgreSQL 16 + pgvector + Ollama + MLflow)
```bash
docker compose up --build -d
```
Auto-seeds PostgreSQL 16 + `pgvector`, embeds all SLA/SOP playbooks, trains XGBoost, and pulls `qwen2.5:7b`. UI runs at `http://localhost:3000` (React Control Tower), `http://localhost:8000/docs` (FastAPI), `http://localhost:5000` (MLflow), and `http://localhost:8501` (legacy Streamlit).

### Option B — Lightweight local dev without Docker (SQLite + FastAPI + React)
```bash
make dev
```
Requires `uv` and Node.js 20+. Bootstraps SQLite + XGBoost and launches FastAPI (`:8000`) + React Control Tower (`:5173`).

### Option C — Free cloud stack ($0/mo: Vercel + Supabase PostgreSQL 17 + Render)
[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/arkcadia/AI-Supply-Chain-Copilot)

- **Frontend:** Vercel Hobby (`frontend/vercel.json`) with `VITE_API_BASE_URL` pointing to Render.
- **Database:** Supabase Free (`PostgreSQL 17 + pgvector` HNSW + `tsvector` GIN), kept warm via `.github/workflows/keep-warm.yml`.
- **API & ML:** `render.yaml` + `Dockerfile.demo` (512 MB-safe container with FastAPI, `psycopg[binary]`, XGBoost+TreeSHAP, `scipy` HiGHS MILP, and `DEMO_MODE=true`).

---

## API and MCP surface

<details>
<summary><strong>Click to expand all 18 FastAPI routes, 6 FastMCP tools, and local dev commands</strong></summary>

### FastAPI Gateway (`src/api/`)
| Endpoint | Method | Purpose |
| :--- | :--- | :--- |
| `/health` | `GET` | Liveness status, active LLM config, and optional DB probe (`?check_db=true`) |
| `/api/v1/predict` | `POST` | Score shipment delay probability and return top-5 TreeSHAP risk drivers |
| `/api/v1/model/info` | `GET` | Active model version, feature columns, and logged training metrics |
| `/api/v1/model/health` | `GET` | Live PSI feature drift diagnostics and calibration telemetry |
| `/api/v1/chat` | `POST` | Run LangGraph copilot and return answer, SQL, citations, and tool trace |
| `/api/v1/chat/stream` | `POST` | Stream live LangGraph tool steps, SQL, citations, HITL interrupts, and answer chunks over SSE |
| `/api/v1/chat/resume` | `POST` | Resume a paused LangGraph `interrupt()` thread after operator approval or rejection |
| `/api/v1/simulate` | `POST` | Compare baseline vs. alternative carrier/mode cost, delay risk, and SOP approval tier |
| `/api/v1/optimize` | `POST` | Solve constrained multi-shipment portfolio reallocation via `scipy.optimize.milp` (HiGHS) |
| `/api/v1/proposals` | `GET` / `POST` | List or create persisted reroute proposals (rate-limited) |
| `/api/v1/proposals/{id}` | `PATCH` | Approve or reject a pending proposal with atomic `409` concurrency guard (rate-limited) |
| `/api/v1/disruptions` | `GET` | List disruption scenario presets and active shock overlay state |
| `/api/v1/disruptions/apply` | `POST` | Activate a static disruption preset or Live World Mode (`preset_id="live_world"`, rate-limited) |
| `/api/v1/disruptions/reset` | `POST` | Clear the active disruption overlay and restore baseline telemetry (rate-limited) |
| `/api/v1/signals/live` | `GET` | Read cached Live World signals (`gdacs`, `open_meteo`, `gdelt`, `portwatch`) & freshness telemetry (`< 10 ms` read-only) |
| `/api/v1/shipments` | `GET` | Read-only shipment summaries with origin country & destination hub metadata |
| `/api/v1/carriers` | `GET` | Read-only carrier catalog for What-If simulation controls |
| `/api/v1/warehouses` | `GET` | Read-only warehouse capacity utilization, shipment counts, and congestion aggregates |

### FastMCP Tools (`src/mcp_server/` — read-only DB boundary)
- `query_supply_chain_sql` (`sqlglot` AST guardrail + bounded retry + `readonly_user`)
- `search_supply_chain_docs` (Hybrid `pgvector` HNSW cosine + `tsvector` GIN fused via RRF `k=60`, active-version filtered, `readonly_user`)
- `predict_shipment_delay` (XGBoost + TreeSHAP)
- `simulate_scenario` (Cost model + XGBoost + SOP tiering, `readonly_user`)
- `optimize_reroute_portfolio` (Constrained HiGHS MILP under budget, carrier, and `<= 90%` hub caps, `readonly_user`)
- `get_live_world_signals` (Cached GDACS, Open-Meteo Marine, GDELT, and IMF PortWatch signals + freshness watermarks, `readonly_user`)

### Local Verification Commands
```bash
make lint                                                      # ruff check .
make test                                                      # pytest
make eval                                                      # 64-case mock benchmark
cd frontend && npm test && npm run typecheck && npm run build  # Vitest + tsc + Vite
cd frontend && npm run test:e2e                                # Playwright Chromium E2E
```

</details>

---

## Project structure

<details>
<summary><strong>Click to expand repository layout</strong></summary>

```text
AI-Supply-Chain-Copilot/
├── .github/workflows/       # ci.yml (backend, frontend, E2E), ingest-signals.yml (3h Live World), keep-warm.yml
├── docs/                    # ARCHITECTURE.md, DEMO_SHOTLIST.md, images/
├── scripts/                 # init_db.sql (PG16 + pgvector HNSW + tsvector), bootstrap.py, ingest_live_signals.py, dev.sh
├── data/                    # generator.py (seed=42) & aligned SLA/SOP playbooks
├── src/
│   ├── core/                # Pydantic Settings v2, logging, tracing, DB engines & schema
│   ├── signals/             # Live World Mode: 4 async keyless fetchers, Haversine overlay, DB repo & freshness
│   ├── rag/                 # Versioned Markdown chunker (650/100), embeddings, hybrid RRF retriever
│   ├── ml/                  # Leakage-free features, XGBoost + MLflow, TreeSHAP, calibration eval
│   ├── mcp_server/          # FastMCP server, 6 Pydantic tools, sqlglot AST guardrail, HiGHS MILP
│   ├── agent/               # LangGraph StateGraph + interrupt() HITL, SSE streaming, Ollama/OpenAI/Demo
│   └── api/                 # FastAPI gateway, sliding-window rate limiter, routes
├── frontend/                # Primary React 19 + TS Control Tower (Vite, Tailwind v4, E2E)
├── ui/                      # Legacy/secondary Streamlit thin client
├── evals/                   # 64-case golden dataset & mock/live multi-model benchmark runner
├── tests/                   # Unit, adversarial SQL, ML, hybrid RAG, MILP, HITL, SSE & boundary tests
├── docker-compose.yml       # Local full stack (PG16 + pgvector, Ollama qwen2.5:7b, MLflow, React)
├── Dockerfile               # Full Python service image
├── Dockerfile.demo          # Slim 512 MB single-container demo image
└── render.yaml              # Render Free blueprint manifest
```

</details>

## License

Released under the [MIT License](LICENSE).
