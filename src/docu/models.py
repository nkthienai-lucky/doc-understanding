"""Model adapters for the pipeline (optional extra ``models``).

Heavy imports (``torch``, ``sentence_transformers``) are deferred to
construction so importing :mod:`docu` stays cheap and the unit tests need no
models. Both adapters run in-process in bf16 (AMX on supporting CPUs); the
benchmarks showed an out-of-process embedder (Ollama) on the same cores slowed
the rerank step about 2x.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .corpus import normalize_text, strip_accents

EMBED_MODEL = "Qwen/Qwen3-Embedding-0.6B"
RERANK_MODEL = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
QUERY_INSTRUCTION = (
    "Instruct: Given a web search query, retrieve relevant passages\nQuery:"
)


def _bf16() -> Any:
    import torch

    return torch.bfloat16


def prepare_text(text: str) -> str:
    """Accent-stripped, whitespace-normalized form fed to the embedder.

    Stripping accents beat accented input by a wide margin on the smoke set
    (dMRR@5 -0.25, docs/benchmarks) and also makes unaccented queries match.
    """
    return strip_accents(normalize_text(text))


class QwenEmbedder:
    """``Embedder`` backed by Qwen3-Embedding in bf16, L2-normalized."""

    def __init__(self, model: str = EMBED_MODEL, max_seq_length: int = 1024) -> None:
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(
            model, device="cpu", model_kwargs={"torch_dtype": _bf16()}
        )
        self._model.max_seq_length = max_seq_length

    def _encode(self, texts: list[str], batch_size: int) -> list[list[float]]:
        vectors = self._model.encode(
            texts, batch_size=batch_size, convert_to_tensor=True
        )
        array = vectors.float().numpy()
        array = array / abs(array).max(axis=1, keepdims=True)
        array = array / ((array**2).sum(axis=1, keepdims=True) ** 0.5)
        return [row.tolist() for row in array]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._encode([prepare_text(t) for t in texts], batch_size=8)

    def embed_query(self, query: str) -> list[float]:
        return self._encode([f"{QUERY_INSTRUCTION}{prepare_text(query)}"], 1)[0]


class CrossEncoderReranker:
    """``Reranker`` backed by a multilingual MiniLM cross-encoder in bf16."""

    def __init__(self, model: str = RERANK_MODEL, max_length: int = 512) -> None:
        from sentence_transformers import CrossEncoder

        self._model = CrossEncoder(model, device="cpu", max_length=max_length)
        self._model.model.to(_bf16())
        self._model.predict([("a", "b")] * 4, batch_size=4)  # warm-up

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        scores = self._model.predict([(query, p) for p in passages], batch_size=16)
        return [float(s) for s in scores]
