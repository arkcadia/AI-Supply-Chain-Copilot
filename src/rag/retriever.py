"""Hybrid retriever combining pgvector dense cosine search + lexical tsvector with RRF.

- PostgreSQL: dense pgvector HNSW cosine distance + tsvector/GIN ts_rank_cd fused via RRF (k=60).
- SQLite / local tests: exact NumPy cosine similarity + lexical token scoring fused via RRF (k=60).
- Versioning: filters ``is_active = TRUE`` by default to exclude superseded SLA/SOP clauses.
- Optional cross-encoder reranker hook (disabled by default to stay within 512 MB Render budget).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import numpy as np
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.engine import Engine

from src.core.db import get_readonly_engine
from src.core.schema import document_chunks_table
from src.rag.embeddings import EmbeddingProvider, get_embedder

_TOKEN_RE = re.compile(r"[a-z0-9]+")
RerankerFn = Callable[[str, list["RetrievedChunk"]], list["RetrievedChunk"]]


class RetrievedChunk(BaseModel):
    """Structured RAG retrieval result with source citation, versioning, and similarity score."""

    source_file: str = Field(description="Markdown filename in data/docs/.")
    title: str = Field(description="Document heading title.")
    chunk_index: int = Field(ge=0, description="Zero-based chunk index inside the document.")
    content: str = Field(description="Relevant excerpt text.")
    similarity: float = Field(ge=-1.0, le=1.0, description="Cosine similarity score.")
    effective_date: str = Field(default="2025-01-01", description="Policy effective date.")
    is_active: bool = Field(default=True, description="Whether this document version is active.")
    superseded_by: str | None = Field(
        default=None, description="Filename of newer document superseding this one."
    )


def reciprocal_rank_fusion(
    dense_ids: list[Any],
    lexical_ids: list[Any],
    *,
    k: int = 60,
) -> list[tuple[Any, float]]:
    """Fuse two ranked lists using Reciprocal Rank Fusion (RRF)."""
    scores: dict[Any, float] = {}
    for rank, doc_id in enumerate(dense_ids, start=1):
        scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank)
    for rank, doc_id in enumerate(lexical_ids, start=1):
        scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: item[1], reverse=True)


def _lexical_score(query_tokens: set[str], title: str, content: str) -> float:
    if not query_tokens:
        return 0.0
    title_tokens = set(_TOKEN_RE.findall(title.lower()))
    body_tokens = _TOKEN_RE.findall(content.lower())
    if not body_tokens:
        return 0.0
    body_set = set(body_tokens)
    title_hits = len(query_tokens & title_tokens)
    body_hits = len(query_tokens & body_set)
    # Weight title matches higher than body matches
    return (2.0 * title_hits + body_hits) / len(query_tokens)


def search_documents(
    query: str,
    *,
    top_k: int = 4,
    engine: Engine | None = None,
    embedder: EmbeddingProvider | None = None,
    include_superseded: bool = False,
    rrf_k: int = 60,
    reranker: RerankerFn | None = None,
) -> list[RetrievedChunk]:
    """Retrieve top_k active document chunks via hybrid dense + lexical RRF search."""
    if not query.strip():
        return []

    active_embedder = embedder or get_embedder()
    query_vec = active_embedder.embed_query(query)
    active_engine = engine or get_readonly_engine()
    candidate_k = max(top_k * 3, 12)

    if active_engine.dialect.name == "postgresql":
        vec_literal = "[" + ",".join(f"{float(v):.8f}" for v in query_vec) + "]"
        active_filter = "" if include_superseded else "WHERE is_active = TRUE"
        lexical_filter = (
            "WHERE to_tsvector('english', title || ' ' || content) "
            "@@ plainto_tsquery('english', :q)"
            if include_superseded
            else "WHERE is_active = TRUE AND to_tsvector('english', title || ' ' || content) "
            "@@ plainto_tsquery('english', :q)"
        )
        pg_stmt = text(
            f"""
            WITH dense AS (
                SELECT
                    id,
                    source_file,
                    title,
                    chunk_index,
                    content,
                    effective_date,
                    superseded_by,
                    is_active,
                    (1.0 - (embedding <=> CAST(:qvec AS vector))) AS cosine_sim,
                    ROW_NUMBER() OVER (ORDER BY embedding <=> CAST(:qvec AS vector) ASC) AS r_dense
                FROM document_chunks
                {active_filter}
                ORDER BY embedding <=> CAST(:qvec AS vector) ASC
                LIMIT :candidate_k
            ),
            lexical AS (
                SELECT
                    id,
                    source_file,
                    title,
                    chunk_index,
                    content,
                    effective_date,
                    superseded_by,
                    is_active,
                    (1.0 - (embedding <=> CAST(:qvec AS vector))) AS cosine_sim,
                    ROW_NUMBER() OVER (
                        ORDER BY ts_rank_cd(
                            to_tsvector('english', title || ' ' || content),
                            plainto_tsquery('english', :q)
                        ) DESC
                    ) AS r_lex
                FROM document_chunks
                {lexical_filter}
                LIMIT :candidate_k
            )
            SELECT
                COALESCE(d.source_file, l.source_file) AS source_file,
                COALESCE(d.title, l.title) AS title,
                COALESCE(d.chunk_index, l.chunk_index) AS chunk_index,
                COALESCE(d.content, l.content) AS content,
                COALESCE(d.effective_date, l.effective_date) AS effective_date,
                COALESCE(d.superseded_by, l.superseded_by) AS superseded_by,
                COALESCE(d.is_active, l.is_active) AS is_active,
                COALESCE(d.cosine_sim, l.cosine_sim) AS cosine_sim,
                (
                    COALESCE(1.0 / (:rrf_k + d.r_dense), 0.0)
                    + COALESCE(1.0 / (:rrf_k + l.r_lex), 0.0)
                ) AS rrf_score
            FROM dense d
            FULL OUTER JOIN lexical l ON d.id = l.id
            ORDER BY rrf_score DESC, cosine_sim DESC
            LIMIT :top_k
            """
        )
        with active_engine.connect() as conn:
            rows = (
                conn.execute(
                    pg_stmt,
                    {
                        "qvec": vec_literal,
                        "q": query,
                        "candidate_k": candidate_k,
                        "rrf_k": rrf_k,
                        "top_k": top_k,
                    },
                )
                .mappings()
                .all()
            )

        results = [
            RetrievedChunk(
                source_file=str(r["source_file"]),
                title=str(r["title"]),
                chunk_index=int(r["chunk_index"]),
                content=str(r["content"]),
                similarity=round(max(-1.0, min(1.0, float(r["cosine_sim"]))), 4),
                effective_date=str(r.get("effective_date") or "2025-01-01"),
                is_active=bool(r.get("is_active", True)),
                superseded_by=str(r["superseded_by"]) if r.get("superseded_by") else None,
            )
            for r in rows
        ]
        return reranker(query, results)[:top_k] if reranker else results

    # SQLite / local test path: hybrid dense cosine + lexical overlap fused with RRF
    stmt = select(
        document_chunks_table.c.id,
        document_chunks_table.c.source_file,
        document_chunks_table.c.title,
        document_chunks_table.c.chunk_index,
        document_chunks_table.c.content,
        document_chunks_table.c.effective_date,
        document_chunks_table.c.superseded_by,
        document_chunks_table.c.is_active,
        document_chunks_table.c.embedding,
    )
    if not include_superseded:
        stmt = stmt.where(document_chunks_table.c.is_active.is_(True))

    with active_engine.connect() as conn:
        rows = conn.execute(stmt).mappings().all()

    if not rows:
        return []

    q_arr = np.asarray(query_vec, dtype=np.float32)
    q_norm = float(np.linalg.norm(q_arr))
    q_tokens = set(_TOKEN_RE.findall(query.lower()))

    row_by_id: dict[int, dict[str, Any]] = {}
    dense_scored: list[tuple[float, int]] = []
    lexical_scored: list[tuple[float, int]] = []

    for r in rows:
        row_dict = dict(r)
        rid = int(row_dict["id"])
        emb = np.asarray(row_dict["embedding"], dtype=np.float32)
        denom = q_norm * float(np.linalg.norm(emb))
        sim = float(np.dot(q_arr, emb) / denom) if denom > 0.0 else 0.0
        row_dict["_sim"] = sim
        row_by_id[rid] = row_dict
        dense_scored.append((sim, rid))

        lex = _lexical_score(q_tokens, str(row_dict["title"]), str(row_dict["content"]))
        if lex > 0.0:
            lexical_scored.append((lex, rid))

    dense_scored.sort(key=lambda item: item[0], reverse=True)
    lexical_scored.sort(key=lambda item: item[0], reverse=True)

    dense_ids = [rid for _, rid in dense_scored[:candidate_k]]
    lexical_ids = [rid for _, rid in lexical_scored[:candidate_k]]
    fused = reciprocal_rank_fusion(dense_ids, lexical_ids, k=rrf_k)

    results = [
        RetrievedChunk(
            source_file=str(row_by_id[rid]["source_file"]),
            title=str(row_by_id[rid]["title"]),
            chunk_index=int(row_by_id[rid]["chunk_index"]),
            content=str(row_by_id[rid]["content"]),
            similarity=round(max(-1.0, min(1.0, float(row_by_id[rid]["_sim"]))), 4),
            effective_date=str(row_by_id[rid].get("effective_date") or "2025-01-01"),
            is_active=bool(row_by_id[rid].get("is_active", True)),
            superseded_by=(
                str(row_by_id[rid]["superseded_by"])
                if row_by_id[rid].get("superseded_by")
                else None
            ),
        )
        for rid, _ in fused[:top_k]
    ]
    return reranker(query, results)[:top_k] if reranker else results
