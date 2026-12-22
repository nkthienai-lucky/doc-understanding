"""Model adapters for the pipeline (optional extra ``models``).

Heavy imports (``torch``, ``sentence_transformers``) are deferred to
construction so importing :mod:`docu` stays cheap and the unit tests need no
models. Both adapters run in-process (bf16 on CPUs with native bf16, float32
otherwise, see ``compute_dtype``); the benchmarks showed an out-of-process
embedder (Ollama) on the same cores slowed the rerank step about 2x.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .bm25 import tokenize_vi
from .corpus import normalize_text
from .pipeline import Reranker

# Vector model chosen on the smoke + paraphrased sets (docs/benchmarks, round 16):
# fine-tuned bge-m3, Apache-2.0. Its training data is not published, so leakage of
# the evaluation corpus cannot be excluded; the plain bge-m3 base (MIT) is the
# conservative alternative. Override with ``DOCU_EMBED_MODEL``.
EMBED_MODEL = "AITeamVN/Vietnamese_Embedding"
RERANK_MODEL = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
QWEN_QUERY_INSTRUCTION = (
    "Instruct: Given a web search query, retrieve relevant passages\nQuery:"
)


def cpu_has_fast_bf16(cpuinfo: str | None = None) -> bool:
    """True when the CPU has native bf16 maths (AMX or AVX512-BF16).

    Without it PyTorch emulates bf16 matmuls: measured 25x slower than float32 on a
    4 vCPU Xeon with AVX512F only (5.3 s instead of 0.2 s per 512-word chunk,
    docs/benchmarks, round 32). ``cpuinfo`` is injectable for tests.
    """
    if cpuinfo is None:
        try:
            with open("/proc/cpuinfo", encoding="utf-8") as handle:
                cpuinfo = handle.read()
        except OSError:
            return False
    flags: set[str] = set()
    for line in cpuinfo.splitlines():
        if line.startswith("flags"):
            flags.update(line.partition(":")[2].split())
            break
    return bool(flags & {"amx_bf16", "avx512_bf16"})


def compute_dtype(choice: str | None = None, cpuinfo: str | None = None) -> Any:
    """Model dtype: ``DOCU_DTYPE`` = ``auto`` (default), ``bfloat16`` or ``float32``.

    ``auto`` picks bfloat16 only on CPUs with native bf16 (see ``cpu_has_fast_bf16``)
    and float32 otherwise, so the same image is fast on AMX hardware and not
    pathologically slow elsewhere.
    """
    import os

    import torch

    choice = (choice or os.environ.get("DOCU_DTYPE") or "auto").lower()
    if choice in ("bfloat16", "bf16"):
        return torch.bfloat16
    if choice in ("float32", "fp32"):
        return torch.float32
    if choice != "auto":
        raise ValueError("DOCU_DTYPE must be auto, bfloat16 or float32")
    return torch.bfloat16 if cpu_has_fast_bf16(cpuinfo) else torch.float32


def prepare_text(text: str) -> str:
    """NFC + collapsed whitespace; diacritics are **kept**.

    Dense retrieval on the paraphrased question set: Hit@5 0.74 with diacritics
    kept on both sides, 0.18 with them stripped (docs/benchmarks, round 16). An
    earlier "strip is better" result was an artefact of a retriever that stripped
    only the query. Unaccented queries are still served by BM25, whose tokens
    include the accent-stripped form.
    """
    return normalize_text(text)


class SentenceEmbedder:
    """``Embedder`` backed by any sentence-transformers model in bf16, L2-normalized.

    ``query_prefix`` / ``document_prefix`` cover models that need them (e5 uses
    ``query: `` / ``passage: ``; Qwen3-Embedding uses an instruction on queries).
    """

    def __init__(
        self,
        model: str = EMBED_MODEL,
        max_seq_length: int = 1024,
        query_prefix: str = "",
        document_prefix: str = "",
    ) -> None:
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(
            model, device="cpu", model_kwargs={"torch_dtype": compute_dtype()}
        )
        self._model.max_seq_length = max_seq_length
        self._query_prefix = query_prefix
        self._document_prefix = document_prefix

    def _encode(self, texts: list[str], batch_size: int) -> list[list[float]]:
        vectors = self._model.encode(
            texts, batch_size=batch_size, convert_to_tensor=True
        )
        array = vectors.float().numpy()
        array = array / ((array**2).sum(axis=1, keepdims=True) ** 0.5)
        return [row.tolist() for row in array]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._encode(
            [self._document_prefix + prepare_text(t) for t in texts], batch_size=4
        )

    def embed_query(self, query: str) -> list[float]:
        return self._encode([self._query_prefix + prepare_text(query)], 1)[0]


def QwenEmbedder(
    model: str = "Qwen/Qwen3-Embedding-0.6B", max_seq_length: int = 1024
) -> SentenceEmbedder:
    return SentenceEmbedder(model, max_seq_length, query_prefix=QWEN_QUERY_INSTRUCTION)


class CrossEncoderReranker:
    """``Reranker`` backed by a multilingual MiniLM cross-encoder in bf16."""

    def __init__(self, model: str = RERANK_MODEL, max_length: int = 512) -> None:
        from sentence_transformers import CrossEncoder

        self._model = CrossEncoder(model, device="cpu", max_length=max_length)
        self._model.model.to(compute_dtype())
        self._model.predict([("a", "b")] * 4, batch_size=4)  # warm-up

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        scores = self._model.predict([(query, p) for p in passages], batch_size=16)
        return [float(s) for s in scores]


class WindowedReranker:
    """Score only the best window of each passage (round 24).

    Cross-encoder cost grows with the passage length, and most of a 512-word chunk is
    irrelevant to a question. The window with the most query-term overlap is scored
    instead of the whole chunk: ~2.3x faster with a quality difference to the full
    chunk inside the noise (docs/benchmarks, round 24).
    """

    def __init__(self, inner: Reranker, words: int = 160, stride: int | None = None):
        if words <= 0:
            raise ValueError("window must be positive")
        self.inner = inner
        self.words = words
        self.stride = stride or max(1, words // 2)

    def best_window(self, query_terms: set[str], text: str) -> str:
        words = text.split()
        if len(words) <= self.words:
            return text
        starts = range(0, len(words) - self.words + self.stride, self.stride)
        windows = [" ".join(words[i : i + self.words]) for i in starts]
        return max(windows, key=lambda w: len(query_terms & set(tokenize_vi(w))))

    def score(self, query: str, passages: Sequence[str]) -> Sequence[float]:
        terms = set(tokenize_vi(query))
        return self.inner.score(query, [self.best_window(terms, p) for p in passages])


def torch_matmul(matrix: Any, query: Any) -> Any:
    """``matrix @ query`` with PyTorch (zero-copy views), for the inference thread.

    Shares PyTorch's OpenMP pool with the embedder; NumPy/OpenBLAS threads spin
    after a large product and slow the embedder ~3x (docs/benchmarks, round 18).
    """
    import torch

    # The query arrives in the matrix's dtype (float32 or float16 index storage).
    return torch.from_numpy(matrix).mv(torch.from_numpy(query)).numpy()
