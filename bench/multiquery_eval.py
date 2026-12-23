"""Coverage / ranking effect of multi-query retrieval on ``dev`` (issue #82).

For each variant (``off``, ``sentence``, ``clause``): R@5 and the number of questions
whose gold spans are *all* in the top 5, per category, plus MRR@5 over all in-scope
questions and its paired bootstrap difference against ``off``. No reranking (the effect
on the candidate stage is what is measured). Output must stay outside the repository.
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from bench.pipeline_eval import PRINCIPAL, build_index
from docu.eval.metrics import retrieval_metrics
from docu.eval.stats import paired_bootstrap_ci
from docu.pipeline import RetrievalConfig, Retriever


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - needs models
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--pdf-dir", type=Path, required=True)
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--blocks-cache", type=Path)
    parser.add_argument("--modes", nargs="+", default=["off", "sentence", "clause"])
    parser.add_argument("--repeat-heading", action="store_true")
    parser.add_argument("--glossary", action="store_true")
    parser.add_argument("--adapter", type=Path, help="query adapter matrix (.npy)")
    parser.add_argument("--glossary-max-df", type=int, default=0)
    args = parser.parse_args(argv)

    import torch

    torch.set_num_threads(4)
    from docu.adapter import QueryAdapter
    from docu.eval.dataset import load_questions
    from docu.models import SentenceEmbedder

    adapter = QueryAdapter.load(args.adapter) if args.adapter else None
    embedder = SentenceEmbedder()
    index, info = build_index(
        args.pdf_dir, embedder, args.blocks_cache, args.repeat_heading
    )
    questions = [
        q
        for q in load_questions(args.questions)
        if q.split == "dev" and q.category != "out_of_scope"
    ]
    results: dict[str, Any] = {}
    rr_by_mode: dict[str, list[float]] = {}
    for mode in args.modes:
        retriever = Retriever(
            index,
            embedder,
            None,
            RetrievalConfig(
                cache_size=0,
                rerank_n=0,
                multi_query=mode,
                top_k=5,
                glossary=args.glossary,
                glossary_max_df=args.glossary_max_df,
            ),
            query_transform=adapter,
        )
        per_cat: dict[str, list[tuple[float, bool]]] = defaultdict(list)
        rrs: list[float] = []
        for q in questions:
            chunks = [h.chunk for h in retriever.retrieve(q.text, PRINCIPAL).hits]
            s = retrieval_metrics(chunks, q.gold_pages, q.gold_spans, 5)
            per_cat[q.category].append((s.recall_at_k, s.recall_at_k == 1.0))
            rrs.append(s.reciprocal_rank)
        rr_by_mode[mode] = rrs
        results[mode] = {
            "mrr_at_5": statistics.mean(rrs),
            "categories": {
                cat: {
                    "n": len(v),
                    "recall_at_5": statistics.mean(r for r, _ in v),
                    "full_at_5": sum(f for _, f in v),
                }
                for cat, v in sorted(per_cat.items())
            },
        }
        print(mode, json.dumps(results[mode]), flush=True)
    if "off" in rr_by_mode:
        for mode in args.modes:
            if mode != "off":
                m, lo, hi = paired_bootstrap_ci(rr_by_mode[mode], rr_by_mode["off"])
                results[mode]["delta_mrr_vs_off"] = {
                    "mean": m,
                    "ci_lo": lo,
                    "ci_hi": hi,
                }
                print(mode, "dMRR vs off", f"{m:+.4f} [{lo:+.4f}, {hi:+.4f}]")
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "summary.json").write_text(
        json.dumps({"index": info, "n": len(questions), "modes": results}, indent=2),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
