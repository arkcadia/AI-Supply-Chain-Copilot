"""Ingest Markdown SLA/SOP documents into PostgreSQL pgvector (document_chunks)."""

from __future__ import annotations

import argparse
from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.engine import Engine

from data.generator import DEFAULT_DOCS_DIR, write_rag_documents
from src.core.config import get_settings
from src.core.db import get_engine
from src.core.logging import configure_logging, get_logger
from src.core.schema import document_chunks_table, init_schema
from src.rag.chunker import DocumentChunk, chunk_markdown_document
from src.rag.embeddings import EmbeddingProvider, get_embedder

logger = get_logger(__name__)


def load_and_chunk_directory(
    docs_dir: Path = DEFAULT_DOCS_DIR,
    *,
    max_chars: int = 650,
    overlap_chars: int = 100,
) -> list[DocumentChunk]:
    """Read all sorted *.md files from docs_dir and split into DocumentChunks."""
    md_files = sorted(docs_dir.glob("*.md"))
    chunks: list[DocumentChunk] = []
    for path in md_files:
        text = path.read_text(encoding="utf-8")
        chunks.extend(
            chunk_markdown_document(
                source_file=path.name,
                text=text,
                max_chars=max_chars,
                overlap_chars=overlap_chars,
            )
        )
    return chunks


def ingest_documents(
    *,
    docs_dir: Path = DEFAULT_DOCS_DIR,
    engine: Engine | None = None,
    embedder: EmbeddingProvider | None = None,
    max_chars: int = 650,
    overlap_chars: int = 100,
) -> dict[str, int]:
    """Chunk Markdown documents, compute 384-dim embeddings, and load into document_chunks."""
    if not docs_dir.exists() or not list(docs_dir.glob("*.md")):
        write_rag_documents(docs_dir)

    chunks = load_and_chunk_directory(
        docs_dir,
        max_chars=max_chars,
        overlap_chars=overlap_chars,
    )
    if not chunks:
        return {"files": 0, "chunks": 0}

    active_embedder = embedder or get_embedder()
    vectors = active_embedder.embed_texts([c.content for c in chunks])

    active_engine = engine or get_engine()
    init_schema(active_engine)

    rows = [
        {
            "source_file": chunk.source_file,
            "title": chunk.title,
            "chunk_index": chunk.chunk_index,
            "content": chunk.content,
            "effective_date": chunk.effective_date,
            "superseded_by": chunk.superseded_by,
            "is_active": chunk.is_active,
            "embedding": vector,
        }
        for chunk, vector in zip(chunks, vectors, strict=True)
    ]

    with active_engine.begin() as conn:
        conn.execute(delete(document_chunks_table))
        conn.execute(document_chunks_table.insert(), rows)

    unique_files = len({c.source_file for c in chunks})
    return {"files": unique_files, "chunks": len(rows)}


def main() -> None:
    """CLI entrypoint for `python -m src.rag.ingest`."""
    parser = argparse.ArgumentParser(description="Chunk and embed supply chain Markdown docs.")
    parser.add_argument("--docs-dir", type=Path, default=DEFAULT_DOCS_DIR)
    parser.add_argument(
        "--offline-fallback",
        action="store_true",
        help="Use deterministic local hash embedder instead of SentenceTransformer.",
    )
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)
    embedder = get_embedder(offline_fallback=args.offline_fallback)
    stats = ingest_documents(docs_dir=args.docs_dir, embedder=embedder)
    logger.info("Ingested RAG knowledge base: %s", stats)


if __name__ == "__main__":
    main()
