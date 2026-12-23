"""Evaluate this repo's own pipeline (``docu.pipeline``) on a question file.

Unlike ``docs_qa_baseline.py`` this uses no docs-qa code: parsing, chunking,
embedding, retrieval and metrics all come from ``docu``. It reproduces the
configuration chosen in docs/benchmarks/2026-12-21-m1-rerank-experiments.md and
doubles as a regression check (``--min-hit`` / ``--min-mrr`` fail the run).

Needs the ``parse`` and ``models`` extras, a CPU with enough RAM, and Hugging
Face access on the first run. Output must stay outside the repository.
"""

from __future__ import annotations

import argparse
import json
import pickle
import statistics
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bench.docs_qa_baseline import percentile, span_coverage
from bench.heldout_guard import HeldOutError, guard_for_cli
from docu.chunking import Chunk, chunk_blocks
from docu.corpus import doc_id_from_bytes
from docu.eval.metrics import retrieval_metrics
from docu.eval.stats import paired_bootstrap_ci
from docu.pipeline import (
    DocumentRecord,
    Embedder,
    HybridIndex,
    Principal,
    Reranker,
    RetrievalConfig,
    Retriever,
)

CHUNK_SIZE = 512
CHUNK_OVERLAP = 64
PRINCIPAL = Principal("eval")


@dataclass
class Row:
    question_id: str
    category: str
    hit: float
    reciprocal_rank: float
    total_ms: float
    reranked: bool


def evaluate(
    retriever: Retriever, questions: Sequence[Any], repeats: int = 2, warmup: int = 3
) -> list[Row]:
    """Run every question; keep the fastest of ``repeats`` (steady state)."""
    for question in list(questions)[:warmup]:
        retriever.retrieve(question.text, PRINCIPAL)
    rows: list[Row] = []
    for question in questions:
        best_ms = float("inf")
        result = None
        for _ in range(repeats):
            start = time.perf_counter()
            attempt = retriever.retrieve(question.text, PRINCIPAL)
            elapsed = (time.perf_counter() - start) * 1000
            if elapsed < best_ms:
                best_ms, result = elapsed, attempt
        assert result is not None
        scores = retrieval_metrics(
            [h.chunk for h in result.hits],
            question.gold_pages,
            question.gold_spans,
            retriever.config.top_k,
        )
        rows.append(
            Row(
                question.id,
                question.category,
                float(scores.reciprocal_rank > 0),
                scores.reciprocal_rank,
                best_ms,
                result.reranked,
            )
        )
    return rows


def summarize(rows: Sequence[Row]) -> dict[str, float]:
    ms = [r.total_ms for r in rows]
    return {
        "n": float(len(rows)),
        "hit_at_5": statistics.mean(r.hit for r in rows),
        "mrr_at_5": statistics.mean(r.reciprocal_rank for r in rows),
        "p50_ms": statistics.median(ms),
        "p95_ms": percentile(ms, 95),
        "rerank_fraction": statistics.mean(float(r.reranked) for r in rows),
    }


def build_index(
    pdf_dir: Path,
    embedder: Embedder,
    cache: Path | None,
    repeat_heading: bool = False,
) -> tuple[HybridIndex, dict[str, Any]]:
    from docu.parse import parse_pdf

    blocks: dict[str, tuple[str, Any]] = (
        pickle.loads(cache.read_bytes()) if cache and cache.exists() else {}
    )
    index = HybridIndex()
    info: dict[str, Any] = {"documents": 0, "chunks": 0}
    for pdf in sorted(pdf_dir.glob("*.pdf")):
        doc_id = doc_id_from_bytes(pdf.read_bytes())
        if doc_id not in blocks:
            blocks[doc_id] = (pdf.name, parse_pdf(pdf, max_pages=1000, timeout_s=3600))
        chunks: list[Chunk] = chunk_blocks(
            blocks[doc_id][1],
            doc_id=doc_id,
            size=CHUNK_SIZE,
            overlap=CHUNK_OVERLAP,
            count_tokens=lambda text: len(text.split()),
            repeat_heading=repeat_heading,
        )
        vectors = embedder.embed_documents([c.text for c in chunks])
        index.add_document(
            DocumentRecord(doc_id, PRINCIPAL.tenant, "v1"), chunks, vectors
        )
        info["documents"] += 1
        info["chunks"] += len(chunks)
    if cache:
        cache.write_bytes(pickle.dumps(blocks))
    return index, info


