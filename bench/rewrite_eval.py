"""LLM query rewriting (issue #82): rewrite each ``dev`` question in the wording of the law,
then retrieve with the original question plus the rewrites and compare coverage.

``rewrite`` calls the LLM gateway once per question (``PRIVACY_MODE=gateway``) and caches
``{id, queries}``; ``evaluate`` reads the cache. Output must stay outside the repository.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import time
from collections import defaultdict
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from bench.pipeline_eval import PRINCIPAL, build_index
from docu.eval.metrics import retrieval_metrics
from docu.eval.stats import paired_bootstrap_ci
from docu.generation import GeneratorError
from docu.pipeline import MAX_EXTRA_QUERIES, RetrievalConfig, Retriever

SYSTEM = (
    "Bạn viết lại câu hỏi của người dân thành các câu truy vấn tìm kiếm bằng thuật ngữ của "
    "văn bản luật Việt Nam (Bộ luật Lao động 2019, Luật Bảo hiểm xã hội 2024). "
    'Chỉ trả về JSON: {"queries": ["...", ...]} gồm 2-4 truy vấn ngắn, mỗi truy vấn một ý '
    "của câu hỏi, dùng thuật ngữ pháp lý (không nêu số điều nếu không chắc)."
)


def parse_queries(raw: str) -> list[str]:
    """The ``queries`` list of a reply (tolerates code fences and a ``<think>`` block)."""
    start, end = raw.find("{"), raw.rfind("}")
    if not 0 <= start < end:
        return []
    try:
        value = json.loads(raw[start : end + 1])
    except json.JSONDecodeError:
        return []
    items = value.get("queries") if isinstance(value, dict) else None
    if not isinstance(items, list):
        return []
    queries = [q.strip() for q in items if isinstance(q, str) and q.strip()]
    return queries[:MAX_EXTRA_QUERIES]


def rewrite_one(generator: Any, question: str, retries: int = 3) -> list[str]:
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": question},
    ]
    for attempt in range(retries + 1):
        try:
            return parse_queries(generator.generate(messages))
        except GeneratorError:
            if attempt == retries:
                return []
            time.sleep(5.0 * (attempt + 1))
    return []


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - needs models
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("rewrite", "evaluate"):
        p = sub.add_parser(name)
        p.add_argument("--questions", type=Path, required=True)
        p.add_argument("--out", type=Path, required=True)
    sub.choices["rewrite"].add_argument("--workers", type=int, default=4)
    sub.choices["rewrite"].add_argument("--max-tokens", type=int, default=3000)
    sub.choices["evaluate"].add_argument("--pdf-dir", type=Path, required=True)
    sub.choices["evaluate"].add_argument("--blocks-cache", type=Path)
    args = parser.parse_args(argv)

    from docu.eval.dataset import load_questions

    questions = [
        q
        for q in load_questions(args.questions)
        if q.split == "dev" and q.category != "out_of_scope"
    ]
    args.out.mkdir(parents=True, exist_ok=True)
    cache = args.out / "rewrites.jsonl"

    if args.cmd == "rewrite":
        from docu.generation import OpenAICompatibleGenerator

        if os.environ.get("PRIVACY_MODE") != "gateway":
            parser.error("set PRIVACY_MODE=gateway (and LLM_GATEWAY_URL/LLM_MODEL/KEY)")
        generator = OpenAICompatibleGenerator(
            os.environ["LLM_GATEWAY_URL"],
            os.environ["LLM_MODEL"],
            os.environ["LLM_GATEWAY_KEY"],
            max_tokens=args.max_tokens,
            timeout=120,
        )
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            results = list(
                pool.map(lambda q: (q.id, rewrite_one(generator, q.text)), questions)
            )
        cache.write_text(
            "\n".join(
                json.dumps({"id": i, "queries": qs}, ensure_ascii=False)
                for i, qs in results
            )
            + "\n",
            encoding="utf-8",
        )
        empty = sum(1 for _, qs in results if not qs)
        print(f"rewrote {len(results)} questions, {empty} without usable rewrites")
        return 0

    import torch

    torch.set_num_threads(4)
    from docu.models import SentenceEmbedder

    rewrites = {
        row["id"]: row["queries"]
        for row in (
            json.loads(line) for line in cache.read_text("utf-8").splitlines() if line
        )
    }
    embedder = SentenceEmbedder()
    index, info = build_index(args.pdf_dir, embedder, args.blocks_cache)
    retriever = Retriever(
        index, embedder, None, RetrievalConfig(cache_size=0, rerank_n=0, top_k=5)
    )
    stats: dict[str, dict[str, defaultdict[str, list[float]]]] = {
        "off": {"r5": defaultdict(list), "full": defaultdict(list)},
        "llm": {"r5": defaultdict(list), "full": defaultdict(list)},
    }
    rr: dict[str, list[float]] = {"off": [], "llm": []}
    for q in questions:
        for mode, extra in (("off", ()), ("llm", rewrites.get(q.id, ()))):
            chunks = [
                h.chunk
                for h in retriever.retrieve(q.text, PRINCIPAL, extra_queries=extra).hits
            ]
            s = retrieval_metrics(chunks, q.gold_pages, q.gold_spans, 5)
            stats[mode]["r5"][q.category].append(s.recall_at_k)
            stats[mode]["full"][q.category].append(float(s.recall_at_k == 1.0))
            rr[mode].append(s.reciprocal_rank)
    m, lo, hi = paired_bootstrap_ci(rr["llm"], rr["off"])
    summary: dict[str, Any] = {
        "index": info,
        "n": len(questions),
        "rewrites_empty": sum(1 for q in questions if not rewrites.get(q.id)),
        "mrr_at_5": {k: statistics.mean(v) for k, v in rr.items()},
        "delta_mrr": {"mean": m, "ci_lo": lo, "ci_hi": hi},
        "categories": {
            cat: {
                mode: {
                    "recall_at_5": statistics.mean(stats[mode]["r5"][cat]),
                    "full_at_5": int(sum(stats[mode]["full"][cat])),
                }
                for mode in ("off", "llm")
            }
            for cat in sorted(stats["off"]["r5"])
        },
    }
    (args.out / "summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
