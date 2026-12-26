"""Idempotent one-command bootstrapper for both local (`make dev`) and Docker Compose runs.

Ensures:
1. Relational & pgvector schema tables exist
2. Deterministic supply chain tables are seeded (if `shipments` is empty)
3. Markdown SLA/SOP/playbook documents are embedded & ingested (if `document_chunks` is empty)
4. XGBoost delay-risk model artifact exists (if `models/delay_model.joblib` is missing)
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.engine import Engine

from data.generator import (
    DEFAULT_DOCS_DIR,
    generate_synthetic_dataset,
    load_dataset_to_db,
    write_rag_documents,
)
from src.core.config import get_settings
from src.core.db import get_engine
from src.core.logging import configure_logging, get_logger
from src.core.schema import (
    document_chunks_table,
    init_schema,
    live_world_signals_table,
    shipments_table,
)
from src.ml.train import MODEL_FILENAME, load_dataset_from_db, train_delay_model
from src.rag.ingest import ingest_documents
from src.signals.fixtures import seed_cached_signals

logger = get_logger(__name__)


def _table_count(engine: Engine, table) -> int:
    with engine.connect() as conn:
        return int(conn.execute(select(func.count()).select_from(table)).scalar() or 0)


def bootstrap_environment(
    *,
    force: bool = False,
    from_db: bool = True,
    seed: int = 42,
    n_shipments: int = 2500,
    docs_dir: Path | None = None,
    model_artifact_dir: Path | None = None,
    mlflow_tracking_uri: str | None = None,
    engine: Engine | None = None,
    embedder: Any | None = None,
) -> dict[str, Any]:
    """Idempotently seed DB tables, ingest RAG embeddings, and train the XGBoost model."""
    settings = get_settings()
    target_engine = engine or get_engine()
    target_docs_dir = Path(docs_dir or DEFAULT_DOCS_DIR)
    target_model_dir = Path(model_artifact_dir or settings.model_artifact_dir)
    tracking_uri = mlflow_tracking_uri or settings.mlflow_tracking_uri

    init_schema(target_engine)

    seeded = False
    ingested = False
    trained = False

    # 1. Relational tables
    shipment_count = _table_count(target_engine, shipments_table)
    dataset = None
    if force or shipment_count == 0:
        logger.info("Seeding synthetic supply chain dataset (seed=%d, n=%d)...", seed, n_shipments)
        dataset = generate_synthetic_dataset(seed=seed, n_shipments=n_shipments)
        load_dataset_to_db(dataset, target_engine)
        write_rag_documents(target_docs_dir)
        shipment_count = _table_count(target_engine, shipments_table)
        seeded = True
    else:
        logger.info("Database already seeded (%d shipments) — skipping seed.", shipment_count)
        if not target_docs_dir.exists() or not any(target_docs_dir.glob("*.md")):
            write_rag_documents(target_docs_dir)

    # 2. RAG document embeddings
    chunk_count = _table_count(target_engine, document_chunks_table)
    if force or chunk_count == 0:
        logger.info("Ingesting Markdown SLA/SOP/playbook embeddings from %s...", target_docs_dir)
        ingest_documents(docs_dir=target_docs_dir, engine=target_engine, embedder=embedder)
        chunk_count = _table_count(target_engine, document_chunks_table)
        ingested = True
    else:
        logger.info("RAG embeddings already ingested (%d chunks) — skipping ingest.", chunk_count)

    # 3. XGBoost delay-risk model artifact
    model_path = target_model_dir / MODEL_FILENAME
    if force or not model_path.exists():
        logger.info("Training XGBoost delay-risk model into %s...", target_model_dir)
        train_ds = dataset
        if train_ds is None and from_db:
            train_ds = load_dataset_from_db(target_engine)
        result = train_delay_model(
            dataset=train_ds,
            seed=seed,
            model_artifact_dir=target_model_dir,
            mlflow_tracking_uri=tracking_uri,
            from_db=False,
        )
        logger.info(
            "Model ready: path=%s | ROC-AUC=%.4f",
            result.model_path,
            result.metrics.get("roc_auc", 0.0),
        )
        trained = True
    else:
        logger.info("Model artifact already present at %s — skipping training.", model_path)

    # 4. Cached Live World signals snapshot (offline-safe; shows CACHED until worker runs)
    signal_count = _table_count(target_engine, live_world_signals_table)
    if force or signal_count == 0:
        signal_count = seed_cached_signals(target_engine, status="degraded")
        logger.info("Seeded %d cached Live World signals snapshot.", signal_count)
    else:
        logger.info(
            "Live World signals already present (%d active rows) — skipping seed.",
            signal_count,
        )

    return {
        "seeded": seeded,
        "ingested": ingested,
        "trained": trained,
        "shipments": shipment_count,
        "document_chunks": chunk_count,
        "live_signals": signal_count,
        "model_path": str(model_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Idempotent bootstrap for AI Supply Chain Copilot (DB + RAG + XGBoost)."
    )
    parser.add_argument("--force", action="store_true", help="Re-seed, re-ingest, and re-train.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--from-db",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Train from database rows (default: true; pass --no-from-db for in-memory dataset).",
    )
    args = parser.parse_args()

    configure_logging("INFO")
    summary = bootstrap_environment(
        force=args.force,
        from_db=args.from_db,
        seed=args.seed,
    )
    logger.info("Bootstrap complete: %s", summary)


if __name__ == "__main__":
    main()
