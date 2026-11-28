# AI Supply Chain Copilot — Technical Specification

## 1. Project Overview
**AI Supply Chain Copilot** is a self-contained, portfolio-grade AI/ML engineering project demonstrating how to combine classical tabular ML (**XGBoost + SHAP**), standardized tool protocols (**MCP**), agentic orchestration (**LangGraph**), and **pgvector RAG** over a unified supply chain domain.

**Design Philosophy:**
- **Portfolio-first, not bloated B2B:** Clean, readable, well-tested code with zero external paid API dependencies by default.
- **100% Local & Reproducible:** Runs locally via Docker Compose using **Ollama** (local LLM) and lightweight local embeddings (`sentence-transformers`), with environment variables to optionally swap in any OpenAI-compatible endpoint.
- **Real Engineering Guardrails:** Two-layer read-only SQL enforcement, Pydantic schema validation on every tool boundary, MLflow model versioning, automated CI, and an LLM non-regression benchmark.

---

## 2. System Architecture

```text
+-------------------------------------------------------------------+
|                     Streamlit Portfolio UI                        |
|   (Chat Copilot | SHAP Delay Inspector | What-If Scenario Sim)    |
+---------------------------------+---------------------------------+
                                  | HTTP (REST)
                                  v
+-------------------------------------------------------------------+
|                     FastAPI Gateway Service                       |
|   /health  |  /api/v1/predict  |  /api/v1/chat  |  /api/v1/sim    |
+-------------------+-----------------------------+-----------------+
                    |                             |
                    | Direct ML Inference         | LangGraph Agent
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
          |  - Relational Supply Chain DB |                |  - Model Registry     |
          |  - Vector Embeddings (SLAs)   |                |  - Artifacts & Params |
          |  - Dedicated `readonly_user`  |                +-----------------------+
          +-------------------------------+
```

---

## 3. Tech Stack & Conventions
- **Language:** Python 3.11+
- **Package Manager:** `uv` (or standard `pip` + `pyproject.toml`)
- **API & Validation:** FastAPI, Pydantic v2
- **ML & Explainability:** XGBoost, scikit-learn, SHAP, MLflow
- **Agent & Tools:** LangGraph, `mcp` / `fastmcp`, `langchain-mcp-adapters`, `sqlglot`
- **LLM & Embeddings:** Ollama (default model: `llama3.1:8b` or `qwen2.5:7b` via env var `OLLAMA_MODEL`) + `sentence-transformers/all-MiniLM-L6-v2` (384-dim)
- **Database:** PostgreSQL 16 with `pgvector` extension (`psycopg` / `SQLAlchemy`)
- **UI:** Streamlit (thin client calling FastAPI)
- **Quality & CI:** `ruff` (lint + format), `pytest`, GitHub Actions, Docker Compose

---

## 4. Repository Structure
```text
ai-supply-chain-copilot/
├── .github/workflows/ci.yml
├── data/
│   ├── generator.py              # Deterministic synthetic DB + RAG docs generator
│   └── docs/                     # Generated SLA, SOP, and disruption playbook .md files
├── src/
│   ├── core/                     # Config (Pydantic Settings), logging, DB connections
│   ├── ml/                       # Feature engineering, XGBoost training, SHAP, MLflow
│   ├── rag/                      # Document chunking, local embeddings, pgvector ingestion
│   ├── mcp_server/               # FastMCP server + 4 tools + sqlglot guardrails
│   ├── agent/                    # LangGraph state graph, Ollama client, MCP adapter
│   └── api/                      # FastAPI app, routers, Pydantic request/response schemas
├── ui/
│   └── app.py                    # Thin Streamlit portfolio interface
├── evals/
│   ├── golden_dataset.json       # Curated evaluation cases (SQL, RAG, ML, What-If)
│   └── run_benchmark.py          # Non-regression benchmark (accuracy, groundedness, p95)
├── tests/                        # Unit, integration, guardrail, and mocked agent tests
├── docker-compose.yml
├── Dockerfile
├── Makefile
├── pyproject.toml
├── SPEC.md
├── TEAMWORK.md
├── PROGRESS.md
└── README.md
```

---

## 5. Domain Data & Guardrails Design

### 5.1 Synthetic Relational Schema (Seeded with `seed=42`)
1. `suppliers` (`supplier_id`, `name`, `country`, `reliability_score`, `avg_lead_time_days`, `tier`)
2. `carriers` (`carrier_id`, `name`, `mode` [Air/Sea/Road/Rail], `base_cost_per_kg`, `on_time_rate`)
3. `warehouses` (`warehouse_id`, `name`, `region`, `capacity_utilization_pct`)
4. `shipments` (`shipment_id`, `supplier_id`, `carrier_id`, `warehouse_id`, `order_date`, `promised_delivery_date`, `actual_delivery_date`, `weight_kg`, `shipping_cost_usd`, `distance_km`, `weather_risk_index`, `port_congestion_index`, `is_delayed` [bool target])
   - Generate ~2,500 realistic rows with engineered signal (e.g., high `port_congestion_index` + Sea mode + low supplier reliability strongly increases `is_delayed`) so XGBoost achieves strong, realistic ROC-AUC (~0.82–0.90) without trivial leakage.

### 5.2 Synthetic RAG Knowledge Base (Aligned with DB Entities)
Generate 8–10 Markdown documents stored in `data/docs/` and embedded into a `document_chunks` table (`id`, `source_file`, `title`, `content`, `embedding vector(384)`):
- Supplier SLA contracts referencing exact supplier names from the DB (penalty clauses, expedited shipping rules).
- Carrier Incoterms & customs clearance SOPs.
- Port congestion & weather disruption playbooks.

