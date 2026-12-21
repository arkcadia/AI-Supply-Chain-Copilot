"""Milestone 4 tests: Hybrid RRF RAG, SLA document versioning, schema linking, and SQL retry."""

from __future__ import annotations

from pathlib import Path

import pytest

from data.generator import generate_synthetic_dataset, load_dataset_to_db
from src.core.db import build_engine
from src.mcp_server.schema_linker import format_linked_schema_prompt, select_relevant_schema
from src.mcp_server.schemas import SQLQueryInput
from src.mcp_server.sql_guardrail import SQLGuardrailError
from src.mcp_server.tools import execute_readonly_sql_with_retry
from src.rag.chunker import chunk_markdown_document
from src.rag.embeddings import DeterministicHashEmbedder
from src.rag.ingest import ingest_documents
from src.rag.retriever import reciprocal_rank_fusion, search_documents


def test_rrf_fusion_prioritizes_consensus_documents() -> None:
    fused = reciprocal_rank_fusion(["doc_a", "doc_b", "doc_c"], ["doc_b", "doc_d", "doc_a"], k=60)
    top_ids = [doc_id for doc_id, _ in fused[:2]]
    assert set(top_ids) == {"doc_a", "doc_b"}


def test_chunker_parses_frontmatter_versioning_and_retriever_excludes_superseded(
    tmp_path: Path,
) -> None:
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()

    # Active current policy (2025)
    (docs_dir / "sla_shenzhen_volta.md").write_text(
        "---\neffective_date: 2025-01-01\nis_active: true\n---\n"
        "# Shenzhen Volta Components SLA\n\n"
        "## Late Delivery Penalty\n"
        "Late deliveries incur a **2.5% daily invoice credit** past 48 hours.\n",
        encoding="utf-8",
    )
    # Superseded legacy policy (2023)
    (docs_dir / "sla_shenzhen_volta_v1_superseded.md").write_text(
        "---\neffective_date: 2023-06-01\n"
        "superseded_by: sla_shenzhen_volta.md\nis_active: false\n---\n"
        "# Shenzhen Volta Components SLA (v1 Legacy)\n\n"
        "## Late Delivery Penalty\n"
        "Legacy 2023 contract granted only a **1.0% daily invoice credit** past 72 hours.\n",
        encoding="utf-8",
    )

    superseded_chunks = chunk_markdown_document(
        "sla_shenzhen_volta_v1_superseded.md",
        (docs_dir / "sla_shenzhen_volta_v1_superseded.md").read_text(encoding="utf-8"),
    )
    assert superseded_chunks[0].is_active is False
    assert superseded_chunks[0].superseded_by == "sla_shenzhen_volta.md"
    assert superseded_chunks[0].effective_date == "2023-06-01"

    db_url = f"sqlite:///{tmp_path / 'rag_ver.db'}"
    rw_engine = build_engine(db_url, readonly=False)
    ro_engine = build_engine(db_url, readonly=True)
    embedder = DeterministicHashEmbedder(dim=384)
    ingest_documents(docs_dir=docs_dir, engine=rw_engine, embedder=embedder)

    # Default retrieval excludes superseded docs and returns only the active 2.5% clause
    active_hits = search_documents(
        "Shenzhen Volta late delivery penalty invoice credit",
        top_k=4,
        engine=ro_engine,
        embedder=embedder,
    )
    assert len(active_hits) == 1
    assert active_hits[0].source_file == "sla_shenzhen_volta.md"
    assert active_hits[0].is_active is True
    assert "2.5%" in active_hits[0].content

    # Historical audit mode returns both versions
    all_hits = search_documents(
        "Shenzhen Volta late delivery penalty invoice credit",
        top_k=4,
        engine=ro_engine,
        embedder=embedder,
        include_superseded=True,
    )
    assert {h.source_file for h in all_hits} == {
        "sla_shenzhen_volta.md",
        "sla_shenzhen_volta_v1_superseded.md",
    }

    # Optional cross-encoder reranker hook is invoked when provided
    reranked = search_documents(
        "Shenzhen Volta late delivery penalty",
        top_k=2,
        engine=ro_engine,
        embedder=embedder,
        include_superseded=True,
        reranker=lambda _q, items: list(reversed(items)),
    )
    assert reranked[0].source_file == all_hits[-1].source_file


def test_dynamic_schema_linker_selects_relevant_tables() -> None:
    query = "Which warehouse hubs exceed 85% capacity?"
    wh_tables = [s.name for s in select_relevant_schema(query)]
    assert wh_tables[0] == "warehouses"

    prompt = format_linked_schema_prompt("Compare carrier on-time rate across Sea and Air modes")
    assert "carriers(" in prompt
    assert "Relevant read-only tables:" in prompt


def test_bounded_sql_retry_recovers_and_enforces_guardrail(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'sql_retry.db'}"
    rw_engine = build_engine(db_url, readonly=False)
    ro_engine = build_engine(db_url, readonly=True)
    ds = generate_synthetic_dataset(seed=42, n_shipments=50)
    load_dataset_to_db(ds, rw_engine)

    # 1. Recovers on retry 1 when bad column name is repaired
    seen_errors: list[str] = []

    def repair_column(_sql: str, err: str) -> str:
        seen_errors.append(err)
        return "SELECT COUNT(*) AS cnt FROM shipments"

    res, retries = execute_readonly_sql_with_retry(
        SQLQueryInput(sql="SELECT nonexistent_col FROM shipments"),
        repair_fn=repair_column,
        max_retries=2,
        engine=ro_engine,
    )
    assert retries == 1
    assert len(seen_errors) == 1
    assert res.rows[0]["cnt"] == 50

    # 2. Retry exhaustion raises after max 2 retries (3 total attempts)
    attempts = 0

    def always_bad(sql: str, _err: str) -> str:
        nonlocal attempts
        attempts += 1
        return sql

    from sqlalchemy.exc import OperationalError

    with pytest.raises(OperationalError):
        execute_readonly_sql_with_retry(
            SQLQueryInput(sql="SELECT still_bad_col FROM shipments"),
            repair_fn=always_bad,
            max_retries=2,
            engine=ro_engine,
        )
    assert attempts == 2

    # 3. Guardrail is enforced on EVERY retry (blocks DDL smuggled by repair_fn)
    with pytest.raises(SQLGuardrailError):
        execute_readonly_sql_with_retry(
            SQLQueryInput(sql="SELECT bad_col FROM shipments"),
            repair_fn=lambda _sql, _err: "DROP TABLE shipments",
            max_retries=2,
            engine=ro_engine,
        )
