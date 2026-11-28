# Project Progress — AI Supply Chain Copilot

| Milestone | Branch | Status | Verification | Commit / PR |
| :--- | :--- | :--- | :--- | :--- |
| M0: Infra Bootstrap | `feat/m0-infra-bootstrap` | Done | `ruff`, `pytest` (4/4), `docker compose config` | `7b0ca46` (local `--no-ff`) |
| M1: Data & RAG | `feat/m1-data-and-rag` | Done | `ruff`, `pytest` (9/9) | `d251d5f` (local `--no-ff`) |
| M2: ML Pipeline | `feat/m2-ml-pipeline` | In Progress | - | - |
| M3: MCP Server | `feat/m3-mcp-server` | Pending | - | - |
| M4: LangGraph Agent | `feat/m4-langgraph-agent` | Pending | - | - |
| M5: Evals & CI | `feat/m5-evals-and-ci` | Pending | - | - |
| M6: UI & Docs | `feat/m6-ui-and-docs` | Pending | - | - |

## Latest Handoff Notes
- **M1 (`d251d5f`)**: Added PostgreSQL+pgvector schema & `readonly_user` role (`scripts/init_db.sql`, `src/core/schema.py`), deterministic `seed=42` data + 10 aligned SLA/SOP docs (`data/generator.py`, `data/docs/*.md`), and contextual Markdown chunking + 384-dim embeddings + retriever (`src/rag/{chunker,embeddings,ingest,retriever}.py`).
- **Verification**: All 9 tests pass (determinism, schema constraints, read-only DB write/DDL denial, RAG ingestion & citation accuracy).
