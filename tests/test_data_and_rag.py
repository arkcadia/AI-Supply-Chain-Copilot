"""Milestone 1 tests: deterministic data generation, schema constraints, read-only DB, and RAG."""

from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from data.generator import (
    build_rag_documents,
    generate_synthetic_dataset,
    load_dataset_to_db,
    write_rag_documents,
)
from src.core.db import build_engine
from src.rag.embeddings import DeterministicHashEmbedder
from src.rag.ingest import ingest_documents
from src.rag.retriever import search_documents


def test_deterministic_data_generation() -> None:
    ds1 = generate_synthetic_dataset(seed=42, n_shipments=2500)
    ds2 = generate_synthetic_dataset(seed=42, n_shipments=2500)

    assert len(ds1.suppliers) == 12
    assert len(ds1.carriers) == 8
    assert len(ds1.warehouses) == 6
    assert len(ds1.shipments) == 2500

    assert ds1.suppliers.equals(ds2.suppliers)
    assert ds1.carriers.equals(ds2.carriers)
    assert ds1.warehouses.equals(ds2.warehouses)
    assert ds1.shipments.equals(ds2.shipments)


def test_schema_constraints_and_realistic_signal() -> None:
    ds = generate_synthetic_dataset(seed=42, n_shipments=2500)
    shp = ds.shipments

    # Domain ranges
    assert (shp["weight_kg"] > 0).all()
    assert (shp["shipping_cost_usd"] > 0).all()
    assert (shp["distance_km"] > 0).all()
    assert shp["weather_risk_index"].between(0.0, 1.0).all()
    assert shp["port_congestion_index"].between(0.0, 1.0).all()

    # Foreign key integrity
    assert set(shp["supplier_id"]).issubset(set(ds.suppliers["supplier_id"]))
    assert set(shp["carrier_id"]).issubset(set(ds.carriers["carrier_id"]))
    assert set(shp["warehouse_id"]).issubset(set(ds.warehouses["warehouse_id"]))

    # Realistic delay base rate (not degenerate)
    delay_rate = float(shp["is_delayed"].mean())
    assert 0.20 <= delay_rate <= 0.48

    # Engineered signal check: high port congestion + Sea delays far more than low congestion + Air
    merged = shp.merge(ds.carriers[["carrier_id", "mode"]], on="carrier_id")
    sea_congested = merged[(merged["mode"] == "Sea") & (merged["port_congestion_index"] >= 0.7)]
    air_clear = merged[(merged["mode"] == "Air") & (merged["port_congestion_index"] <= 0.35)]
    assert float(sea_congested["is_delayed"].mean()) > float(air_clear["is_delayed"].mean()) + 0.35


def test_init_db_sql_contains_pgvector_tables_and_readonly_role() -> None:
    sql_path = Path("scripts/init_db.sql")
    sql = sql_path.read_text(encoding="utf-8")

    for required in [
        "CREATE EXTENSION IF NOT EXISTS vector",
        "CREATE TABLE IF NOT EXISTS suppliers",
        "CREATE TABLE IF NOT EXISTS carriers",
        "CREATE TABLE IF NOT EXISTS warehouses",
        "CREATE TABLE IF NOT EXISTS shipments",
        "CREATE TABLE IF NOT EXISTS document_chunks",
        "embedding vector(384)",
        "CREATE ROLE readonly_user",
        "GRANT SELECT ON ALL TABLES IN SCHEMA public TO readonly_user",
        "default_transaction_read_only = on",
        "statement_timeout = '5000ms'",
    ]:
        assert required in sql


def test_readonly_engine_denies_insert_and_drop(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'supply_chain.db'}"
    rw_engine = build_engine(db_url, readonly=False)
    ro_engine = build_engine(db_url, readonly=True)

    try:
        ds = generate_synthetic_dataset(seed=42, n_shipments=50)
        counts = load_dataset_to_db(ds, rw_engine)
        assert counts == {"suppliers": 12, "carriers": 8, "warehouses": 6, "shipments": 50}

        # SELECT must succeed on readonly engine
        with ro_engine.connect() as conn:
            total = conn.execute(text("SELECT COUNT(*) FROM shipments")).scalar_one()
        assert total == 50

        # INSERT must be rejected at DB layer
        with pytest.raises((OperationalError, SQLAlchemyError)), ro_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO warehouses "
                    "(warehouse_id, name, region, capacity_utilization_pct) "
                    "VALUES ('WH-999', 'Rogue Hub', 'NOWHERE', 10.0)"
                )
            )

        # DROP TABLE must be rejected at DB layer
        with pytest.raises((OperationalError, SQLAlchemyError)), ro_engine.begin() as conn:
            conn.execute(text("DROP TABLE shipments"))
    finally:
        rw_engine.dispose()
        ro_engine.dispose()


def test_rag_docs_alignment_ingestion_and_retrieval(tmp_path: Path) -> None:
    ds = generate_synthetic_dataset(seed=42, n_shipments=25)
    docs = build_rag_documents()
    assert 8 <= len(docs) <= 12

    # Ensure key DB entities appear verbatim in RAG docs
    corpus = "\n".join(docs.values())
    for supplier_name in [
        "Shenzhen Volta Components",
        "Apex Precision Electronics",
        "Pacific Rim Polymers Ltd",
    ]:
        assert supplier_name in set(ds.suppliers["name"])
        assert supplier_name in corpus

    docs_dir = tmp_path / "docs"
    written = write_rag_documents(docs_dir)
    assert len(written) == len(docs)

    db_url = f"sqlite:///{tmp_path / 'rag.db'}"
    rw_engine = build_engine(db_url, readonly=False)
    ro_engine = build_engine(db_url, readonly=True)
    embedder = DeterministicHashEmbedder(dim=384)

    try:
        stats = ingest_documents(docs_dir=docs_dir, engine=rw_engine, embedder=embedder)
        assert stats["files"] == len(docs)
        assert stats["chunks"] >= len(docs)

        # Verify Shenzhen Volta penalty clause retrieval
        results = search_documents(
            "What is the late delivery penalty clause for Shenzhen Volta Components?",
            top_k=3,
            engine=ro_engine,
            embedder=embedder,
        )
        assert len(results) == 3
        assert results[0].source_file == "sla_shenzhen_volta.md"
        assert "2.5%" in results[0].content

        # Verify port congestion playbook retrieval
        port_results = search_documents(
            "port congestion Los Angeles Gateway diversion playbook",
            top_k=3,
            engine=ro_engine,
            embedder=embedder,
        )
        assert any(r.source_file == "playbook_port_congestion.md" for r in port_results)
    finally:
        rw_engine.dispose()
        ro_engine.dispose()
