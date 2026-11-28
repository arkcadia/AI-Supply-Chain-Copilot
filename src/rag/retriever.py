"""Cosine similarity retriever over pgvector (with exact numpy fallback for SQLite tests)."""

from __future__ import annotations

import numpy as np
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.engine import Engine

from src.core.db import get_readonly_engine
from src.core.schema import document_chunks_table
from src.rag.embeddings import EmbeddingProvider, get_embedder


class RetrievedChunk(BaseModel):
    """Structured RAG retrieval result with source citation and cosine similarity."""

    source_file: str = Field(description="Markdown filename in data/docs/.")
    title: str = Field(description="Document heading title.")
    chunk_index: int = Field(ge=0, description="Zero-based chunk index inside the document.")
    content: str = Field(description="Relevant excerpt text.")
    similarity: float = Field(ge=-1.0, le=1.0, description="Cosine similarity score.")


def search_documents(
    query: str,
    *,
    top_k: int = 4,
    engine: Engine | None = None,
    embedder: EmbeddingProvider | None = None,
) -> list[RetrievedChunk]:
    """Retrieve the top_k most similar document chunks using cosine similarity."""
    if not query.strip():
        return []

    active_embedder = embedder or get_embedder()
    query_vec = active_embedder.embed_query(query)
    active_engine = engine or get_readonly_engine()

    if active_engine.dialect.name == "postgresql":
        vec_literal = "[" + ",".join(f"{float(v):.8f}" for v in query_vec) + "]"
        pg_stmt = text(
            """
            SELECT
                source_file,
                title,
                chunk_index,
                content,
                (embedding <=> CAST(:qvec AS vector)) AS cosine_distance
            FROM document_chunks
            ORDER BY embedding <=> CAST(:qvec AS vector) ASC
            LIMIT :top_k
            """
        )
        with active_engine.connect() as conn:
            rows = conn.execute(pg_stmt, {"qvec": vec_literal, "top_k": top_k}).mappings().all()

        return [
            RetrievedChunk(
                source_file=str(r["source_file"]),
                title=str(r["title"]),
                chunk_index=int(r["chunk_index"]),
                content=str(r["content"]),
                similarity=round(max(-1.0, min(1.0, 1.0 - float(r["cosine_distance"]))), 4),
            )
            for r in rows
        ]

    # Exact numpy cosine similarity path for SQLite / local test engines
    stmt = select(
        document_chunks_table.c.source_file,
        document_chunks_table.c.title,
        document_chunks_table.c.chunk_index,
        document_chunks_table.c.content,
        document_chunks_table.c.embedding,
    )
    with active_engine.connect() as conn:
        rows = conn.execute(stmt).mappings().all()

    if not rows:
        return []

    q_arr = np.asarray(query_vec, dtype=np.float32)
    q_norm = float(np.linalg.norm(q_arr))
    scored: list[tuple[float, dict]] = []
    for r in rows:
        emb = np.asarray(r["embedding"], dtype=np.float32)
        denom = q_norm * float(np.linalg.norm(emb))
        sim = float(np.dot(q_arr, emb) / denom) if denom > 0.0 else 0.0
        scored.append((sim, dict(r)))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [
        RetrievedChunk(
            source_file=str(row["source_file"]),
            title=str(row["title"]),
            chunk_index=int(row["chunk_index"]),
            content=str(row["content"]),
            similarity=round(max(-1.0, min(1.0, sim)), 4),
        )
        for sim, row in scored[:top_k]
    ]
