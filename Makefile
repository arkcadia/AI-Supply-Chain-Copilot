.PHONY: dev bootstrap install lint format test up down logs seed train eval run-api run-mcp run-ui run-web clean

UV ?= uv

# On macOS without `brew install libomp`, fall back to torch's bundled libomp.dylib so xgboost loads cleanly.
ifeq ($(shell uname -s),Darwin)
  TORCH_LIB := $(firstword $(wildcard .venv/lib/python*/site-packages/torch/lib))
  ifneq ($(TORCH_LIB),)
    export DYLD_LIBRARY_PATH := $(if $(DYLD_LIBRARY_PATH),$(TORCH_LIB):$(DYLD_LIBRARY_PATH),$(TORCH_LIB))
  endif
endif
export MLFLOW_DISABLE_AGENT_HINT := 1

dev:
	./scripts/dev.sh

bootstrap:
	$(UV) run python -m scripts.bootstrap --from-db

install:
	$(UV) sync --extra dev
	cd frontend && npm ci

lint:
	$(UV) run ruff check .

format:
	$(UV) run ruff format .

test:
	$(UV) run pytest -q

up:
	docker compose up --build -d

down:
	docker compose down

logs:
	docker compose logs -f --tail=100

seed:
	$(UV) run python -m data.generator --seed 42 --load-db
	$(UV) run python -m src.rag.ingest

train:
	$(UV) run python -m src.ml.train

eval:
	$(UV) run python -m evals.run_benchmark --mode mock

run-mcp:
	$(UV) run python -m src.mcp_server.server

run-api:
	$(UV) run uvicorn src.api.main:app --host 0.0.0.0 --port 8000 --reload

run-ui:
	$(UV) run streamlit run ui/app.py --server.port 8501

run-web:
	cd frontend && npm run dev

clean:
	rm -rf .pytest_cache .ruff_cache mlruns mlartifacts models/*.joblib models/*.json
