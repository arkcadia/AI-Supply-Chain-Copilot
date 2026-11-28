# AI Supply Chain Copilot

[![CI](https://github.com/arkcadia/AI-Supply-Chain-Copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/arkcadia/AI-Supply-Chain-Copilot/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-Gateway-009688?logo=fastapi&logoColor=white)](src/api/main.py)
[![LangGraph + MCP](https://img.shields.io/badge/Agent-LangGraph%20%2B%20FastMCP-7C3AED)](src/agent/graph.py)
[![Local-First](https://img.shields.io/badge/LLM-Ollama%20Local--First-111827)](docker-compose.yml)

**AI Supply Chain Copilot** is a self-contained, local-first supply chain analytics and decision-support application combining tabular machine learning (**XGBoost + TreeSHAP + MLflow**), standardized tool protocols (**FastMCP**), agentic orchestration (**LangGraph + Ollama**), and **pgvector RAG** over a unified global logistics domain.

---

## System Architecture

```text
+-------------------------------------------------------------------+
|                        Streamlit Web UI                           |
|   (Copilot Chat | Delay Risk & SHAP Inspector | What-If Sim)      |
+---------------------------------+---------------------------------+
                                  | HTTP (REST only — strictly thin UI)
                                  v
+-------------------------------------------------------------------+
|                     FastAPI Gateway Service                       |
|  /health | /api/v1/predict | /api/v1/chat | /api/v1/simulate      |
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

---

## Key Engineering Highlights

- **Two-Layer Read-Only SQL Security:**
  1. **Layer 1 (`sqlglot` AST Guardrail):** Parses every SQL query into an AST, rejects multi-statements, non-`SELECT` statements, write/DDL sub-expressions (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `GRANT`, `COPY`, `SELECT INTO`), dangerous PostgreSQL functions (`pg_sleep`, `dblink`, `pg_read_file`), and non-allowlisted tables; automatically injects `LIMIT 50` (hard-capped at 500).
  2. **Layer 2 (PostgreSQL Role Isolation):** Executes Text-to-SQL exclusively through `readonly_user` with `SELECT`-only privileges, `default_transaction_read_only = on`, and `statement_timeout = '5000ms'`.
- **Leakage-Free Tabular ML + Explainability:** Deterministic (`seed=42`) 2,500-shipment generator with realistic operational signal (port congestion x Sea mode, weather risk, supplier reliability, carrier on-time rate, warehouse utilization). Trains an **XGBoost** classifier logged to **MLflow** and explains every score with **TreeSHAP** top-5 feature attributions.
- **Contextual Markdown RAG (`pgvector`):** 10 supplier SLAs, Incoterms SOPs, and disruption playbooks referencing exact DB entities, chunked with parent-heading context preservation, embedded locally via `sentence-transformers/all-MiniLM-L6-v2` (384-dim), and indexed with `pgvector` HNSW cosine similarity.
- **Standardized MCP & Agentic Guardrails:** Exposes all 4 tools over **FastMCP** (SSE/stdio) with strict Pydantic v2 I/O contracts and connects to **LangGraph** via `langchain-mcp-adapters`. Supports **Ollama** out of the box (zero paid API keys) with env-var switching to any OpenAI-compatible endpoint.
- **Automated Non-Regression Evaluation & CI:** Curated 18-case golden benchmark (`evals/golden_dataset.json`) measuring tool-selection accuracy, SQL execution validity, groundedness/hallucination rate, and p50/p95 latency, enforced automatically on push/PR via GitHub Actions.

---

## 3-Command Docker Quickstart

> **Prerequisites:** Docker + Docker Compose v2 (no paid API keys required).

```bash
# 1. Copy local-first environment defaults
cp .env.example .env

# 2. Build and launch PostgreSQL+pgvector, MLflow, Ollama, FastMCP, FastAPI, and Streamlit
docker compose up --build -d

# 3. Seed relational DB + pgvector SLA docs, train XGBoost model, and pull local Ollama model
docker compose exec api python -m data.generator --seed 42 --load-db && \
docker compose exec api python -m src.rag.ingest && \
docker compose exec api python -m src.ml.train --from-db && \
docker compose exec ollama ollama pull llama3.1:8b
```

| Service | Local URL | Purpose |
| :--- | :--- | :--- |
| **Streamlit UI** | `http://localhost:8501` | Copilot Chat, Delay Risk & SHAP Inspector, What-If Simulator |
| **FastAPI Docs** | `http://localhost:8000/docs` | Interactive OpenAPI / Swagger gateway |
| **FastMCP Server** | `http://localhost:8001/sse` | Standardized MCP tool server (SSE transport) |
| **MLflow UI** | `http://localhost:5000` | Experiment metrics, parameters, and XGBoost artifacts |

---

## Local Development Workflow (Without Docker)

```bash
uv sync --extra dev          # Install dependencies
make train                   # Train XGBoost + log run to MLflow SQLite backend
make eval                    # Run 18-case non-regression benchmark (mock mode)
make lint                    # Run ruff check .
make test                    # Run full pytest suite (unit, guardrail, ML, MCP, agent, UI)
```

---

## Verified ML & Evaluation Benchmark Summary

### XGBoost Delay Risk Model (2,500 Shipments, `seed=42`, 80/20 Stratified Split)

| Metric | Score |
| :--- | ---: |
| **ROC-AUC** | **0.9083** |
| **F1 Score** | **0.7979** |
| **Precision** | **0.8475** |
| **Recall** | **0.7538** |
| **Accuracy** | **0.8480** |
| **Brier Score** | **0.1154** |

### Copilot Non-Regression Benchmark (`evals/latest_report.md`, 18 Golden Cases, Mock Mode)

| Metric | Score | Target |
| :--- | ---: | ---: |
| **Tool-Selection Accuracy** | **100.0%** | >= 90.0% |
| **SQL Execution Validity** | **100.0%** | >= 95.0% |
| **Groundedness Rate** | **100.0%** | >= 90.0% |
| **Hallucination Rate** | **0.0%** | <= 10.0% |
| **Latency (p50 / p95)** | **7.1 ms / 24.0 ms** | - |

> Run `uv run python -m evals.run_benchmark --mode live` against a running Ollama + PostgreSQL stack to benchmark live local LLM performance.

---

## Project Structure

```text
AI-Supply-Chain-Copilot/
├── .github/workflows/ci.yml      # Ruff, pytest, ML smoke test, eval benchmark, compose check
├── scripts/
│   └── init_db.sql               # PostgreSQL 16 + pgvector schema & readonly_user isolation
├── data/
│   ├── generator.py              # Deterministic (seed=42) relational DB + RAG docs generator
│   └── docs/                     # 10 aligned SLA contracts, SOPs, and disruption playbooks
├── src/
│   ├── core/                     # Pydantic Settings v2, logging, DB engines & SQLAlchemy schema
│   ├── rag/                      # Contextual Markdown chunker, local embeddings, pgvector search
│   ├── ml/                       # Leakage-free features, XGBoost + MLflow training, TreeSHAP
│   ├── mcp_server/               # FastMCP server, 4 Pydantic tools, sqlglot AST guardrail
│   ├── agent/                    # LangGraph StateGraph, Ollama/OpenAI client, MCP adapters
│   └── api/                      # FastAPI gateway (/health, /predict, /chat, /simulate)
├── ui/
│   ├── api_client.py             # Thin REST client calling FastAPI exclusively
│   └── app.py                    # 3-tab Streamlit web interface
├── evals/
│   ├── golden_dataset.json       # 18 evaluation prompts (SQL, RAG, ML, What-If, Refusal)
│   ├── run_benchmark.py          # Mock & live benchmark runner
│   └── latest_report.md          # Generated Markdown benchmark summary
├── tests/                        # 40+ unit, adversarial SQL, ML, MCP, agent, eval & UI tests
├── docker-compose.yml
├── Dockerfile
├── Makefile
└── pyproject.toml
```
