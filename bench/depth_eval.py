"""Recall@20 (candidate stage) and nDCG@10 (after rerank) of ``docu.pipeline`` on ``dev``.

Complements ``pipeline_eval.py`` (Hit@5 / MRR@5). A chunk is relevant when it contains a
gold span (the same ground truth as ``pipeline_eval``); Recall@k is the fraction of a
question's gold spans found in the top ``k`` chunks, nDCG uses binary relevance.
Output must stay outside the repository.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from bench.pipeline_eval import PRINCIPAL, build_index
from docu.chunking import Chunk
from docu.eval.metrics import retrieval_metrics
from docu.eval.stats import paired_bootstrap_ci
from docu.pipeline import Reranker, RetrievalConfig, Retriever


def ndcg_at_k(relevant: Sequence[bool], k: int, n_relevant_total: int) -> float:
    """Binary-gain nDCG; the ideal list holds ``min(k, n_relevant_total)`` gains.

    ``relevant[i]`` must be True only for the first chunk covering each gold span
    (see ``_relevance``), so the result never exceeds 1.
    """
    if k <= 0:
        raise ValueError("k must be positive")
    dcg = sum(
        1 / math.log2(rank + 1) for rank, hit in enumerate(relevant[:k], 1) if hit
    )
    ideal = sum(
        1 / math.log2(rank + 1) for rank in range(1, min(k, n_relevant_total) + 1)
    )
    return dcg / ideal if ideal else 0.0


def _relevance(chunks: Sequence[Chunk], spans: Sequence[str]) -> list[bool]:
    """Binary gain per chunk: 1 only when it covers a gold span not covered by an earlier chunk.

    Overlapping chunks that contain the same span give gain once, so nDCG stays <= 1.
    """
    keys = list(dict.fromkeys(s.casefold() for s in spans if s))
    covered: set[str] = set()
    gains: list[bool] = []
    for c in chunks:
        text = c.text.casefold()
        new = {s for s in keys if s in text} - covered
        covered |= new
        gains.append(bool(new))
    return gains


def evaluate_depth(
    retriever: Retriever, questions: Sequence[Any], recall_k: int, ndcg_k: int
) -> tuple[list[float], list[float]]:
    recalls: list[float] = []
    ndcgs: list[float] = []
    for q in questions:
        hits = retriever.retrieve(q.text, PRINCIPAL).hits
        chunks = [h.chunk for h in hits]
        recalls.append(
            retrieval_metrics(chunks, q.gold_pages, q.gold_spans, recall_k).recall_at_k
        )
        rel = _relevance(chunks, q.gold_spans)
        # relevant chunks reachable in the whole corpus are unknown here, so the ideal
        # list assumes as many relevant chunks as gold spans (capped at k)
        ndcgs.append(ndcg_at_k(rel, ndcg_k, len({s for s in q.gold_spans if s})))
    return recalls, ndcgs


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - needs models
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--pdf-dir", type=Path, required=True)
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--blocks-cache", type=Path)
    parser.add_argument("--rerank-model", default="BAAI/bge-reranker-v2-m3")
    parser.add_argument("--rerank-window", type=int, default=160)
    parser.add_argument("--rerank-n", type=int, default=10)
    parser.add_argument("--recall-k", type=int, default=20)
    parser.add_argument("--ndcg-k", type=int, default=10)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args(argv)

    import torch

    torch.set_num_threads(args.threads)
    from docu.eval.dataset import load_questions
    from docu.models import CrossEncoderReranker, SentenceEmbedder, WindowedReranker

    embedder = SentenceEmbedder()
    reranker: Reranker = CrossEncoderReranker(args.rerank_model)
    if args.rerank_window > 0:
        reranker = WindowedReranker(reranker, args.rerank_window)
    index, info = build_index(args.pdf_dir, embedder, args.blocks_cache)
    questions = [
        q
        for q in load_questions(args.questions)
        if q.split == "dev" and q.category != "out_of_scope"
    ]
    depth = max(args.recall_k, args.ndcg_k)
    base = RetrievalConfig(cache_size=0, top_k=depth, rerank_n=0)
    ranked = RetrievalConfig(cache_size=0, top_k=depth, rerank_n=args.rerank_n)
    recall_no, ndcg_no = evaluate_depth(
        Retriever(index, embedder, None, base), questions, args.recall_k, args.ndcg_k
    )
    _recall_rr, ndcg_rr = evaluate_depth(
        Retriever(index, embedder, reranker, ranked),
        questions,
        args.recall_k,
        args.ndcg_k,
    )
    mean, lo, hi = paired_bootstrap_ci(ndcg_rr, ndcg_no)
    summary = {
        "index": info,
        "n": len(questions),
        f"recall_at_{args.recall_k}_no_rerank": statistics.mean(recall_no),
        f"ndcg_at_{args.ndcg_k}_no_rerank": statistics.mean(ndcg_no),
        f"ndcg_at_{args.ndcg_k}_rerank": statistics.mean(ndcg_rr),
        "delta_ndcg_rerank_vs_no_rerank": {"mean": mean, "ci_lo": lo, "ci_hi": hi},
        "rerank": {
            "model": args.rerank_model,
            "window": args.rerank_window,
            "n": args.rerank_n,
        },
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
