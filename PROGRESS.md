# Project Progress — AI Supply Chain Copilot

| Milestone | Branch | Status | Verification | Commit / PR |
| :--- | :--- | :--- | :--- | :--- |
| M0: Infra Bootstrap | `feat/m0-infra-bootstrap` | Done | `ruff`, `pytest` (4/4), `docker compose config` | `7b0ca46` (local `--no-ff`) |
| M1: Data & RAG | `feat/m1-data-and-rag` | Done | `ruff`, `pytest` (9/9) | `d251d5f` (local `--no-ff`) |
| M2: ML Pipeline | `feat/m2-ml-pipeline` | Done | `ruff`, `pytest` (12/12), ROC-AUC 0.9083 | `5d86571` (local `--no-ff`) |
| M3: MCP Server | `feat/m3-mcp-server` | In Progress | - | - |
| M4: LangGraph Agent | `feat/m4-langgraph-agent` | Pending | - | - |
| M5: Evals & CI | `feat/m5-evals-and-ci` | Pending | - | - |
| M6: UI & Docs | `feat/m6-ui-and-docs` | Pending | - | - |

## Latest Handoff Notes
- **M2 (`5d86571`)**: Built leakage-free feature engineering (`src/ml/features.py`), XGBoost training + MLflow 3.x SQLite tracking (`src/ml/train.py`, ROC-AUC=0.9083, F1=0.7979, Precision=0.8475, Recall=0.7538), TreeSHAP top-5 inference (`src/ml/predict.py`), and FastAPI `POST /api/v1/predict` + `GET /api/v1/model/info` (`src/api/routes/predict.py`).
- **Verification**: `make train`, `ruff check .`, and `pytest -q` (12/12) passed cleanly.
