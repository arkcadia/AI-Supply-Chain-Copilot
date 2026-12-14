"""Local embedding providers (sentence-transformers all-MiniLM-L6-v2 + offline hash fallback)."""

from __future__ import annotations

import hashlib
import re
from functools import lru_cache
from typing import Protocol

import numpy as np

from src.core.config import get_settings


class EmbeddingProvider(Protocol):
    """Protocol implemented by local embedding backends."""

    dim: int

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Encode a list of texts into L2-normalized dense vectors."""

    def embed_query(self, query: str) -> list[float]:
        """Encode a single search query into an L2-normalized dense vector."""


class SentenceTransformerEmbedder:
    """100% local dense embedder backed by sentence-transformers/all-MiniLM-L6-v2."""

    def __init__(
        self,
        model_name: str = "sentence-transformers/all-MiniLM-L6-v2",
        dim: int = 384,
    ) -> None:
        self.model_name = model_name
        self.dim = dim
        self._model = None

    def _load_model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name, device="cpu")
        return self._model

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._load_model()
        vectors = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return [[float(x) for x in row] for row in vectors]

    def embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query])[0]


class DeterministicHashEmbedder:
    """Offline, zero-download bag-of-tokens + character-trigram hashed embedder (384-dim).

    Preserves lexical similarity cleanly for fast offline unit tests and CI environments
    without requiring HuggingFace model downloads.
    """

    _TOKEN_RE = re.compile(r"[a-z0-9]+")

    def __init__(self, dim: int = 384) -> None:
        self.dim = dim

    def _encode_one(self, text: str) -> list[float]:
        vec = np.zeros(self.dim, dtype=np.float32)
        tokens = self._TOKEN_RE.findall(text.lower())
        if not tokens:
            return vec.tolist()

        # Token unigrams + bigrams for strong phrase/entity matching
        features: list[tuple[str, float]] = [(tok, 2.0) for tok in tokens]
        features.extend((f"{tokens[i]}_{tokens[i + 1]}", 1.5) for i in range(len(tokens) - 1))
        for feat, weight in features:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign * weight

        norm = float(np.linalg.norm(vec))
        if norm > 0.0:
            vec /= norm
        return [float(x) for x in vec]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._encode_one(t) for t in texts]

    def embed_query(self, query: str) -> list[float]:
        return self._encode_one(query)


@lru_cache(maxsize=2)
def get_embedder(*, offline_fallback: bool = False) -> EmbeddingProvider:
    """Return the configured local embedder (SentenceTransformer by default)."""
    settings = get_settings()
    if offline_fallback or settings.use_hash_embedder:
        return DeterministicHashEmbedder(dim=settings.embedding_dim)
    return SentenceTransformerEmbedder(
        model_name=settings.embedding_model,
        dim=settings.embedding_dim,
    )
