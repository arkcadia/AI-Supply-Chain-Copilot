"""Tests for idempotent one-command bootstrapper and Docker Compose self-bootstrapping."""

from __future__ import annotations

from pathlib import Path

import yaml

from scripts.bootstrap import bootstrap_environment
from src.core.db import build_engine
from src.rag.embeddings import DeterministicHashEmbedder


def test_bootstrap_environment_is_idempotent(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'bootstrap_test.db'}"
    engine = build_engine(db_url, readonly=False)
    docs_dir = tmp_path / "docs"
    model_dir = tmp_path / "models"
    mlflow_uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    embedder = DeterministicHashEmbedder(dim=384)

    try:
        # First run populates DB, RAG embeddings, and XGBoost model
        first = bootstrap_environment(
            seed=42,
            n_shipments=120,
            docs_dir=docs_dir,
            model_artifact_dir=model_dir,
            mlflow_tracking_uri=mlflow_uri,
            engine=engine,
            embedder=embedder,
        )
        assert first["seeded"] is True
        assert first["ingested"] is True
        assert first["trained"] is True
        assert first["shipments"] == 120
        assert first["document_chunks"] > 0
        assert (model_dir / "delay_model.joblib").exists()

        # Second run is a fast no-op
        second = bootstrap_environment(
            seed=42,
            n_shipments=120,
            docs_dir=docs_dir,
            model_artifact_dir=model_dir,
            mlflow_tracking_uri=mlflow_uri,
            engine=engine,
            embedder=embedder,
        )
        assert second["seeded"] is False
        assert second["ingested"] is False
        assert second["trained"] is False
        assert second["shipments"] == 120
        assert second["document_chunks"] == first["document_chunks"]
    finally:
        engine.dispose()


def test_docker_compose_has_bootstrap_and_ollama_init() -> None:
    compose = yaml.safe_load(Path("docker-compose.yml").read_text(encoding="utf-8"))
    services = compose["services"]

    assert "bootstrap" in services
    assert "ollama_init" in services
    assert services["bootstrap"]["restart"] == "no"
    assert services["api"]["depends_on"]["bootstrap"]["condition"] == (
        "service_completed_successfully"
    )
    assert services["mcp_server"]["depends_on"]["bootstrap"]["condition"] == (
        "service_completed_successfully"
    )
