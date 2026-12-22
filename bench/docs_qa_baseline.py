"""M1 baseline: measure docs-qa retrieval on CPU against a Vietnamese question set.

This harness runs docs-qa's *own* code (the installed ``docsqa`` package from a
local docs-qa checkout) so the numbers describe docs-qa, not this repo's copy:

* parse: ``docsqa.parse.parse_pdf`` (Docling),
* chunking: ``docsqa.chunking.chunk_blocks`` with docs-qa's settings
  (512 whitespace tokens, overlap 64),
* embeddings: ``docsqa.embedding.OllamaEmbedder`` (``qwen3-embedding:0.6b``),
* retrievers: V1, V2a, V2b, V2b-norerank, built exactly as ``docsqa.api`` does
  (V1 top 5; dense top 50 -> rerank top 5; RRF k=60 over dense + BM25),
* reranker: ``docsqa.rerank.Reranker`` (``BAAI/bge-reranker-v2-m3``) forced to CPU.

The one deliberate difference is storage: chunks and vectors live in an
in-memory store with *exact* cosine search instead of PostgreSQL + pgvector
HNSW. Exact search can only find the same or better neighbours than HNSW, and
it removes the database round trip, so the latency here is a lower bound for
the dense step of a real docs-qa deployment. The report says so.

Nothing here calls an LLM: answer generation goes through the internal gateway
(ADR-004) and is measured at M3. Question text, corpus text and per-question
rows stay local (``--out`` must point outside the repo, see AGENTS.md).

Usage (on the measuring machine, with Ollama running and docs-qa installed)::

    uv pip install -e ../docs-qa
    python bench/docs_qa_baseline.py --pdf-dir ~/corpus --questions ~/q.jsonl \\
        --out ~/m1-runs/run-001 --threads 8
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

CONFIGS: tuple[str, ...] = ("v1", "v2a", "v2b", "v2b_norerank")
DOCS_QA_CHUNK_SIZE = 512
DOCS_QA_CHUNK_OVERLAP = 64
DOCS_QA_FINAL_K = 5
DOCS_QA_CANDIDATES = 50
DOCS_QA_RRF_K = 60


# --------------------------------------------------------------------------- store


@dataclass(frozen=True)
class _Doc:
    doc_id: str
    source: str
    chunk_count: int


class InMemoryStore:
    """Exact-cosine stand-in for docs-qa's ``VectorStore`` (read paths only).

    Implements what docs-qa's retrievers and ``BM25Index`` call:
    ``search_vector``, ``all_chunks``, ``list_documents`` and
    ``corpus_fingerprint``. ``hit_factory`` builds docs-qa's own ``Hit`` type.
    """

    def __init__(self, hit_factory: Callable[[Any, float], Any]) -> None:
        self._hit = hit_factory
        self._chunks: list[Any] = []
        self._vectors: list[list[float]] = []
        self._docs: dict[str, _Doc] = {}
        self._matrix: Any = None

    def add_document(
        self,
        doc_id: str,
        source: str,
        chunks: Sequence[Any],
        vectors: Sequence[Sequence[float]],
    ) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("one vector per chunk is required")
        if doc_id in self._docs:
            raise ValueError(f"duplicate document {doc_id}")
        self._chunks.extend(chunks)
        self._vectors.extend(_unit(list(map(float, v))) for v in vectors)
        self._docs[doc_id] = _Doc(doc_id, source, len(chunks))
        self._matrix = None

    def search_vector(
        self, query_vector: Sequence[float], k: int, doc_ids: list[str] | None = None
    ) -> list[Any]:
        import numpy as np

        if self._matrix is None:
            self._matrix = np.asarray(self._vectors, dtype=np.float32)
        if not self._chunks:
            return []
        q = np.asarray(_unit(list(map(float, query_vector))), dtype=np.float32)
        scores = self._matrix @ q
        allowed = None if doc_ids is None else set(doc_ids)
        order = np.argsort(-scores, kind="stable")
        out = []
        for index in order:
            chunk = self._chunks[int(index)]
            if allowed is not None and chunk.doc_id not in allowed:
                continue
            out.append(self._hit(chunk, float(scores[int(index)])))
            if len(out) == k:
                break
        return out

    def all_chunks(self, doc_ids: list[str] | None = None) -> list[Any]:
        if doc_ids is None:
            return list(self._chunks)
        allowed = set(doc_ids)
        return [chunk for chunk in self._chunks if chunk.doc_id in allowed]

    def list_documents(self) -> list[_Doc]:
        return sorted(self._docs.values(), key=lambda doc: doc.doc_id)

    def corpus_fingerprint(self) -> tuple[int, int, int]:
        return (1, len(self._docs), len(self._chunks))


def _unit(vector: list[float]) -> list[float]:
    norm = sum(x * x for x in vector) ** 0.5
    return [x / norm for x in vector] if norm else vector


# --------------------------------------------------------------------------- timing


class StageTimer:
    """Accumulates wall time per named stage for the current query."""

    def __init__(self) -> None:
        self.current: dict[str, float] = {}

    def reset(self) -> None:
        self.current = {}

    def add(self, stage: str, seconds: float) -> None:
        self.current[stage] = self.current.get(stage, 0.0) + seconds


class TimedEmbedder:
    def __init__(self, inner: Any, timer: StageTimer) -> None:
        self.inner = inner
        self.timer = timer
        for attr in ("model", "backend", "dim", "identity"):
            if hasattr(inner, attr):
                setattr(self, attr, getattr(inner, attr))

    def embed_query(self, q: str) -> list[float]:
        start = time.perf_counter()
        try:
            return list(self.inner.embed_query(q))
        finally:
            self.timer.add("embed_query", time.perf_counter() - start)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return list(self.inner.embed_documents(texts))


class TimedBM25:
    """Proxy for docs-qa's ``BM25Index`` that times ``search_filtered``."""

    def __init__(self, inner: Any, timer: StageTimer) -> None:
        object.__setattr__(self, "_inner", inner)
        object.__setattr__(self, "_timer", timer)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def search_filtered(
        self, query: str, k: int, doc_ids: list[str] | None = None
    ) -> Any:
        start = time.perf_counter()
        try:
            return self._inner.search_filtered(query, k, doc_ids)
        finally:
            self._timer.add("bm25", time.perf_counter() - start)


