# Project Progress — AI Supply Chain Copilot

| Milestone | Branch | Status | Verification | Commit / PR |
| :--- | :--- | :--- | :--- | :--- |
| M0: Infra Bootstrap | `feat/m0-infra-bootstrap` | Done | `ruff`, `pytest` (4/4), `docker compose config` | `7b0ca46` (local `--no-ff`) |
| M1: Data & RAG | `feat/m1-data-and-rag` | Done | `ruff`, `pytest` (9/9) | `d251d5f` (local `--no-ff`) |
| M2: ML Pipeline | `feat/m2-ml-pipeline` | Done | `ruff`, `pytest` (12/12), ROC-AUC 0.9083 | `5d86571` (local `--no-ff`) |
| M3: MCP Server | `feat/m3-mcp-server` | Done | `ruff`, `pytest` (32/32) | `de04e4a` (local `--no-ff`) |
| M4: LangGraph Agent | `feat/m4-langgraph-agent` | Done | `ruff`, `pytest` (36/36) | `45692a2` (local `--no-ff`) |
| M5: Evals & CI | `feat/m5-evals-and-ci` | Done | `ruff`, `pytest` (39/39), 18/18 evals | `082230c` (local `--no-ff`) |
| M6: UI & Docs | `feat/m6-ui-and-docs` | In Progress | - | - |

## Latest Handoff Notes
- **M5 (`082230c`)**: Added 18-case golden dataset (`evals/golden_dataset.json`), mock+live benchmark runner (`evals/run_benchmark.py` -> `evals/latest_report.md`), and GitHub Actions CI workflow (`.github/workflows/ci.yml`).
- **Verification**: Mock benchmark achieved 100.0% tool accuracy, 100.0% SQL validity, 100.0% groundedness, 0.0% hallucination (p50=7.1ms, p95=24.0ms); `ruff check .` and `pytest -q` (39/39) passed.
