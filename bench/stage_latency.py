"""Per-stage retrieval latency (in-process, no HTTP, no LLM) on the ``dev`` questions.

Fills the Ledger's stage rows (query embedding, BM25 + vector + RRF, rerank). Every
question is run ``--repeats`` times with the cache off; the first pass is a warm-up and
is dropped. Stage times come from ``RetrievalResult.stage_ms``. Output must stay outside
the repository.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from bench.docs_qa_baseline import percentile
from bench.pipeline_eval import PRINCIPAL, build_index
from docu.pipeline import Reranker, RetrievalConfig, Retriever


def summarize_stage(values: Sequence[float]) -> dict[str, float]:
    if not values:
        return {"n": 0, "p50": float("nan"), "p95": float("nan")}
    return {
        "n": len(values),
        "p50": statistics.median(values),
        "p95": percentile(list(values), 95),
    }


def measure(
    retriever: Retriever, texts: Sequence[str], repeats: int
) -> dict[str, dict[str, float]]:
    for text in texts[:3]:  # warm-up: model kernels, BM25 structures, allocator
        retriever.retrieve(text, PRINCIPAL)
    stages: dict[str, list[float]] = {"embed_query": [], "search": [], "rerank": []}
    totals: list[float] = []
    reranked = 0
    runs = 0
    for _ in range(repeats):
        for text in texts:
            started = time.perf_counter()
            result = retriever.retrieve(text, PRINCIPAL)
            totals.append((time.perf_counter() - started) * 1000)
            runs += 1
            reranked += result.reranked
            for name, values in stages.items():
                if name in result.stage_ms:
                    values.append(result.stage_ms[name])
    out = {name: summarize_stage(vals) for name, vals in stages.items()}
    out["total"] = summarize_stage(totals)
    out["rerank_fraction"] = {
        "n": runs,
        "p50": reranked / runs if runs else 0.0,
        "p95": 0.0,
    }
    return out


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - needs models
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--pdf-dir", type=Path, required=True)
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--blocks-cache", type=Path)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args(argv)

    import torch

    torch.set_num_threads(args.threads)
    from docu.eval.dataset import load_questions
    from docu.models import (
        CrossEncoderReranker,
        SentenceEmbedder,
        WindowedReranker,
    )

    embedder = SentenceEmbedder()
    index, info = build_index(args.pdf_dir, embedder, args.blocks_cache)
    texts = [q.text for q in load_questions(args.questions) if q.split == "dev"]

    def make(reranker: Reranker | None, rerank_n: int) -> Retriever:
        cfg = RetrievalConfig(cache_size=0, rerank_n=rerank_n)
        return Retriever(index, embedder, reranker, cfg)

    configs: dict[str, Any] = {"default_no_rerank": make(None, 0)}
    mini = CrossEncoderReranker()
    configs["mMiniLM_n6"] = make(mini, 6)
    bge = CrossEncoderReranker("BAAI/bge-reranker-v2-m3")
    configs["bge_w160_n6"] = make(WindowedReranker(bge, 160), 6)
    configs["bge_w160_n10"] = make(WindowedReranker(bge, 160), 10)
    results = {name: measure(r, texts, args.repeats) for name, r in configs.items()}
    summary = {
        "index": info,
        "questions": len(texts),
        "repeats": args.repeats,
        "configs": results,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    for name, res in results.items():
        print(
            f"{name:20s} total p50={res['total']['p50']:.0f} p95={res['total']['p95']:.0f} ms | "
            f"embed p50={res['embed_query']['p50']:.0f} search p50={res['search']['p50']:.0f} "
            f"rerank p50={res['rerank']['p50']:.0f} p95={res['rerank']['p95']:.0f} (n={res['rerank']['n']:.0f})",
            flush=True,
        )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
