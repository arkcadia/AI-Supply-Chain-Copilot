# Project Progress — AI Supply Chain Copilot

| Milestone | Branch | Status | Verification | Commit / PR |
| :--- | :--- | :--- | :--- | :--- |
| M0: Infra Bootstrap | `feat/m0-infra-bootstrap` | Done | `ruff`, `pytest` (4/4), `docker compose config` | `7b0ca46` (local `--no-ff`) |
| M1: Data & RAG | `feat/m1-data-and-rag` | Done | `ruff`, `pytest` (9/9) | `d251d5f` (local `--no-ff`) |
| M2: ML Pipeline | `feat/m2-ml-pipeline` | Done | `ruff`, `pytest` (12/12), ROC-AUC 0.9083 | `5d86571` (local `--no-ff`) |
| M3: MCP Server | `feat/m3-mcp-server` | Done | `ruff`, `pytest` (32/32) | `de04e4a` (local `--no-ff`) |
| M4: LangGraph Agent | `feat/m4-langgraph-agent` | Done | `ruff`, `pytest` (36/36) | `45692a2` (local `--no-ff`) |
| M5: Evals & CI | `feat/m5-evals-and-ci` | Done | `ruff`, `pytest` (39/39), 18/18 evals | `082230c` (local `--no-ff`) |
| M6: UI & Docs | `feat/m6-ui-and-docs` | Done | `ruff`, `pytest` (42/42), live 6-service Docker | `89ff36e` (local `--no-ff`) |

## Latest Handoff Notes
- **M6 (`89ff36e`)**: Built strictly thin 3-tab Streamlit UI (`ui/api_client.py`, `ui/app.py`), recruiter-ready `README.md`, `.dockerignore`, and thin-UI AST boundary tests (`tests/test_ui_and_docs.py`).
- **Live Docker Verification**: Verified all 6 Docker services live (`postgres` + pgvector HNSW + `readonly_user` blocking `INSERT`/`DROP`, real `all-MiniLM-L6-v2` cosine retrieval `0.8311`, live `mlflow:5000` training `ROC-AUC=0.9083`, live `/api/v1/simulate`, live FastMCP SSE handshake via `langchain-mcp-adapters`, and Streamlit `/_stcore/health`).
- **Git Note**: All 7 milestones (M0–M6) were developed on feature branches and merged into `main` via `--no-ff` using the `TEAMWORK.md` fallback because `gh` CLI is not installed and GitHub HTTPS credentials are not cached. Run `git push -u origin main` after authenticating with GitHub.
