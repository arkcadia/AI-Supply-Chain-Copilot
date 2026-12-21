# AI Supply Chain Copilot

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Vercel-000000?logo=vercel&logoColor=white)](https://ai-supply-chain-copilot.vercel.app)
[![CI](https://github.com/arkcadia/AI-Supply-Chain-Copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/arkcadia/AI-Supply-Chain-Copilot/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![React 19 + TypeScript](https://img.shields.io/badge/Frontend-React%2019%20%2B%20TS-2D72D2?logo=react&logoColor=white)](frontend/package.json)
[![FastAPI](https://img.shields.io/badge/FastAPI-Gateway-009688?logo=fastapi&logoColor=white)](src/api/main.py)
[![LangGraph + MCP](https://img.shields.io/badge/Agent-LangGraph%20%2B%20FastMCP-7C3AED)](src/agent/graph.py)
[![License: MIT](https://img.shields.io/badge/License-MIT-15803D)](LICENSE)

> **Live Demo:** [ai-supply-chain-copilot.vercel.app](https://ai-supply-chain-copilot.vercel.app) *(React Control Tower on Vercel Edge · FastAPI + XGBoost/TreeSHAP on Render Free · PostgreSQL 17 + `pgvector` on Supabase — allow ~30 s on the first API call if the free container is waking from sleep)*

AI Supply Chain Copilot is a local-first supply chain operations control tower and decision-support system. It pairs a high-density React Operations Control Tower with tabular delay-risk prediction (XGBoost, TreeSHAP, MLflow), live PSI feature drift monitoring, persistent human-in-the-loop reroute approvals, document retrieval over PostgreSQL and `pgvector`, a guardrailed FastMCP tool server, and a streaming LangGraph agent behind a FastAPI gateway. Everything runs locally via a single command (`docker compose up --build -d` or `make dev`), with optional environment overrides for OpenAI-compatible LLM endpoints.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for detailed engineering decisions and trade-offs.

## System architecture

```text
+-------------------------------------------------------------------+
|      React Control Tower UI (:3000)  |  Streamlit Web UI (:8501)  |
|  (Corridor Map | Object View + SHAP | Approvals | AIP Assist SSE) |
+---------------------------------+---------------------------------+
                                  | HTTP/REST (thin clients only)
                                  v
+-------------------------------------------------------------------+
|                     FastAPI Gateway Service                       |
|  /health | /api/v1/predict | /api/v1/chat | /api/v1/simulate      |
|  /api/v1/shipments | /api/v1/carriers | /api/v1/warehouses        |
+-------------------+-----------------------------+-----------------+
                    |                             |
                    | Direct ML Inference         | LangGraph StateGraph
                    v                             v
          +-------------------+        +---------------------+
          |  XGBoost + SHAP   |        |  LangGraph Copilot  |
          |  (MLflow Model)   |        |  (Ollama Local LLM) |
          +-------------------+        +----------+----------+
                                                  | MCP Protocol (SSE/stdio)
                                                  v
                                       +---------------------+
                                       |  FastMCP Server     |
                                       |  1. query_sql (RO)  |
                                       |  2. search_docs     |
                                       |  3. predict_delay   |
                                       |  4. simulate_whatif |
                                       +----+------------+---+
                                            |            |
                          +-----------------+            +-----------------+
                          v                                                v
          +-------------------------------+                +-----------------------+
          |  PostgreSQL 16 + pgvector     |                |  MLflow Tracking      |
          |  - Relational Supply Chain DB |                |  - Experiments & Runs |
          |  - 384-dim SLA Embeddings     |                |  - Model Artifacts    |
          |  - Dedicated `readonly_user`  |                +-----------------------+
          +-------------------------------+
```

## Operations Control Tower UI

The primary frontend (`frontend/`) is a React 19 + TypeScript + Tailwind CSS v4 operational workbench built for dense decision workflows (dark graphite default with a one-click light theme toggle, compact `48px` workspace rail, tabular monospace telemetry, and zero third-party map tiles):

![Operations Control Tower Overview](docs/images/control-tower.png)

| Module | Key Capabilities |
| :--- | :--- |
| **Control Tower (`Overview`)** | Compact 4-metric KPI ribbon (`Congested Corridors`, `Delayed Shipments`, `Peak Hub Utilization`, `Carrier Network`), top-bar severity filters (`All Objects`, `Critical`, `Elevated`, `Nominal`), **Disruption Scenario Injector** (`East Asia Typhoon`, `US-West Port Strike`, `Maritime Chokepoint`, `Q4 Peak Crunch`), interactive **Model Health & PSI Drift** popover, offline `d3-geo` / `world-atlas` corridor map with clickable hub cross-filtering, and a sortable TanStack Table exception queue. |
| **Ontology Object View & Decision Console** | Docked right inspector showing linked entities (`Supplier -> Hub`), live XGBoost delay probability, top-5 TreeSHAP diverging attribution bars, a debounced **Custom Stress-Test** slider workbench wired to `POST /api/v1/predict`, a 3-column **Action Proposal · Reroute** trade-off matrix (`POST /api/v1/simulate`) with persistent proposal staging (`POST /api/v1/proposals`), and one-click `Ask Copilot about <shipment_id>` escalation. |
| **Approval Ledger (`Approvals`)** | Persistent human-in-the-loop action queue backed by the `reroute_proposals` table with status filters (`All`, `Pending`, `Approved`, `Rejected`), reviewer attribution, optional decision notes, and `PATCH /api/v1/proposals/{id}` sign-off with conflict protection. |
| **Hub Network (`Warehouses`)** | Network-wide hub load summary strip, Recharts utilization bar chart with `85%` Alert and `90%` Overflow thresholds, and per-hub object cards with delay rates, average port congestion, and overflow divert targets. |
| **AIP Assist & Logic Audit (`Copilot`)** | Available both as a slide-over drawer over the Control Tower and as a full workspace tab, streaming real-time SSE `status`, `tool_result`, `token`, and `done` events from `POST /api/v1/chat/stream` into a docked **Logic Provenance & Audit** inspector (`Tool Trace`, verified `Read-Only SQL`, `RAG Citations`). |

| Disruption Replay & PSI Drift Monitor | Slide-Over AIP Assist (Live SSE) |
| :---: | :---: |
| ![Disruption Replay and PSI Drift Monitor](docs/images/disruption-drift.png) | ![Slide-Over AIP Assist Drawer](docs/images/aip-assist.png) |

| Warehouse Hub Network |
| :---: |
| ![Warehouse Hub Network](docs/images/warehouses.png) |

### Frontend tech stack

| Layer | Technologies |
| :--- | :--- |
| **Core & Build** | React 19, TypeScript 5.8, Vite 6 |
| **Styling & Icons** | Tailwind CSS v4 (dark/light design tokens), Lucide React, Inter & JetBrains Mono |
| **Data & Streaming** | TanStack Query v5, TanStack Table v8, typed Fetch API + Server-Sent Events (SSE) |
| **Visualization & Map** | `d3-geo`, `topojson-client`, `world-atlas` (offline vector map), Recharts |
| **Testing** | Vitest 5, React Testing Library (`jsdom`), Playwright Chromium E2E |
| **Hosting & Proxy** | Vercel Edge SPA (`frontend/vercel.json`), Nginx unbuffered SSE proxy (`frontend/nginx.conf`) |

## Design and guardrails

### Two-layer read-only SQL

Text-to-SQL queries go through two independent enforcement layers before touching PostgreSQL:

1. `sqlglot` AST validation (`src/mcp_server/sql_guardrail.py`) parses the query and rejects multi-statements, non-`SELECT` statements, write or DDL sub-expressions (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `GRANT`, `COPY`, `SELECT INTO`), unsafe PostgreSQL functions (`pg_sleep`, `dblink`, `pg_read_file`), and tables outside the domain allowlist. Queries without a `LIMIT` receive `LIMIT 50`, and explicit limits are capped at `500`.
2. Database role isolation (`scripts/init_db.sql`, `src/core/db.py`) runs Text-to-SQL exclusively through the `readonly_user` PostgreSQL role with `SELECT`-only table grants, `default_transaction_read_only = on`, and `statement_timeout = '5000ms'`.

### Service boundaries and schema validation

Pydantic v2 models validate every FastAPI request/response and every FastMCP tool boundary. Both frontends — the React Operations Control Tower (`frontend/`) and the Streamlit UI (`ui/app.py`, `ui/api_client.py`) — communicate exclusively with FastAPI over HTTP; an AST import test in `tests/test_ui_and_docs.py` verifies that `ui/` never imports SQLAlchemy, ML, or agent packages directly.

### Tabular ML, explainability, and RAG

A deterministic data generator (`data/generator.py`, `seed=42`) builds 4 relational tables (12 suppliers, 8 carriers, 6 warehouses, 2,500 shipments) and 10 aligned Markdown SLAs, SOPs, and disruption playbooks (`data/docs/`). An XGBoost classifier trains on leakage-free features, logs parameters, metrics, and model artifacts to MLflow, and returns top-5 TreeSHAP contributions per prediction (`src/ml/predict.py`). Markdown documents are split with parent-heading context preserved (`src/rag/chunker.py`), embedded locally as 384-dim vectors, and queried via `pgvector` HNSW cosine distance (`src/rag/retriever.py`).

### Agent orchestration and non-regression testing

The LangGraph `StateGraph` (`src/agent/graph.py`) connects to the FastMCP server through `langchain-mcp-adapters`, caps tool-loop iterations, captures structured tool errors cleanly, streams live SSE updates (`POST /api/v1/chat/stream`), and returns grounded answers with `tools_invoked`, `tool_trace`, `sql_executed`, `citations`, and `latency_ms`. GitHub Actions CI (`.github/workflows/ci.yml`) runs three parallel jobs: `quality-and-evals` (`ruff`, 53 `pytest` tests including adversarial SQL payloads and mocked multi-tool routing, an ML training smoke check with `ROC-AUC > 0.78`, the 18-case evaluation benchmark with per-category breakdown and JSON export, and `docker compose config`), `frontend-ci` (19 Vitest unit/component tests + TypeScript/Vite build), and `frontend-e2e` (6 Playwright Chromium end-to-end tests).

## API and MCP surface

### FastAPI gateway

| Endpoint | Method | Purpose |
| :--- | :--- | :--- |
| `/health` | `GET` | Liveness status, active LLM config, and optional DB probe (`?check_db=true`) |
| `/api/v1/predict` | `POST` | Score shipment delay probability and return top-5 SHAP risk drivers |
| `/api/v1/model/info` | `GET` | Active model version, feature columns, and logged training metrics |
| `/api/v1/model/health` | `GET` | Live Population Stability Index (PSI) feature drift diagnostics and calibration telemetry |
| `/api/v1/chat` | `POST` | Run the LangGraph copilot and return answer, SQL, citations, and tool trace |
| `/api/v1/chat/stream` | `POST` | Stream live LangGraph tool steps, SQL, citations, and answer chunks over SSE |
| `/api/v1/simulate` | `POST` | Compare baseline vs. alternative carrier/mode cost, delay risk, and SOP approval tier |
| `/api/v1/proposals` | `GET` / `POST` | List or create persisted reroute proposals backed by deterministic simulation |
| `/api/v1/proposals/{id}` | `PATCH` | Approve or reject a pending reroute proposal with operator attribution and audit timestamp |
| `/api/v1/disruptions` | `GET` | List disruption scenario presets and active shock overlay state |
| `/api/v1/disruptions/apply` | `POST` | Activate a non-destructive disruption scenario overlay over live telemetry |
| `/api/v1/disruptions/reset` | `POST` | Clear the active disruption overlay and restore baseline telemetry |
| `/api/v1/shipments` | `GET` | Read-only shipment summaries with origin country & destination hub metadata |
| `/api/v1/carriers` | `GET` | Read-only carrier catalog for What-If simulation controls |
| `/api/v1/warehouses` | `GET` | Read-only warehouse capacity utilization, shipment counts, and congestion aggregates |

### FastMCP tools

| Tool | Backed by | Description |
| :--- | :--- | :--- |
| `query_supply_chain_sql` | `sqlglot` + `readonly_user` | Runs sanitized read-only `SELECT` queries over the supply chain schema |
| `search_supply_chain_docs` | `pgvector` cosine search | Retrieves ranked SLA/SOP/playbook excerpts with exact source filenames |
| `predict_shipment_delay` | XGBoost + TreeSHAP | Predicts delay probability, risk tier, and top-5 SHAP factors |
| `simulate_scenario` | Cost model + XGBoost | Evaluates a carrier or transport-mode switch and assigns the SOP approval tier |

## Quickstart

### Option A — Full stack with Docker Compose (1 command)

Requires Docker and Docker Compose v2. No `.env` setup or external API keys are needed:

```bash
docker compose up --build -d
```

On first boot, the `bootstrap` and `ollama_init` init containers automatically seed PostgreSQL + `pgvector`, embed all 10 SLA/SOP playbooks, train the XGBoost model, and pull the local Ollama model (`llama3.1:8b`). Subsequent startups detect existing data/artifacts and skip directly to serving.

### Option B — Local dev without Docker (1 command)

Requires `uv` and Node.js 20+:

```bash
make dev
```

`make dev` (`scripts/dev.sh`) automatically creates a local SQLite `.env` if missing, installs Python/frontend dependencies when needed, runs the idempotent `scripts/bootstrap.py` initializer, and starts both **FastAPI (`:8000`)** and the **React Control Tower (`:5173`)** together in one terminal (`Ctrl+C` stops both).

### Option C — Free cloud stack on Vercel + Supabase + Render ($0/mo)

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/arkcadia/AI-Supply-Chain-Copilot)

- **Frontend (Vercel Hobby):** Deploy `frontend/` with `VITE_API_BASE_URL` pointing at the FastAPI container (`frontend/vercel.json` handles SPA rewrites).
- **Database (Supabase Free):** PostgreSQL 17 + `pgvector` HNSW index hosting all 6 relational/vector tables with Row Level Security enabled to lock down public PostgREST access. `.github/workflows/keep-warm.yml` pings `/health?check_db=true` every 3 days to prevent free-tier auto-pause.
- **API & ML Inference (Render Free):** `render.yaml` and `Dockerfile.demo` package FastAPI, `psycopg[binary]`, XGBoost + TreeSHAP, and zero-cost deterministic tool-backed Demo Mode (`DEMO_MODE=true`) into a 512 MB-safe container, connecting natively to Supabase when `DATABASE_URL` / `READONLY_DATABASE_URL` are set (or falling back to a pre-seeded SQLite DB if unset). Every interactive feature works out of the box, with optional `OPENAI_API_KEY` override.

| Service | Local URL | Purpose |
| :--- | :--- | :--- |
| Control Tower Web UI | `http://localhost:3000` (Docker) / `http://localhost:5173` (`make dev`) | React Operations Control Tower (Corridor Map, Object View + TreeSHAP, Stress-Test, Approval Ledger, Hub Network, Disruption Replay, AIP Assist) |
| Streamlit UI | `http://localhost:8501` | Copilot Chat, Delay Risk & SHAP Inspector, What-If Simulator |
| FastAPI Docs | `http://localhost:8000/docs` | OpenAPI / Swagger gateway |
| FastMCP Server | `http://localhost:8001/sse` | MCP tool server (SSE transport) |
| MLflow UI | `http://localhost:5000` | Experiment metrics, parameters, and model artifacts |

## Local development

Individual task targets remain available in `Makefile` when working on specific layers:

```bash
make dev                     # One-command local bootstrap + FastAPI (:8000) + React UI (:5173)
make bootstrap               # Idempotently seed DB, ingest RAG docs, and train XGBoost
make lint                    # Run ruff check .
make test                    # Run full pytest suite
make eval                    # Run 18-case non-regression benchmark (mock mode)
cd frontend && npm test && npm run typecheck && npm run build  # Frontend unit tests, tsc, and build
cd frontend && npm run test:e2e                                # Playwright Chromium E2E tests
```

To use an OpenAI-compatible provider instead of Ollama, set `LLM_PROVIDER=openai`, `OPENAI_API_BASE`, `OPENAI_API_KEY`, and `OPENAI_MODEL` in `.env`.

## Benchmarks

### XGBoost delay-risk model

Evaluated on the deterministic 2,500-shipment dataset (`seed=42`, stratified 80/20 split):

| Metric | Score |
| :--- | ---: |
| ROC-AUC | 0.9083 |
| F1 Score | 0.7979 |
| Precision | 0.8475 |
| Recall | 0.7538 |
| Accuracy | 0.8480 |
| Brier Score | 0.1154 |

### Copilot evaluation harness

`evals/run_benchmark.py` runs 18 golden prompts (`evals/golden_dataset.json`) across SQL analytics, RAG retrieval, ML scoring, What-If simulation, multi-tool routing, and out-of-scope or DDL refusal cases. CI executes it in `--mode mock` as a deterministic orchestration regression check (verifying tool routing, SQL guardrails, citation propagation, and schema compliance without requiring a live GPU/LLM). Run `uv run python -m evals.run_benchmark --mode live` against a running Ollama and PostgreSQL stack to measure real LLM tool-selection accuracy, SQL validity, groundedness, and p50/p95 latency into `evals/latest_report.md`.

## Project structure

```text
AI-Supply-Chain-Copilot/
├── .github/workflows/
│   ├── ci.yml                    # Ruff, pytest, ML smoke, evals, compose, Vitest, Playwright E2E
│   └── keep-warm.yml             # Scheduled /health?check_db=true ping to keep Supabase Free warm
├── docs/
│   ├── ARCHITECTURE.md           # System boundaries, SQL guardrails, PSI drift & design trade-offs
│   └── images/                   # Retina UI screenshots embedded in README
├── scripts/
│   ├── init_db.sql               # PostgreSQL 16 + pgvector schema, reroute_proposals & readonly_user
│   ├── bootstrap.py              # Shared idempotent DB seed + RAG ingest + XGBoost bootstrapper
│   └── dev.sh                    # One-command local dev launcher (`make dev`)
├── data/
│   ├── generator.py              # Deterministic (seed=42) relational DB + RAG docs generator
│   └── docs/                     # 10 aligned SLA contracts, SOPs, and disruption playbooks
├── src/
│   ├── core/                     # Pydantic Settings v2, logging, DB engines & SQLAlchemy schema
│   ├── rag/                      # Contextual Markdown chunker, local embeddings, pgvector search
│   ├── ml/                       # Leakage-free features, XGBoost + MLflow training, TreeSHAP
│   ├── mcp_server/               # FastMCP server, 4 Pydantic tools, sqlglot AST guardrail
│   ├── agent/                    # LangGraph StateGraph, SSE event streaming, Ollama/OpenAI adapters
│   └── api/                      # FastAPI gateway (predict, health/drift, SSE chat, proposals, disruptions)
├── frontend/
│   ├── Dockerfile                # Multi-stage Vite build -> Nginx reverse proxy (:3000)
│   ├── nginx.conf                # Hardened SPA & unbuffered SSE /api + /health proxy config
│   ├── vercel.json               # Vercel SPA catch-all rewrite configuration
│   ├── e2e/                      # Playwright Chromium end-to-end test suite
│   └── src/                      # React 19 + TS Control Tower (Map, Object View, Approvals, Hubs, AIP)
├── ui/
│   ├── api_client.py             # Thin REST client calling FastAPI exclusively
│   └── app.py                    # 3-tab Streamlit web interface
├── evals/
│   ├── golden_dataset.json       # 18 evaluation prompts (SQL, RAG, ML, What-If, Refusal)
│   └── run_benchmark.py          # Mock CI regression check, category breakdown, JSON & live runner
├── tests/                        # 53 unit, adversarial SQL, ML, MCP, SSE, proposals, drift & deploy tests
├── docker-compose.yml            # Self-bootstrapping local-first stack (`docker compose up --build -d`)
├── Dockerfile                    # Full Python service image (API, MCP, MLflow, Streamlit)
├── Dockerfile.demo               # Slim single-container demo image (React SPA + FastAPI + XGBoost/SHAP)
├── render.yaml                   # 1-click free-tier Render Blueprint deployment manifest
├── LICENSE                       # MIT License
├── Makefile
└── pyproject.toml
```

## License

Released under the [MIT License](LICENSE).
