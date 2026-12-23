"""Quality / latency frontier of reranker configurations on ``dev`` (one index build).

Each config is ``MODEL:WINDOW:N`` (``mini`` = the default mMiniLM cross-encoder,
``bge`` = ``BAAI/bge-reranker-v2-m3``; ``WINDOW`` 0 scores whole passages). For every
config: MRR@5 on the in-scope questions, the paired bootstrap difference against no
reranking, and the rerank-stage latency (p50/p95 over the questions that were reranked).
Output must stay outside the repository.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from bench.pipeline_eval import build_index, evaluate
from bench.stage_latency import measure
from docu.eval.stats import paired_bootstrap_ci
from docu.pipeline import Reranker, RetrievalConfig, Retriever


def parse_config(spec: str) -> tuple[str, int, int]:
    parts = spec.split(":")
    if len(parts) != 3 or parts[0] not in {"mini", "bge"}:
        raise ValueError(f"config must be mini|bge:WINDOW:N, got {spec!r}")
    window, n = int(parts[1]), int(parts[2])
    if window < 0 or n < 1:
        raise ValueError("WINDOW must be >= 0 and N >= 1")
    return parts[0], window, n


def pick_best(results: dict[str, dict[str, Any]], p95_budget_ms: float) -> str | None:
    """Config with the highest MRR@5 whose rerank-stage p95 is within the budget."""
    eligible = {
        name: r
        for name, r in results.items()
        if r["rerank_p95_ms"] == r["rerank_p95_ms"]
        and r["rerank_p95_ms"] <= p95_budget_ms
    }
    if not eligible:
        return None
    return max(eligible, key=lambda name: (eligible[name]["mrr_at_5"], name))


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - needs models
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--pdf-dir", type=Path, required=True)
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--blocks-cache", type=Path)
    parser.add_argument("--configs", nargs="+", required=True)
    parser.add_argument("--p95-budget-ms", type=float, default=250.0)
    args = parser.parse_args(argv)
    specs = [parse_config(s) for s in args.configs]

    import torch

    torch.set_num_threads(4)
    from docu.eval.dataset import load_questions
    from docu.models import CrossEncoderReranker, SentenceEmbedder, WindowedReranker

    embedder = SentenceEmbedder()
    index, info = build_index(args.pdf_dir, embedder, args.blocks_cache)
    questions = [
        q
        for q in load_questions(args.questions)
        if q.split == "dev" and q.category != "out_of_scope"
    ]
    texts = [q.text for q in questions]
    base_rows = evaluate(
        Retriever(index, embedder, None, RetrievalConfig(cache_size=0, rerank_n=0)),
        questions,
        1,
    )
    base_rr = [r.reciprocal_rank for r in base_rows]
    models: dict[str, Any] = {}
    results: dict[str, dict[str, Any]] = {}
    for kind, window, n in specs:
        name = f"{kind}:{window}:{n}"
        if kind not in models:
            models[kind] = (
                CrossEncoderReranker()
                if kind == "mini"
                else CrossEncoderReranker("BAAI/bge-reranker-v2-m3")
            )
        model: Reranker = models[kind]
        if window > 0:
            model = WindowedReranker(model, window)
        retriever = Retriever(
            index, embedder, model, RetrievalConfig(cache_size=0, rerank_n=n)
        )
        rows = evaluate(retriever, questions, 1)
        rr = [r.reciprocal_rank for r in rows]
        mean, lo, hi = paired_bootstrap_ci(rr, base_rr)
        stages = measure(retriever, texts, 2)
        results[name] = {
            "mrr_at_5": sum(rr) / len(rr),
            "hit_at_5": sum(r.hit for r in rows) / len(rows),
            "delta_mrr": {"mean": mean, "ci_lo": lo, "ci_hi": hi},
            "rerank_p50_ms": stages["rerank"]["p50"],
            "rerank_p95_ms": stages["rerank"]["p95"],
            "total_p95_ms": stages["total"]["p95"],
        }
        print(
            f"{name:12s} MRR@5={results[name]['mrr_at_5']:.3f} "
            f"d={mean:+.3f} [{lo:+.3f},{hi:+.3f}] rerank p50={stages['rerank']['p50']:.0f} "
            f"p95={stages['rerank']['p95']:.0f} ms",
            flush=True,
        )
    summary = {
        "index": info,
        "n": len(questions),
        "baseline_mrr_at_5": sum(base_rr) / len(base_rr),
        "p95_budget_ms": args.p95_budget_ms,
        "configs": results,
        "best_within_budget": pick_best(results, args.p95_budget_ms),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print("best within budget:", summary["best_within_budget"])
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