### 5.3 Non-Negotiable Security & Guardrails
- **Two-Layer Read-Only SQL:**
  1. **AST Validation (`sqlglot`):** Parse SQL, reject anything other than a single `SELECT` statement (block `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `GRANT`, `COPY`, multi-statements). Auto-inject `LIMIT 50` if no limit is present.
  2. **DB Role Isolation:** Execute Text-to-SQL queries exclusively via a dedicated PostgreSQL role `readonly_user` with `SELECT`-only privileges and `SET statement_timeout = '5000ms'`.
- **Schema Validation:** Every MCP tool input and output is strictly validated with Pydantic v2 models.

---

## 6. Milestone Roadmap

### Milestone 0 — Repo Bootstrap & Infrastructure (`feat/m0-infra-bootstrap`)
- Initialize `pyproject.toml`, `Makefile`, `.env.example`, `.gitignore`, `Dockerfile`, and `docker-compose.yml` (services: `postgres` with `pgvector`, `mlflow`, `ollama`, `mcp_server`, `api`, `ui`).
- Configure `ruff` and `pytest`.
- Create `src/core/config.py` and a basic FastAPI `/health` endpoint.
- **Verification:** `ruff check .`, `pytest`, and `docker compose config` pass cleanly.

### Milestone 1 — Synthetic Data & RAG Ingestion (`feat/m1-data-and-rag`)
- Create SQL schema initialization script (tables, `pgvector` extension, `readonly_user` role).
- Build `data/generator.py` (deterministic `seed=42`) to generate relational data and aligned Markdown SLA/SOP documents.
- Build `src/rag/ingest.py` to chunk Markdown docs, embed with `all-MiniLM-L6-v2`, and store in `document_chunks`.
- Add `make seed` command.
- **Verification:** Unit tests verify deterministic data generation, schema constraints, and `readonly_user` permission denial on `INSERT`/`DROP`.

### Milestone 2 — ML Pipeline (XGBoost + SHAP + MLflow) (`feat/m2-ml-pipeline`)
- Build `src/ml/train.py`: feature pipeline, train/test split, XGBoost classifier, metrics logging (ROC-AUC, F1, Precision, Recall), and model artifact logging to MLflow.
- Build `src/ml/predict.py`: loads trained model, computes delay probability, and returns top-5 **SHAP** feature contributions per prediction.
- Expose `POST /api/v1/predict` in FastAPI with Pydantic schemas.
- **Verification:** Training runs cleanly (`make train`), ROC-AUC > 0.78, `/api/v1/predict` returns valid probability + SHAP breakdown, `pytest` passes.

### Milestone 3 — MCP Server & Guardrailed Tools (`feat/m3-mcp-server`)
- Implement `src/mcp_server/server.py` using `FastMCP` exposing 4 standardized tools:
  1. `query_supply_chain_sql(sql: str)` — `sqlglot` AST check + `readonly_user` execution.
  2. `search_supply_chain_docs(query: str, top_k: int = 4)` — `pgvector` cosine similarity search returning text + source citations.
  3. `predict_shipment_delay(features: ShipmentFeatures)` — calls the XGBoost + SHAP service.
  4. `simulate_scenario(shipment_id: str, new_carrier_id: str | None, new_mode: str | None)` — runs deterministic cost delta + XGBoost what-if delay probability & SHAP comparison.
- **Verification:** Unit tests for all 4 tools, including adversarial SQL injection / DDL rejection tests.

### Milestone 4 — LangGraph Copilot Agent & Chat API (`feat/m4-langgraph-agent`)
- Build `src/agent/graph.py` using LangGraph connected to the FastMCP server via MCP client adapters and backed by local **Ollama**.
- Enforce structured responses: answer text, tools invoked, SQL executed (if any), document citations, and latency (ms).
- Expose `POST /api/v1/chat` and `POST /api/v1/simulate` in FastAPI.
- **Verification:** Integration tests with mocked LLM verify multi-tool routing, schema compliance, and graceful error handling.

### Milestone 5 — Evaluation Benchmark & GitHub Actions CI (`feat/m5-evals-and-ci`)
- Create `evals/golden_dataset.json` (15–20 realistic prompts spanning SQL, RAG, ML scoring, What-If simulation, and out-of-scope refusal).
- Build `evals/run_benchmark.py` measuring: tool-selection accuracy, SQL execution validity, groundedness/hallucination rate (citation & fact check), and p50/p95 latency; outputs a Markdown report (`evals/latest_report.md`).
- Configure `.github/workflows/ci.yml` running `ruff`, `pytest` (unit + guardrail + mocked agent tests), and ML smoke test on every push and PR.
- **Verification:** All CI steps pass locally; benchmark runner executes cleanly in dry-run/mock mode and live Ollama mode.

### Milestone 6 — Streamlit Portfolio UI & Documentation Polish (`feat/m6-ui-and-docs`)
- Build `ui/app.py` (thin Streamlit app calling FastAPI) with 3 clean tabs:
  1. **Copilot Chat** (displays answer, tool trace, SQL query, and RAG citations).
  2. **Delay Risk & SHAP Inspector** (select a shipment or input features, visualize SHAP feature impact).
  3. **What-If Scenario Simulator** (compare baseline vs. alternative carrier/mode cost & delay risk).
- Write a crisp, recruiter-ready `README.md` (architecture diagram, key engineering highlights, 3-command Docker quickstart, benchmark summary, and project structure).
- **Verification:** Full `ruff` + `pytest` pass, clean `docker compose up` verification, final PR merged to `main`.