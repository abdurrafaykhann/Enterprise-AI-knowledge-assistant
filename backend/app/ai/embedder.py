"""Embedding interface. `hash` is an offline deterministic stand-in for tests only: it matches
shared words, not meaning. `fastembed` is the real local ONNX model. `gemini` is hosted
embeddings for environments that cannot run a local model (serverless)."""

import hashlib
import math
import re
import time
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


class GeminiEmbedder:
    """Hosted embeddings (Google `gemini-embedding-001`, truncated to `dim` and re-normalised).

    Used where a local model cannot run (serverless). Needs GOOGLE_API_KEY. Document and query
    vectors use Google's separate task types, which improves retrieval. Never logs the key.
    """

    BASE = "https://generativelanguage.googleapis.com/v1beta/models"
    BATCH = 50

    def __init__(self, api_key: str, model: str, dim: int, transport=None):
        import httpx  # lazy: keeps httpx out of the offline path

        if not api_key:
            raise ValueError("EMBEDDER=gemini needs GOOGLE_API_KEY")
        self.model_name = model.removeprefix("models/")
        self.dim = dim
        self._http = httpx.Client(
            timeout=30, transport=transport, headers={"x-goog-api-key": api_key}
        )

    @staticmethod
    def _unit(values: list[float]) -> list[float]:
        norm = math.sqrt(sum(v * v for v in values)) or 1.0
        return [v / norm for v in values]

    def _post(self, path: str, body: dict) -> dict:
        import httpx

        last = "unknown error"
        for attempt in range(4):
            try:
                resp = self._http.post(f"{self.BASE}/{self.model_name}:{path}", json=body)
            except httpx.HTTPError as exc:
                last = type(exc).__name__
            else:
                if resp.status_code == 200:
                    return resp.json()
                last = "rate limited" if resp.status_code == 429 else f"HTTP {resp.status_code}"
                if resp.status_code not in (429, 500, 503):
                    break
            time.sleep(1.5 * (attempt + 1))
        raise EmbeddingError(f"gemini embedding request failed ({last})")

    def _request(self, text: str, task: str) -> dict:
        return {
            "model": f"models/{self.model_name}",
            "content": {"parts": [{"text": text}]},
            "taskType": task,
            "outputDimensionality": self.dim,
        }

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), self.BATCH):
            batch = texts[i : i + self.BATCH]
            data = self._post(
                "batchEmbedContents",
                {"requests": [self._request(t, "RETRIEVAL_DOCUMENT") for t in batch]},
            )
            out.extend(self._unit(e["values"]) for e in data["embeddings"])
        return out

    def embed_query(self, text: str) -> list[float]:
        data = self._post("embedContent", self._request(text, "RETRIEVAL_QUERY"))
        return self._unit(data["embedding"]["values"])


class EmbeddingError(RuntimeError):
    """Hosted embedding service failure (message is safe to show; never includes the key)."""


def build_embedder() -> Embedder:
    s = get_settings()
    if s.embedder == "hash":
        return HashEmbedder(s.embedding_dim)
    if s.embedder == "gemini":
        return GeminiEmbedder(s.google_api_key, s.embedding_model, s.embedding_dim)
    if s.embedder == "fastembed":
        return FastEmbedEmbedder(s.embedding_model, s.embedding_dim)
    raise ValueError(f"Unknown EMBEDDER '{s.embedder}'")