def gate_failed(arm: dict[str, Any], min_hit: float, min_mrr: float) -> bool:
    """True when the gated arm's Hit@5 or MRR@5 is below the required minimum."""
    return bool(arm["hit_at_5"] < min_hit or arm["mrr_at_5"] < min_mrr)


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - needs models
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--pdf-dir", type=Path, required=True)
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--blocks-cache", type=Path, default=None)
    parser.add_argument(
        "--embed-model", default=None, help="default: docu.models.EMBED_MODEL"
    )
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--min-hit", type=float, default=0.0)
    parser.add_argument("--min-mrr", type=float, default=0.0)
    parser.add_argument(
        "--gate-arm",
        choices=["no_rerank", "rerank"],
        default="rerank",
        help="which arm --min-hit/--min-mrr are checked against",
    )
    parser.add_argument("--allow-uncovered", action="store_true")
    parser.add_argument("--split", choices=["dev", "held_out"], default="dev")
    parser.add_argument("--confirm-held-out-once", action="store_true")
    parser.add_argument(
        "--rerank-model",
        default=None,
        help="cross-encoder to evaluate as the `rerank` arm (default: docu.models.RERANK_MODEL)",
    )
    parser.add_argument(
        "--rerank-window",
        type=int,
        default=0,
        help="score only the best window of this many words per passage (0 = whole passage)",
    )
    parser.add_argument("--rerank-n", type=int, default=6)
    parser.add_argument("--adapter", type=Path, help="query adapter matrix (.npy)")
    parser.add_argument(
        "--multi-query", choices=["off", "sentence", "clause"], default="off"
    )
    parser.add_argument(
        "--also-unaccented",
        action="store_true",
        help="also evaluate the same questions with diacritics stripped "
        "(`dev-unaccented`, ADR-007)",
    )
    args = parser.parse_args(argv)
    try:
        guard_for_cli(args.split, args.confirm_held_out_once, "pipeline_eval")
    except HeldOutError as error:
        parser.error(str(error))
    repo_root = Path(__file__).resolve().parents[1]
    if args.out.resolve().is_relative_to(repo_root):
        parser.error("--out must be outside the repository")

    import torch

    torch.set_num_threads(args.threads)
    from docu.eval.dataset import load_questions
    from docu.models import CrossEncoderReranker, SentenceEmbedder, WindowedReranker

    embedder = (
        SentenceEmbedder(args.embed_model) if args.embed_model else SentenceEmbedder()
    )
    from docu.adapter import QueryAdapter

    adapter = QueryAdapter.load(args.adapter) if args.adapter else None
    reranker: Reranker = (
        CrossEncoderReranker(args.rerank_model)
        if args.rerank_model
        else CrossEncoderReranker()
    )
    if args.rerank_window > 0:
        reranker = WindowedReranker(reranker, args.rerank_window)
    index, info = build_index(args.pdf_dir, embedder, args.blocks_cache)
    questions = [
        q
        for q in load_questions(args.questions)
        if q.split == args.split and q.category != "out_of_scope"
    ]
    total, covered, uncovered = span_coverage(
        questions, (c.text for c in index.all_chunks())
    )
    print(f"gold span coverage: {covered}/{total}", flush=True)
    if covered < total and not args.allow_uncovered:
        parser.error(f"{total - covered} gold spans are in no chunk: {uncovered[:10]}")

    results: dict[str, list[Row]] = {}
    for name, rr in (("no_rerank", None), ("rerank", reranker)):
        cfg = RetrievalConfig(
            cache_size=0, rerank_n=args.rerank_n, multi_query=args.multi_query
        )
        results[name] = evaluate(
            Retriever(index, embedder, rr, cfg, query_transform=adapter),
            questions,
            args.repeats,
        )
    if args.also_unaccented:
        from dataclasses import replace

        from docu.corpus import strip_accents

        stripped = [replace(q, text=strip_accents(q.text)) for q in questions]
        for name, rr in (("no_rerank", None), ("rerank", reranker)):
            results[f"unaccented_{name}"] = evaluate(
                Retriever(
                    index,
                    embedder,
                    rr,
                    query_transform=adapter,
                    config=RetrievalConfig(
                        cache_size=0,
                        rerank_n=args.rerank_n,
                        multi_query=args.multi_query,
                    ),
                ),
                stripped,
                args.repeats,
            )
    summary = {k: summarize(v) for k, v in results.items()}
    mean, lo, hi = paired_bootstrap_ci(
        [r.reciprocal_rank for r in results["rerank"]],
        [r.reciprocal_rank for r in results["no_rerank"]],
    )
    summary["delta_mrr_rerank_vs_no_rerank"] = {"mean": mean, "ci_lo": lo, "ci_hi": hi}
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "summary.json").write_text(
        json.dumps({"index": info, "summary": summary}, indent=2), encoding="utf-8"
    )
    for name in [k for k in results]:
        s = summary[name]
        print(
            f"{name:20s} Hit@5={s['hit_at_5']:.3f} MRR@5={s['mrr_at_5']:.3f} "
            f"p50={s['p50_ms']:.0f} p95={s['p95_ms']:.0f} ms rerank_fraction={s['rerank_fraction']:.2f}"
        )
    print(f"dMRR rerank vs no_rerank: {mean:+.3f} [{lo:+.3f}, {hi:+.3f}]")
    if gate_failed(summary[args.gate_arm], args.min_hit, args.min_mrr):
        print("REGRESSION: below the required Hit@5/MRR@5")
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
