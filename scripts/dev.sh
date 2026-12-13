#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

export MLFLOW_DISABLE_AGENT_HINT=1

# 1. Check required local runtimes
if ! command -v uv >/dev/null 2>&1; then
  echo "Error: 'uv' is required for local dev. Install via https://docs.astral.sh/uv/" >&2
  exit 1
fi
if ! command -v npm >/dev/null 2>&1; then
  echo "Error: Node.js + npm (20+) are required for the React Control Tower." >&2
  exit 1
fi

# 2. Auto-create a zero-Docker SQLite .env on first run
if [[ ! -f .env ]]; then
  echo "[dev] Creating local SQLite .env from .env.example..."
  cp .env.example .env
  {
    echo ""
    echo "# Added automatically by scripts/dev.sh for zero-Docker local development"
    echo "DATABASE_URL=sqlite:///local_dev.db"
    echo "READONLY_DATABASE_URL=sqlite:///local_dev.db"
  } >> .env
fi

# 3. Install dependencies only when missing
if [[ ! -d .venv ]]; then
  echo "[dev] Installing Python dependencies with uv..."
  uv sync --extra dev
fi

if [[ ! -d frontend/node_modules ]]; then
  echo "[dev] Installing frontend dependencies..."
  (cd frontend && npm ci)
fi

# 4. macOS libomp fallback so xgboost loads without Homebrew libomp
if [[ "$(uname -s)" == "Darwin" ]]; then
  TORCH_LIB="$(find .venv/lib -maxdepth 4 -type d -path '*/site-packages/torch/lib' 2>/dev/null | head -n 1 || true)"
  if [[ -n "$TORCH_LIB" ]]; then
    export DYLD_LIBRARY_PATH="${DYLD_LIBRARY_PATH:+${DYLD_LIBRARY_PATH}:}${TORCH_LIB}"
  fi
fi

# 5. Idempotent DB seed + RAG ingest + XGBoost model check
echo "[dev] Verifying database, RAG embeddings, and XGBoost model..."
uv run python -m scripts.bootstrap --from-db

# 6. Start FastAPI + React Control Tower together with clean Ctrl+C shutdown
API_PID=""
WEB_PID=""

cleanup() {
  echo ""
  echo "[dev] Shutting down Control Tower services..."
  [[ -n "$WEB_PID" ]] && kill "$WEB_PID" 2>/dev/null || true
  [[ -n "$API_PID" ]] && kill "$API_PID" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup INT TERM EXIT

echo "[dev] Starting FastAPI gateway on http://localhost:8000 ..."
uv run uvicorn src.api.main:app --host 0.0.0.0 --port 8000 --reload &
API_PID=$!

# Wait briefly for API liveness before announcing ready
for _ in $(seq 1 30); do
  if curl -fsS http://127.0.0.1:8000/health >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done

echo "[dev] Starting React Control Tower on http://localhost:5173 ..."
(cd frontend && npm run dev) &
WEB_PID=$!

echo ""
echo "================================================================="
echo " AI Supply Chain Copilot — Local Dev Running"
echo "  Control Tower UI : http://localhost:5173"
echo "  FastAPI Swagger  : http://localhost:8000/docs"
echo "  Press Ctrl+C to stop both services."
echo "================================================================="
echo ""

wait "$API_PID" "$WEB_PID"
