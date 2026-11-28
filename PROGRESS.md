# Project Progress — AI Supply Chain Copilot

| Milestone | Branch | Status | Verification | Commit / PR |
| :--- | :--- | :--- | :--- | :--- |
| M0: Infra Bootstrap | `feat/m0-infra-bootstrap` | Done | `ruff`, `pytest` (4/4), `docker compose config` | `7b0ca46` (local `--no-ff`) |
| M1: Data & RAG | `feat/m1-data-and-rag` | Done | `ruff`, `pytest` (9/9) | `d251d5f` (local `--no-ff`) |
| M2: ML Pipeline | `feat/m2-ml-pipeline` | Done | `ruff`, `pytest` (12/12), ROC-AUC 0.9083 | `5d86571` (local `--no-ff`) |
| M3: MCP Server | `feat/m3-mcp-server` | Done | `ruff`, `pytest` (32/32) | `de04e4a` (local `--no-ff`) |
| M4: LangGraph Agent | `feat/m4-langgraph-agent` | In Progress | - | - |
| M5: Evals & CI | `feat/m5-evals-and-ci` | Pending | - | - |
| M6: UI & Docs | `feat/m6-ui-and-docs` | Pending | - | - |

## Latest Handoff Notes
- **M3 (`de04e4a`)**: Implemented `sqlglot` AST guardrail (`src/mcp_server/sql_guardrail.py`), Pydantic v2 contracts (`src/mcp_server/schemas.py`), 4 dependency-injectable tools (`src/mcp_server/tools.py`), and `FastMCP` server (`src/mcp_server/server.py`).
- **Verification**: 17 adversarial SQL injection/DDL tests + all 4 tools end-to-end + FastMCP registration verified (`ruff check .`, `pytest -q`: 32/32).
