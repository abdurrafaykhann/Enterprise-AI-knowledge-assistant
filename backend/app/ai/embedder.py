"""Embedding interface. `hash` is an offline deterministic stand-in for tests only: it matches
shared words, not meaning. `fastembed` is the real local ONNX model."""

import hashlib
import math
import re
from typing import Protocol

from app.core.config import get_settings


class Embedder(Protocol):
    model_name: str
    dim: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


class HashEmbedder:
    """Bag-of-words hashing into `dim` buckets, L2-normalised. Not semantic."""

    def __init__(self, dim: int = 384):
        self.dim = dim
        self.model_name = f"hash-{dim}"

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * self.dim
        for tok in re.findall(r"[a-z0-9]+", text.lower()):
            h = int.from_bytes(hashlib.blake2b(tok.encode(), digest_size=8).digest(), "big")
            v[h % self.dim] += 1.0 if (h >> 63) & 1 else -1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


class FastEmbedEmbedder:
    def __init__(self, model_name: str, dim: int):
        from fastembed import TextEmbedding  # imported lazily: heavy, optional at import time

        self.model_name = model_name
        self.dim = dim
        self._model = TextEmbedding(model_name=model_name)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self._model.embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        return [v.tolist() for v in self._model.query_embed(text)][0]


def build_embedder() -> Embedder:
    s = get_settings()
    if s.embedder == "hash":
        return HashEmbedder(s.embedding_dim)
    if s.embedder == "fastembed":
        return FastEmbedEmbedder(s.embedding_model, s.embedding_dim)
    raise ValueError(f"Unknown EMBEDDER '{s.embedder}'")
