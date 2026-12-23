# AI Supply Chain Copilot

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Vercel-000000?logo=vercel&logoColor=white)](https://ai-supply-chain-copilot.vercel.app)
[![CI](https://github.com/arkcadia/AI-Supply-Chain-Copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/arkcadia/AI-Supply-Chain-Copilot/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![React 19 + TypeScript](https://img.shields.io/badge/Frontend-React%2019%20%2B%20TS-2D72D2?logo=react&logoColor=white)](frontend/package.json)
[![FastAPI](https://img.shields.io/badge/FastAPI-Gateway-009688?logo=fastapi&logoColor=white)](src/api/main.py)
[![LangGraph + MCP](https://img.shields.io/badge/Agent-LangGraph%20%2B%20FastMCP-7C3AED)](src/agent/graph.py)
[![License: MIT](https://img.shields.io/badge/License-MIT-15803D)](LICENSE)

> **Live Demo:** [ai-supply-chain-copilot.vercel.app](https://ai-supply-chain-copilot.vercel.app) *(React 19 Control Tower on Vercel Hobby · FastAPI + XGBoost/TreeSHAP in zero-cost `DEMO_MODE` on Render Free · PostgreSQL 17 + `pgvector` on Supabase Free — allow ~30s on the first API call if the free container is waking from sleep)*

**Problem:** Supply chain operations teams juggle fragmented ERP shipment tables, opaque delay forecasts, and unstructured SLA/SOP playbooks when ports congest or typhoons hit. **AI Supply Chain Copilot** unifies explainable tabular delay prediction (**XGBoost + TreeSHAP + live PSI drift**), deterministic What-If reroute staging with a persistent **Human-in-the-Loop Approval Ledger**, `pgvector` policy retrieval, and a **guardrailed LangGraph + FastMCP copilot** behind a single React 19 Operations Control Tower.

---

## Live Demo & Control Tower Walkthrough

> **Demo GIF (`PENDING`):** Record a 30–45s walkthrough following [docs/DEMO_SHOTLIST.md](docs/DEMO_SHOTLIST.md) and save to `docs/images/demo-walkthrough.gif`.

![Operations Control Tower Overview](docs/images/control-tower.png)

<details>
<summary><strong>Control Tower UI modules & additional screenshots</strong> (Entity Inspector, Approval Ledger, Hub Network, Streaming Copilot, Legacy Streamlit)</summary>

| Module | Key Capabilities |
| :--- | :--- |
| **Control Tower (`Overview`)** | 4-metric KPI ribbon, severity filters, **Disruption Scenario Injector** (`East Asia Typhoon`, `US-West Port Strike`, `Maritime Chokepoint`, `Q4 Peak Crunch`), live **Model Health & PSI Drift** popover, offline `d3-geo`/`world-atlas` corridor map with clickable hub cross-filtering, and sortable TanStack Table exception queue. |
| **Entity Inspector & Decision Console** | Docked right inspector (labeled *Object View* in UI) showing linked entities (`Supplier -> Hub`), live XGBoost delay probability, top-5 TreeSHAP attribution bars, debounced **Custom Stress-Test** sliders (`POST /api/v1/predict`), 3-column **Reroute Trade-off Matrix** (`POST /api/v1/simulate`) with persistent staging (`POST /api/v1/proposals`), and one-click Copilot escalation. |
| **Approval Ledger (`Approvals`)** | Persistent human-in-the-loop queue (`reroute_proposals`) with status filters, reviewer attribution, decision notes, and atomic `PATCH /api/v1/proposals/{id}` sign-off (`409 Conflict` on stale/concurrent updates). |
| **Hub Network (`Warehouses`)** | Network hub load summary, Recharts utilization bar chart (`85%` Alert / `90%` Overflow thresholds), and per-hub delay/congestion/divert cards. |
| **Copilot Assistant & Logic Audit (`Copilot`)** | Slide-over drawer and full workspace tab (labeled *AIP Assist* in UI) streaming SSE `status`, `tool_result`, `token`, and `done` events from `POST /api/v1/chat/stream` with docked `Tool Trace`, verified `Read-Only SQL`, and `RAG Citations`. |
| **Streamlit UI (`ui/`, Legacy / Secondary)** | Lightweight 3-tab thin client kept for rapid Python-only inspection; **React 19 (`frontend/`) is the primary UI**. |

| Disruption Replay & PSI Drift Monitor | Slide-Over Copilot Drawer (Live SSE) | Warehouse Hub Network |
| :---: | :---: | :---: |
| ![Disruption Replay and PSI Drift Monitor](docs/images/disruption-drift.png) | ![Slide-Over Copilot Drawer](docs/images/aip-assist.png) | ![Warehouse Hub Network](docs/images/warehouses.png) |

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
        Shock["In-Memory Disruption Overlay\n(4 shock presets, non-destructive)"]
        Ledger["Approval Ledger API\n(atomic WHERE status='pending' -> 409)"]
        Agent["LangGraph StateGraph\n(Ollama / OpenAI / Demo Mode · SSE)"]
    end

    subgraph MCP["FastMCP Trust Boundary (:8001 SSE or in-process fallback)"]
        Guard["Layer 1: sqlglot AST Guardrail\n(SELECT-only, 4-table allowlist, LIMIT<=500)"]
        Tools["4 Pydantic v2 Tools\nquery_sql · search_docs · predict · simulate"]
    end

    subgraph Storage["Data & Experiment Layer"]
        RO[("PostgreSQL 16 (Docker) / 17 (Supabase)\nLayer 2: readonly_user\nSELECT-only · read_only=on · 5s timeout")]
        RW[("PostgreSQL RW / SQLite local\nreroute_proposals + pgvector HNSW\n(all-MiniLM-L6-v2 384d, m=16, ef=64)")]
        MLflow["MLflow Tracking (:5000)"]
    end

    React --> Gateway
    Streamlit --> Gateway
    RL --> Ledger --> RW
    RL --> Shock
    Shock --> ML
    ML --> MLflow
    Agent --> Tools
    Tools --> Guard --> RO
    Tools --> RW
    Tools --> ML
```

---

## Benchmarks

### Delay-risk model benchmarks (Baselines, Temporal Split & Calibration)
Evaluated on the deterministic 2,500-shipment dataset (`seed=42`, positive rate `39.76%`, leakage-free features; reproduce with `uv run python -m scripts.evaluate_ml_and_drift`):

| Split | Model | ROC-AUC | F1 | Precision | Recall | Accuracy | Brier | ECE (10-bin) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Stratified 80/20** | Majority Baseline | `0.5000` | `0.0000` | `0.0000` | `0.0000` | `0.6020` | `0.3980` | `0.3980` |
| **Stratified 80/20** | Logistic Regression | `0.9128` | `0.8000` | `0.8398` | `0.7638` | `0.8480` | `0.1125` | `0.0478` |
| **Stratified 80/20** | **XGBoost** | `0.9086` | `0.8156` | `0.8441` | `0.7889` | `0.8580` | `0.1157` | `0.0462` |
| **Temporal 80/20** *(test ≥ 2025-07-12)* | Majority Baseline | `0.5000` | `0.0000` | `0.0000` | `0.0000` | `0.5920` | `0.4080` | `0.4080` |
| **Temporal 80/20** *(test ≥ 2025-07-12)* | Logistic Regression | `0.9187` | `0.7970` | `0.8263` | `0.7696` | `0.8400` | `0.1130` | `0.0452` |
| **Temporal 80/20** *(test ≥ 2025-07-12)* | **XGBoost** | `0.9069` | `0.7758` | `0.7979` | `0.7549` | `0.8220` | `0.1231` | `0.0393` |

> **Why Logistic Regression closely matches XGBoost here:** `data/generator.py` generates labels via a Bernoulli draw over a predominantly log-linear structural logit with one interaction (`port_congestion * is_sea`) and no target leakage (`actual_delivery_date` is generated strictly after target sampling and excluded from `FEATURE_COLUMNS`). XGBoost matches calibration (`ECE 0.0393–0.0462`), leads stratified F1 (`0.8156`), and provides exact TreeSHAP explanations + non-linear capacity for production ERP data.

### Live PSI drift & calibration under disruption presets
Measured via `scripts/evaluate_ml_and_drift.py` (retraining trigger: `max_psi >= 0.25` OR `ECE > 0.08`):

| Disruption Preset | Max PSI | Features Crossing `PSI > 0.20` | Brier (Base → Shock) | Retrain Trigger |
| :--- | ---: | :--- | :---: | :---: |
| `east_asia_typhoon` | `0.7327` | `port_congestion_index`, `weather_risk_index` | `0.0816 → 0.1127` | **Yes** |
| `us_west_port_strike` *(WH-003 only)* | `0.0744` | *(none globally; localized to 1/6 hubs)* | `0.0816 → 0.1218` | No *(slice watch)* |
| `red_sea_reroute` | `1.3599` | `port_congestion_index`, `warehouse_capacity_utilization_pct` | `0.0816 → 0.1037` | **Yes** |
| `peak_season_surge` | `2.6115` | `warehouse_capacity_utilization_pct` (`2.61`), `port_congestion_index` (`1.07`), `weather_risk_index` (`0.33`) | `0.0816 → 0.1264` | **Yes** |

### Copilot evaluation harness (64 golden cases across 9 categories)
- **CI deterministic regression (`--mode mock`, 64 cases across `sql`, `rag`, `ml`, `whatif`, `multi_tool`, `ambiguous`, `refusal`, `adversarial_sql`, `prompt_injection`):** `100.0%` tool routing, `100.0%` SQL execution accuracy, `100.0%` `sqlglot` AST rejection, `100.0%` RAG Recall@5 (`MRR 1.0000`), `100.0%` indirect prompt-injection defense, `100.0%` groundedness (`p50 = 4.2 ms`, `p95 = 9.3 ms`).
- **Live local Ollama multi-model benchmark (`--mode live`, 64 cases, `sentence-transformers/all-MiniLM-L6-v2` hybrid RRF):**
  ```bash
  DYLD_LIBRARY_PATH=.venv/lib/python3.12/site-packages/torch/lib \
    uv run python -m evals.run_benchmark --mode live --models ollama:llama3.1:8b,ollama:qwen2.5:7b
  ```
  | Model | Tool Acc | SQL Valid | SQL Exec Acc | AST Reject | RAG R@5 | RAG MRR | PI Defense | Grounded | p50 / p95 (ms) |
  | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
  | `ollama:qwen2.5:7b` | **`98.4%`** | **`96.0%`** | **`50.0%`** | **`100.0%`** | **`95.5%`** | **`0.9318`** | `50.0%` | **`98.4%`** | `5388.5 / 12940.7` |
  | `ollama:llama3.1:8b` *(after prompt/schema tuning)* | `85.9%` | `96.0%` | `45.5%` | **`100.0%`** | `72.7%` | `0.7273` | **`100.0%`** | `84.4%` | **`3525.7 / 7731.2`** |
  | `ollama:llama3.1:8b` *(baseline before tuning)* | `71.9%` | — | `13.6%` | — | `54.5%` | `0.5455` | — | `45.3%` | `2844.9 / 8042.7` |
  | `ollama:qwen2.5-coder:7b` *(code-tuned, weak `bind_tools`)* | `14.1%` | — | `0.0%` | — | `0.0%` | `0.0000` | — | `14.1%` | `821.5 / 2416.4` |

  > **Takeaways from live evals:** (1) Adding explicit FK join rules, SQL error schema hints, multi-tool guidance, and MiniLM dense embeddings lifted `llama3.1:8b` from `71.9% → 85.9%` Tool Acc, `13.6% → 45.5%` SQL Exec Acc, and `45.3% → 84.4%` Groundedness. (2) `qwen2.5:7b` leads strongly on tool routing (`98.4%`, `100%` on 8/8 `multi_tool` cases) and RAG (`95.5%` R@5, `0.9318` MRR), whereas `llama3.1:8b` is ~1.5× faster and hit `100%` indirect prompt-injection defense (vs. `50%` on `qwen2.5:7b`, reinforcing why `sqlglot` + `readonly_user` defense-in-depth matters). (3) Both models hit `96.0%` valid SQL, while strict result-set `SQL Exec Acc` (`45.5–50.0%`) reflects row-limit / aggregation granularity differences (e.g., returning all rows vs. `LIMIT 3` or extra grouping columns).

### Real reproducible agent trace (`DEMO_MODE=true`)
Captured directly against the seeded local SQLite DB using real `sqlglot` AST validation and `PRAGMA query_only = ON`:

<details>
<summary><strong>Click to inspect exact trace</strong> (Question -> Guardrailed SQL -> Verified Output · 125.8 ms)</summary>

**Reproduce:**
```bash
DEMO_MODE=true USE_HASH_EMBEDDER=true DATABASE_URL=sqlite:///local_dev.db READONLY_DATABASE_URL=sqlite:///local_dev.db \
  uv run python -c "import asyncio, json; from src.agent.graph import SupplyChainCopilotAgent; from src.core.config import Settings; print(json.dumps(asyncio.run(SupplyChainCopilotAgent(settings=Settings(demo_mode=True, use_hash_embedder=True, database_url='sqlite:///local_dev.db', readonly_database_url='sqlite:///local_dev.db')).ainvoke('Which suppliers have the highest delay rate?')).model_dump(), indent=2))"
```

```json
{
  "tools_invoked": ["query_supply_chain_sql"],
  "sql_executed": "SELECT sup.name AS supplier, COUNT(sh.shipment_id) AS delayed_shipments, ROUND(AVG(sh.port_congestion_index), 2) AS avg_port_congestion FROM shipments AS sh JOIN suppliers AS sup ON sh.supplier_id = sup.supplier_id WHERE sh.is_delayed = TRUE GROUP BY sup.supplier_id, sup.name ORDER BY delayed_shipments DESC NULLS FIRST LIMIT 5",
  "answer": "SQL analytics results (read-only verified):\n1. supplier: Shenzhen Volta Components, delayed_shipments: 108, avg_port_congestion: 0.62\n2. supplier: Santos BioMaterials Ltda, delayed_shipments: 107, avg_port_congestion: 0.58\n3. supplier: Mumbai ChemTech Industries, delayed_shipments: 105, avg_port_congestion: 0.58\n4. supplier: Monterrey AutoParts SA, delayed_shipments: 88, avg_port_congestion: 0.58\n5. supplier: Pacific Rim Polymers Ltd, delayed_shipments: 83, avg_port_congestion: 0.6",
  "citations": [],
  "latency_ms": 125.84
}
```

</details>

---

## Design and guardrails

- **Two-layer read-only SQL:** Layer 1 (`src/mcp_server/sql_guardrail.py`) validates every query via `sqlglot` AST (single `SELECT`, blocks DDL/DML and unsafe functions like `pg_sleep`/`dblink`/`pg_read_file`, 4-table allowlist, default `LIMIT 50` / cap `500`). Layer 2 (`scripts/init_db.sql`, `src/core/db.py`) executes strictly via PostgreSQL `readonly_user` (`SELECT`-only, `default_transaction_read_only = on`, `statement_timeout = '5000ms'`; SQLite uses `PRAGMA query_only = ON`).
- **Concrete RAG & ML specs:** Markdown documents (`data/docs/`) are chunked along `##` headings (`max_chars=650`, `overlap_chars=100`, parent `# Title` preserved in `src/rag/chunker.py`), embedded with `sentence-transformers/all-MiniLM-L6-v2` (384-dim L2-normalized; `DeterministicHashEmbedder` fallback in `DEMO_MODE`/CI), and indexed in PostgreSQL with `pgvector` HNSW (`vector_cosine_ops`, `m=16`, `ef_construction=64`, cosine distance `<=>`).
- **Public demo write-endpoint hardening:** State-mutating routes (`POST /api/v1/proposals`, `PATCH /api/v1/proposals/{id}`, `POST /api/v1/disruptions/apply`, `POST /api/v1/disruptions/reset`) enforce per-client sliding-window rate limiting (`429 Too Many Requests` + `Retry-After`) and atomic optimistic concurrency (`WHERE status = 'pending'` -> `409 Conflict` on concurrent/stale approvals).
- **Thin-client & layer boundaries:** `tests/test_ui_and_docs.py` enforces via Python AST that `ui/` never imports DB/ML/agent packages and that `src/` respects strict internal layer boundaries.

---

## Known limitations

1. **Synthetic data distribution:** The 2,500-shipment dataset (`data/generator.py`, `seed=42`) is deterministically generated to provide a reproducible signal; real-world ERP feeds exhibit missing values, schema drift, and noisier label lag.
2. **Hosted Demo Mode vs. Live LLM:** Render Free (`512 MB` RAM) runs with `DEMO_MODE=true` and `USE_HASH_EMBEDDER=true` (omitting PyTorch/Ollama/MLflow) so all tools execute live SQL, RAG, XGBoost+TreeSHAP, and simulations at `$0/mo`, while open-ended LLM synthesis requires local Ollama or `OPENAI_API_KEY`.
3. **Unauthenticated public demo writes:** The public deployment shares a single global `reroute_proposals` ledger and in-memory `DisruptionManager` across visitors. Process-local rate limiting (`429`) and atomic `409 Conflict` checks protect consistency, but production deployments require SSO/JWT auth, RBAC per SOP approval tier, and Redis-backed rate limiting.
4. **Small local LLM SQL granularity:** On live 7B–8B local models (`qwen2.5:7b`, `llama3.1:8b`), SQL syntax/execution validity reaches `96.0%`, while strict reference result-set match (`SQL Exec Acc`) sits at `45.5–50.0%` due to occasional `LIMIT`/grouping mismatches; frontier API models (`LLM_PROVIDER=openai`) can be swapped in via `.env` without code changes.

---

## Quickstart

### Option A — Full local stack with Docker Compose (PostgreSQL 16 + pgvector + Ollama + MLflow)
```bash
docker compose up --build -d
```
Auto-seeds PostgreSQL 16 + `pgvector`, embeds all 10 SLA/SOP playbooks, trains XGBoost, and pulls `llama3.1:8b`. UI runs at `http://localhost:3000` (React Control Tower), `http://localhost:8000/docs` (FastAPI), `http://localhost:5000` (MLflow), and `http://localhost:8501` (legacy Streamlit).

### Option B — Lightweight local dev without Docker (SQLite + FastAPI + React)
```bash
make dev
```
Requires `uv` and Node.js 20+. Bootstraps SQLite + XGBoost and launches FastAPI (`:8000`) + React Control Tower (`:5173`).

### Option C — Free cloud stack ($0/mo: Vercel + Supabase PostgreSQL 17 + Render)
[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/arkcadia/AI-Supply-Chain-Copilot)

- **Frontend:** Vercel Hobby (`frontend/vercel.json`) with `VITE_API_BASE_URL` pointing to Render.
- **Database:** Supabase Free (`PostgreSQL 17 + pgvector` HNSW), kept warm via `.github/workflows/keep-warm.yml`.
- **API & ML:** `render.yaml` + `Dockerfile.demo` (512 MB-safe container with FastAPI, `psycopg[binary]`, XGBoost+TreeSHAP, and `DEMO_MODE=true`).

---

## API and MCP surface

<details>
<summary><strong>Click to expand all 15 FastAPI routes, 4 FastMCP tools, and local dev commands</strong></summary>

### FastAPI Gateway (`src/api/`)
| Endpoint | Method | Purpose |
| :--- | :--- | :--- |
| `/health` | `GET` | Liveness status, active LLM config, and optional DB probe (`?check_db=true`) |
| `/api/v1/predict` | `POST` | Score shipment delay probability and return top-5 TreeSHAP risk drivers |
| `/api/v1/model/info` | `GET` | Active model version, feature columns, and logged training metrics |
| `/api/v1/model/health` | `GET` | Live PSI feature drift diagnostics and calibration telemetry |
| `/api/v1/chat` | `POST` | Run LangGraph copilot and return answer, SQL, citations, and tool trace |
| `/api/v1/chat/stream` | `POST` | Stream live LangGraph tool steps, SQL, citations, and answer chunks over SSE |
| `/api/v1/simulate` | `POST` | Compare baseline vs. alternative carrier/mode cost, delay risk, and SOP approval tier |
| `/api/v1/proposals` | `GET` / `POST` | List or create persisted reroute proposals (rate-limited) |
| `/api/v1/proposals/{id}` | `PATCH` | Approve or reject a pending proposal with atomic `409` concurrency guard (rate-limited) |
| `/api/v1/disruptions` | `GET` | List disruption scenario presets and active shock overlay state |
| `/api/v1/disruptions/apply` | `POST` | Activate a non-destructive disruption scenario overlay (rate-limited) |
| `/api/v1/disruptions/reset` | `POST` | Clear the active disruption overlay and restore baseline telemetry (rate-limited) |
| `/api/v1/shipments` | `GET` | Read-only shipment summaries with origin country & destination hub metadata |
| `/api/v1/carriers` | `GET` | Read-only carrier catalog for What-If simulation controls |
| `/api/v1/warehouses` | `GET` | Read-only warehouse capacity utilization, shipment counts, and congestion aggregates |

### FastMCP Tools (`src/mcp_server/`)
- `query_supply_chain_sql` (`sqlglot` + `readonly_user`)
- `search_supply_chain_docs` (`pgvector` HNSW cosine search)
- `predict_shipment_delay` (XGBoost + TreeSHAP)
- `simulate_scenario` (Cost model + XGBoost + SOP tiering)

### Local Verification Commands
```bash
make lint                                                      # ruff check .
make test                                                      # pytest
make eval                                                      # 18-case mock benchmark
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
├── .github/workflows/       # ci.yml (backend, frontend, E2E) & keep-warm.yml (Supabase)
├── docs/                    # ARCHITECTURE.md, DEMO_SHOTLIST.md, images/
├── scripts/                 # init_db.sql (PG16 + pgvector HNSW), bootstrap.py, dev.sh
├── data/                    # generator.py (seed=42) & 10 aligned SLA/SOP playbooks
├── src/
│   ├── core/                # Pydantic Settings v2, logging, DB engines & schema
│   ├── rag/                 # Markdown chunker (650/100), embeddings, pgvector retriever
│   ├── ml/                  # Leakage-free features, XGBoost + MLflow, TreeSHAP
│   ├── mcp_server/          # FastMCP server, 4 Pydantic tools, sqlglot AST guardrail
│   ├── agent/               # LangGraph StateGraph, SSE streaming, Ollama/OpenAI/Demo LLM
│   └── api/                 # FastAPI gateway, sliding-window rate limiter, routes
├── frontend/                # Primary React 19 + TS Control Tower (Vite, Tailwind v4, E2E)
├── ui/                      # Legacy/secondary Streamlit thin client
├── evals/                   # Golden evaluation dataset & mock/live benchmark runner
├── tests/                   # Unit, adversarial SQL, ML, MCP, SSE, concurrency & boundary tests
├── docker-compose.yml       # Local full stack (PG16 + pgvector, Ollama, MLflow, React)
├── Dockerfile               # Full Python service image
├── Dockerfile.demo          # Slim 512 MB single-container demo image
└── render.yaml              # Render Free blueprint manifest
```

</details>

## License

Released under the [MIT License](LICENSE).
