# Project Progress — AI Supply Chain Copilot

| Milestone | Branch | Status | Verification | Commit / PR |
| :--- | :--- | :--- | :--- | :--- |
| M0: Infra Bootstrap | `feat/m0-infra-bootstrap` | Done | `ruff`, `pytest` (4/4), `docker compose config` | `7b0ca46` (local `--no-ff`) |
| M1: Data & RAG | `feat/m1-data-and-rag` | Done | `ruff`, `pytest` (9/9) | `d251d5f` (local `--no-ff`) |
| M2: ML Pipeline | `feat/m2-ml-pipeline` | Done | `ruff`, `pytest` (12/12), ROC-AUC 0.9083 | `5d86571` (local `--no-ff`) |
| M3: MCP Server | `feat/m3-mcp-server` | Done | `ruff`, `pytest` (32/32) | `de04e4a` (local `--no-ff`) |
| M4: LangGraph Agent | `feat/m4-langgraph-agent` | Done | `ruff`, `pytest` (36/36) | `45692a2` (local `--no-ff`) |
| M5: Evals & CI | `feat/m5-evals-and-ci` | In Progress | - | - |
| M6: UI & Docs | `feat/m6-ui-and-docs` | Pending | - | - |

## Latest Handoff Notes
- **M4 (`45692a2`)**: Built LangGraph `StateGraph` agent (`src/agent/graph.py`), Ollama/OpenAI LLM factory (`src/agent/llm.py`), `langchain-mcp-adapters` client + in-process guardrailed tools (`src/agent/mcp_adapter.py`), and FastAPI routes `POST /api/v1/chat`, `POST /api/v1/simulate`, `GET /api/v1/shipments`, `GET /api/v1/carriers`.
- **Verification**: Mocked-LLM multi-tool routing, guardrail recovery, out-of-scope refusal, and FastAPI integration tests passed (`ruff check .`, `pytest -q`: 36/36).
