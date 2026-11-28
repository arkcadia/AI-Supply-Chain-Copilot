"""RAG document chunking, local embeddings, ingestion, and pgvector retrieval."""

from src.rag.chunker import DocumentChunk, chunk_markdown_document
from src.rag.embeddings import DeterministicHashEmbedder, EmbeddingProvider, get_embedder
from src.rag.ingest import ingest_documents
from src.rag.retriever import RetrievedChunk, search_documents

__all__ = [
    "DeterministicHashEmbedder",
    "DocumentChunk",
    "EmbeddingProvider",
    "RetrievedChunk",
    "chunk_markdown_document",
    "get_embedder",
    "ingest_documents",
    "search_documents",
]