class TimedReranker:
    def __init__(self, inner: Any, timer: StageTimer) -> None:
        self.inner = inner
        self.timer = timer

    def rerank(self, query: str, hits: list[Any], top_k: int) -> list[Any]:
        start = time.perf_counter()
        try:
            return list(self.inner.rerank(query, hits, top_k))
        finally:
            self.timer.add("rerank", time.perf_counter() - start)


# --------------------------------------------------------------------------- run


@dataclass
class QuestionRow:
    question_id: str
    config: str
    split: str
    category: str
    recall_at_5: float
    reciprocal_rank: float
    hit_at_5: bool
    total_ms: float
    stages_ms: dict[str, float] = field(default_factory=dict)


def percentile(values: Sequence[float], q: float) -> float:
    """Nearest-rank percentile (q in 0..100); NaN for an empty list."""
    if not values:
        return float("nan")
    ordered = sorted(values)
    rank = max(1, -(-len(ordered) * q // 100))  # ceil without math
    return ordered[int(rank) - 1]


def span_coverage(
    questions: Iterable[Any], chunk_texts: Iterable[str]
) -> tuple[int, int, list[str]]:
    """Ceiling check: how many gold spans exist inside some chunk.

    Uses the metric's own rule (casefolded span contained in casefolded chunk).
    A span that is in no chunk can never score, so coverage below 100% means the
    reported Hit/Recall are capped by the data, not the retrieval.
    Returns ``(total_spans, covered_spans, question_ids_with_uncovered_spans)``.
    """
    texts = [t.casefold() for t in chunk_texts]
    total = covered = 0
    uncovered: list[str] = []
    for question in questions:
        missed = False
        for span in question.gold_spans:
            if not span:
                continue
            total += 1
            if any(span.casefold() in text for text in texts):
                covered += 1
            else:
                missed = True
        if missed:
            uncovered.append(question.id)
    return total, covered, uncovered


def run_questions(
    questions: Iterable[Any],
    retrievers: dict[str, Any],
    timer: StageTimer,
    metrics_fn: Callable[..., Any],
    configs: Sequence[str],
    repeats: int = 1,
    warmup: int = 50,
) -> list[QuestionRow]:
    """Run every question through every config; keep the fastest of ``repeats``.

    ``metrics_fn`` is docs-qa's ``retrieval_metrics(retrieved, gold_pages,
    gold_spans, k)``. Latency is the minimum over repeats (steady state).
    Before timing, each config runs ``warmup`` untimed queries (cycling through
    the questions) so models are loaded and caches warm (docs/03 §6: ~50).
    """
    if repeats <= 0:
        raise ValueError("repeats must be positive")
    questions = list(questions)
    rows: list[QuestionRow] = []
    for config in configs:
        retriever = retrievers[config]
        for i in range(warmup if questions else 0):
            retriever.retrieve(questions[i % len(questions)].text)
        for question in questions:
            best_ms = float("inf")
            best_stages: dict[str, float] = {}
            hits: list[Any] = []
            for _ in range(repeats):
                timer.reset()
                start = time.perf_counter()
                hits = retriever.retrieve(question.text)
                elapsed = (time.perf_counter() - start) * 1000
                if elapsed < best_ms:
                    best_ms = elapsed
                    best_stages = {k: v * 1000 for k, v in timer.current.items()}
            chunks = [hit.chunk for hit in hits]
            scores = metrics_fn(
                chunks, question.gold_pages, question.gold_spans, DOCS_QA_FINAL_K
            )
            best_stages["other"] = max(0.0, best_ms - sum(best_stages.values()))
            rows.append(
                QuestionRow(
                    question_id=question.id,
                    config=config,
                    split=question.split,
                    category=question.category,
                    recall_at_5=scores.recall_at_k,
                    reciprocal_rank=scores.reciprocal_rank,
                    hit_at_5=scores.reciprocal_rank > 0,
                    total_ms=round(best_ms, 3),
                    stages_ms={k: round(v, 3) for k, v in best_stages.items()},
                )
            )
    return rows


def summarize(rows: Sequence[QuestionRow], split: str | None = "dev") -> dict[str, Any]:
    """Aggregate per config. Out-of-scope questions are excluded from accuracy."""
    out: dict[str, Any] = {}
    selected = [r for r in rows if split is None or r.split == split]
    for config in dict.fromkeys(r.config for r in selected):
        config_rows = [r for r in selected if r.config == config]
        scored = [r for r in config_rows if r.category != "out_of_scope"]
        latencies = [r.total_ms for r in config_rows]
        stages = sorted({s for r in config_rows for s in r.stages_ms})
        out[config] = {
            "n_questions": len(config_rows),
            "n_scored": len(scored),
            "recall_at_5": _mean([r.recall_at_5 for r in scored]),
            "hit_at_5": _mean([float(r.hit_at_5) for r in scored]),
            "mrr_at_5": _mean([r.reciprocal_rank for r in scored]),
            "latency_ms": {
                "p50": percentile(latencies, 50),
                "p95": percentile(latencies, 95),
                "max": max(latencies) if latencies else float("nan"),
            },
            "stage_p50_ms": {
                s: percentile([r.stages_ms.get(s, 0.0) for r in config_rows], 50)
                for s in stages
            },
        }
    return out


def _mean(values: Sequence[float]) -> float:
    return statistics.fmean(values) if values else float("nan")


def machine_info(threads: int | None) -> dict[str, Any]:
    """Hardware profile for the Ledger (docs/03 §6); Linux /proc where present."""
    cpu = ""
    flags: set[str] = set()
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name") and not cpu:
                cpu = line.split(":", 1)[1].strip()
            elif line.startswith("flags") and not flags:
                flags = set(line.split(":", 1)[1].split())
    except OSError:
        pass
    cpu = cpu or platform.processor() or "unknown"
    mem_gb = None
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                mem_gb = round(int(line.split()[1]) / 1024 / 1024, 1)
                break
    except (OSError, ValueError):
        pass
    return {
        "cpu": cpu,
        "avx2": "avx2" in flags,
        "avx512f": "avx512f" in flags,
        "amx": "amx_tile" in flags,
        "ram_gb": mem_gb,
        "logical_cpus": os.cpu_count(),
        "torch_threads": threads,
        "python": platform.python_version(),
        "os": platform.platform(terse=True),
    }


def render_markdown(summary: dict[str, Any], meta: dict[str, Any]) -> str:
    lines = [
        "# docs-qa baseline (retrieval only, CPU)",
        "",
        (
            f"- Machine: {meta['machine']['cpu']} ({meta['machine']['logical_cpus']} logical CPUs, "
            f"torch threads {meta['machine']['torch_threads']})"
        ),
        (
            f"- Corpus: {meta['corpus']['documents']} PDF, {meta['corpus']['pages']} pages, "
            f"{meta['corpus']['chunks']} chunks"
        ),
        (
            f"- docs-qa commit: {meta['docs_qa_commit']}; store: in-memory exact cosine "
            "(lower bound for the dense step vs pgvector HNSW)"
        ),
        "",
        "| Config | Hit@5 | Recall@5 | MRR@5 | p50 ms | p95 ms | stage p50 ms |",
        "|---|---|---|---|---|---|---|",
    ]
    for config, row in summary.items():
        stages = ", ".join(f"{k} {v:.0f}" for k, v in row["stage_p50_ms"].items())
        lines.append(
            f"| {config} | {row['hit_at_5']:.3f} | {row['recall_at_5']:.3f} | "
            f"{row['mrr_at_5']:.3f} | {row['latency_ms']['p50']:.0f} | "
            f"{row['latency_ms']['p95']:.0f} | {stages} |"
        )
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- main


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - needs models
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--pdf-dir", type=Path, required=True)
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--configs", default=",".join(CONFIGS))
    parser.add_argument("--threads", type=int, default=None, help="torch CPU threads")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument(
        "--allow-uncovered",
        action="store_true",
        help="measure even if some gold spans are in no chunk (results are then capped)",
    )
    parser.add_argument(
        "--rerank-sample",
        type=int,
        default=0,
        help=(
            "run reranking configs on N evenly spaced questions (1 warmup, 1 repeat) "
            "instead of all; for CPUs too slow to rerank every question"
        ),
    )
    parser.add_argument("--warmup", type=int, default=50)
    parser.add_argument("--ollama-host", default="http://127.0.0.1:11434")
    parser.add_argument("--embed-model", default="qwen3-embedding:0.6b")
    parser.add_argument(
        "--embed-timeout",
        type=float,
        default=60.0,
        help="seconds per Ollama embed request (raise on slow CPUs: ingest batches 64 chunks)",
    )
    parser.add_argument("--reranker-model", default="BAAI/bge-reranker-v2-m3")
    args = parser.parse_args(argv)

    repo_root = Path(__file__).resolve().parents[1]
    if args.out.resolve().is_relative_to(repo_root):
        parser.error(
            "--out must be outside the repository (corpus-derived rows stay local)"
        )

    if args.threads:
        os.environ.setdefault("OMP_NUM_THREADS", str(args.threads))
        import torch

        torch.set_num_threads(args.threads)

    import subprocess

    import docsqa
    from docsqa.bm25 import BM25Index
    from docsqa.chunking import chunk_blocks
    from docsqa.corpus import check_diacritics, doc_id_from_bytes
    from docsqa.embedding import OllamaEmbedder
    from docsqa.eval.dataset import load_questions
    from docsqa.eval.metrics import retrieval_metrics
    from docsqa.parse import parse_pdf
    from docsqa.rerank import Reranker
    from docsqa.retrieval import (
        HybridRetriever,
        RerankRetriever,
        VectorRetriever,
        canonical_text,
    )
    from docsqa.store import Hit

    docs_qa_dir = Path(docsqa.__file__).resolve().parents[2]
    try:
        docs_qa_commit = subprocess.run(
            ["git", "-C", str(docs_qa_dir), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        docs_qa_commit = "unknown"

    timer = StageTimer()
    embedder = TimedEmbedder(
        OllamaEmbedder(
            host=args.ollama_host,
            model=args.embed_model,
            query_instruction="Given a web search query, retrieve relevant passages",
            timeout=args.embed_timeout,
        ),
        timer,
    )
    reranker = TimedReranker(Reranker(args.reranker_model, device="cpu"), timer)
    store = InMemoryStore(lambda chunk, score: Hit(chunk=chunk, score=score))

    ingest_rows = []
    pages_total = 0
    for pdf in sorted(args.pdf_dir.glob("*.pdf")):
        data = pdf.read_bytes()
        doc_id = doc_id_from_bytes(data)
        t0 = time.perf_counter()
        blocks = parse_pdf(pdf, max_pages=1000, timeout_s=3600)
        t1 = time.perf_counter()
        chunks = chunk_blocks(
            blocks,
            doc_id=doc_id,
            size=DOCS_QA_CHUNK_SIZE,
            overlap=DOCS_QA_CHUNK_OVERLAP,
            count_tokens=lambda text: len(text.split()),
        )
        t2 = time.perf_counter()
        vectors = embedder.embed_documents([canonical_text(c.text) for c in chunks])
        t3 = time.perf_counter()
        store.add_document(doc_id, pdf.name, chunks, vectors)
        pages = max((b.page for b in blocks), default=0)
        pages_total += pages
        report = check_diacritics("\n".join(b.text for b in blocks))
        ingest_rows.append(
            {
                "file": pdf.name,
                "sha256_16": doc_id,
                "pages": pages,
                "chunks": len(chunks),
                "parse_s": round(t1 - t0, 2),
                "chunk_s": round(t2 - t1, 3),
                "embed_s": round(t3 - t2, 2),
                "diacritics_valid_ratio": round(report.valid_syllable_ratio, 4),
                "diacritics_passed": report.passed,
            }
        )

    vector50 = VectorRetriever(store, embedder, top_k=DOCS_QA_CANDIDATES)
    bm25 = TimedBM25(BM25Index.from_store(store), timer)
    retrievers = {
        "v1": VectorRetriever(store, embedder, top_k=DOCS_QA_FINAL_K),
        "v2a": RerankRetriever(
            vector50, reranker, candidates=DOCS_QA_CANDIDATES, top_k=DOCS_QA_FINAL_K
        ),
        "v2b": HybridRetriever(
            vector50,
            bm25,
            store,
            reranker=reranker,
            candidates=DOCS_QA_CANDIDATES,
            top_k=DOCS_QA_FINAL_K,
            rrf_k=DOCS_QA_RRF_K,
        ),
        "v2b_norerank": HybridRetriever(
            vector50,
            bm25,
            store,
            reranker=None,
            candidates=DOCS_QA_CANDIDATES,
            top_k=DOCS_QA_FINAL_K,
            rrf_k=DOCS_QA_RRF_K,
        ),
    }

    # held_out runs exactly once, at the end of M5 (docs/03 §4): never from here.
    dev_questions = [q for q in load_questions(args.questions) if q.split == "dev"]
    # Retrieval metrics need gold evidence; out-of-scope (refusal) questions are
    # measured at M3 with the generator, so they are excluded here and counted.
    questions = [q for q in dev_questions if q.category != "out_of_scope"]
    skipped_out_of_scope = len(dev_questions) - len(questions)
    span_total, span_covered, uncovered_ids = span_coverage(
        questions, (c.text for c in store.all_chunks())
    )
    print(f"gold span coverage: {span_covered}/{span_total}", flush=True)
    if span_covered < span_total and not args.allow_uncovered:
        parser.error(
            f"{span_total - span_covered} gold spans are in no chunk "
            f"(questions: {', '.join(uncovered_ids[:10])}); fix the spans or pass "
            "--allow-uncovered"
        )
    configs = [c for c in args.configs.split(",") if c]
    full_configs = [c for c in configs if c == "v2b_norerank" or not args.rerank_sample]
    sampled_configs = [c for c in configs if c not in full_configs]
    rows = run_questions(
        questions,
        retrievers,
        timer,
        retrieval_metrics,
        full_configs,
        repeats=args.repeats,
        warmup=args.warmup,
    )
    sample_ids: list[str] = []
    if sampled_configs:
        step = max(1, len(questions) // args.rerank_sample)
        sample = questions[::step][: args.rerank_sample]
        sample_ids = [q.id for q in sample]
        rows += run_questions(
            sample,
            retrievers,
            timer,
            retrieval_metrics,
            sampled_configs,
            repeats=1,
            warmup=1,
        )
    summary = summarize(rows, split=None)
    meta = {
        "docs_qa_commit": docs_qa_commit,
        "skipped_out_of_scope": skipped_out_of_scope,
        "rerank_sample_ids": sample_ids,
        "span_coverage": {"total": span_total, "covered": span_covered},
        "machine": machine_info(args.threads),
        "corpus": {
            "documents": len(ingest_rows),
            "pages": pages_total,
            "chunks": len(store.all_chunks()),
        },
        "ingest": ingest_rows,
        "settings": {
            "chunk_size": DOCS_QA_CHUNK_SIZE,
            "overlap": DOCS_QA_CHUNK_OVERLAP,
            "final_k": DOCS_QA_FINAL_K,
            "candidates": DOCS_QA_CANDIDATES,
            "rrf_k": DOCS_QA_RRF_K,
            "embed_model": args.embed_model,
            "reranker_model": args.reranker_model,
            "reranker_device": "cpu",
            "repeats": args.repeats,
            "warmup": args.warmup,
            "split": "dev",
        },
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "summary.json").write_text(
        json.dumps({"meta": meta, "summary": summary}, ensure_ascii=False, indent=2)
    )
    (args.out / "rows.jsonl").write_text(
        "".join(json.dumps(asdict(r), ensure_ascii=False) + "\n" for r in rows)
    )
    (args.out / "summary.md").write_text(render_markdown(summary, meta))
    print(render_markdown(summary, meta))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
