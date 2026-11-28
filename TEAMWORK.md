# Multi-Agent Teamwork, Token Efficiency & Git Workflow

This document defines how agents collaborate inside this repository to build **AI Supply Chain Copilot** with maximum code quality and minimal token consumption.

---

## 1. Agent Roles

| Role | Responsibility | Active Milestones |
| :--- | :--- | :--- |
| **Orchestrator Agent** | Owns `PROGRESS.md`, breaks each milestone into small tasks, enforces token budgets, runs verification gates (`ruff`, `pytest`), and manages Git branches, commits, PRs, and merges. | All (M0–M6) |
| **Infra & Backend Agent** | Docker Compose, FastAPI gateway, PostgreSQL schema, `readonly_user`, `FastMCP` server, and `sqlglot` guardrails. | M0, M3 |
| **Data & ML Agent** | Synthetic data & SLA document generator, `pgvector` ingestion, XGBoost + SHAP pipeline, MLflow tracking. | M1, M2 |
| **AI & Eval Agent** | LangGraph agent, Ollama integration, MCP client adapter, golden evaluation benchmark, GitHub Actions CI. | M4, M5 |
| **UI & Docs Agent** | Thin Streamlit portfolio app and final `README.md` polish. | M6 |

---

## 2. Token Efficiency Protocol (MANDATORY)

To prevent context bloat and wasted tokens, the Orchestrator and all sub-agents MUST follow these rules:

1. **Single Source of Truth:** Never scan or read the entire repository at the start of a task. Read only `PROGRESS.md`, the relevant milestone section of `SPEC.md`, and the specific files being edited.
2. **Interface-First Delegation:** When delegating a task, pass only:
   - The exact file paths to create or modify.
   - The required Pydantic schemas, DB table names, or function signatures.
   - The exact verification command to run.
3. **Truncate Command Output:** When running `pytest`, `ruff`, or `docker`, inspect only failure summaries (cap logs to the last 30 lines). Do not paste full passing logs into context.
4. **Strict Milestone Scope:** Do not refactor code from previous milestones unless a failing test or interface mismatch requires it.
5. **Compact State Handoff:** At the end of every milestone, update `PROGRESS.md` with a concise 5-line summary (completed files, test status, PR link/commit hash) so subsequent milestones start with a fresh, minimal context.

---

## 3. Git & GitHub Workflow (Per Milestone)

Every milestone MUST be developed on its own feature branch and merged into `main` via Pull Request.

### Step-by-Step Milestone Git Cycle
1. **Sync & Branch:**
   ```bash
   git checkout main
   git pull origin main || true
   git checkout -b feat/m{N}-{short-slug}
   ```
2. **Implement & Commit Atomically:**
   Use Conventional Commits (`feat(m1): ...`, `fix(m2): ...`, `test(m3): ...`, `docs(m6): ...`).
   Keep commits clean—never commit `.env`, `__pycache__/`, `.venv/`, `mlruns/`, or large binary artifacts.
3. **Local Verification Gate (Required before Push):**
   ```bash
   ruff check .
   pytest -q
   ```
4. **Push & Open PR:**
   ```bash
   git push -u origin feat/m{N}-{short-slug}
   gh pr create \
     --title "feat(m{N}): {Milestone Title}" \
     --body "## Summary\n- ...\n\n## Verification\n- \`ruff check .\` passed\n- \`pytest -q\` passed" \
     --base main
   ```
5. **Merge PR into `main`:**
   ```bash
   gh pr merge --squash --delete-branch
   git checkout main
   git pull origin main
   ```
   *(Fallback: If `gh` CLI is not authenticated in the environment, push the branch, merge locally into `main` with `git merge --no-ff feat/m{N}-{short-slug}`, push `main`, and log a note in `PROGRESS.md`.)*

---

## 4. `PROGRESS.md` Template

The Orchestrator must create and maintain `PROGRESS.md` at the repo root:

```markdown
# Project Progress — AI Supply Chain Copilot

| Milestone | Branch | Status | Verification | Commit / PR |
| :--- | :--- | :--- | :--- | :--- |
| M0: Infra Bootstrap | `feat/m0-infra-bootstrap` | Pending | - | - |
| M1: Data & RAG | `feat/m1-data-and-rag` | Pending | - | - |
| M2: ML Pipeline | `feat/m2-ml-pipeline` | Pending | - | - |
| M3: MCP Server | `feat/m3-mcp-server` | Pending | - | - |
| M4: LangGraph Agent | `feat/m4-langgraph-agent` | Pending | - | - |
| M5: Evals & CI | `feat/m5-evals-and-ci` | Pending | - | - |
| M6: UI & Docs | `feat/m6-ui-and-docs` | Pending | - | - |

## Latest Handoff Notes
- (Updated concisely after each milestone)
```