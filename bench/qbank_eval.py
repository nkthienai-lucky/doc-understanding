"""Question-bank retrieval channel (ADR-006, issue #60): generate, then evaluate on ``dev``.

``generate`` asks an LLM (through the gateway, ``PRIVACY_MODE=gateway``) for a few
grounded questions per chunk (``docu.synth`` validates that the evidence is verbatim);
``evaluate`` adds a third RRF channel that ranks chunks by the best cosine between the
user's question and that chunk's generated questions, and compares MRR@5 with the
default hybrid (dense + BM25). Synthetic questions never enter ``dev``/``held-out``.
Output must stay outside the repository.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from bench.pipeline_eval import PRINCIPAL, build_index
from docu.bm25 import reciprocal_rank_fusion
from docu.synth import SyntheticQuestion, SynthStats, generate_for_chunks


def rank_by_bank(
    query: npt.NDArray[np.float32],
    bank: npt.NDArray[np.float32],
    chunk_ids: Sequence[str],
    k: int,
) -> list[str]:
    """Chunks ordered by the best cosine between ``query`` and their questions."""
    if len(chunk_ids) == 0:
        return []
    scores = bank @ query
    best: dict[str, float] = {}
    for score, cid in zip(scores.tolist(), chunk_ids, strict=True):
        if cid not in best or score > best[cid]:
            best[cid] = score
    ordered = sorted(best, key=lambda cid: (-best[cid], cid))
    return ordered[:k]


def validate_bank(
    bank: Sequence[dict[str, Any]], known_chunk_ids: Iterable[str]
) -> None:
    """Fail loudly when ``bank.jsonl`` is empty or was built for another index."""
    if not bank:
        raise ValueError("bank.jsonl is empty; run `generate` first")
    known = set(known_chunk_ids)
    missing = sorted({str(b["chunk_id"]) for b in bank} - known)
    if missing:
        raise ValueError(
            f"bank.jsonl does not match the index: {len(missing)} chunk_id(s) not found,"
            f" e.g. {missing[:3]}; regenerate the bank for this corpus"
        )


def generate_parallel(
    generator: Any, chunks: Sequence[Any], n_per_chunk: int, name: str, workers: int
) -> tuple[list[SyntheticQuestion], SynthStats]:
    slices = [list(chunks[i::workers]) for i in range(workers)]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        parts = list(
            pool.map(
                lambda part: generate_for_chunks(generator, part, n_per_chunk, name),
                slices,
            )
        )
    stats = SynthStats()
    questions: list[SyntheticQuestion] = []
    for items, part_stats in parts:
        questions.extend(items)
        stats.chunks += part_stats.chunks
        stats.generation_failures += part_stats.generation_failures
        stats.unparsable += part_stats.unparsable
        stats.rejected.update(part_stats.rejected)
    stats.kept = len(questions)
    return questions, stats


def _unit(vectors: Any) -> npt.NDArray[np.float32]:
    matrix = np.asarray(vectors, dtype=np.float32)
    if matrix.ndim == 1:
        matrix = matrix[None, :]
    norms = np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-12)
    return np.asarray(matrix / norms, dtype=np.float32)


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - needs models
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("generate", "evaluate"):
        p = sub.add_parser(name)
        p.add_argument("--pdf-dir", type=Path, required=True)
        p.add_argument("--out", type=Path, required=True)
        p.add_argument("--blocks-cache", type=Path)
    sub.choices["generate"].add_argument("--per-chunk", type=int, default=3)
    sub.choices["generate"].add_argument("--workers", type=int, default=4)
    sub.choices["generate"].add_argument("--max-tokens", type=int, default=2000)
    sub.choices["evaluate"].add_argument("--questions", type=Path, required=True)
    sub.choices["evaluate"].add_argument("--bank-weight", type=float, default=1.0)
    args = parser.parse_args(argv)

    import torch

    torch.set_num_threads(4)
    from docu.models import SentenceEmbedder

    embedder = SentenceEmbedder()
    index, info = build_index(args.pdf_dir, embedder, args.blocks_cache)
    args.out.mkdir(parents=True, exist_ok=True)
    bank_path = args.out / "bank.jsonl"

    if args.cmd == "generate":
        from docu.generation import OpenAICompatibleGenerator

        if os.environ.get("PRIVACY_MODE") != "gateway":
            parser.error("set PRIVACY_MODE=gateway (and LLM_GATEWAY_URL/LLM_MODEL/KEY)")
        generator = OpenAICompatibleGenerator(
            os.environ["LLM_GATEWAY_URL"],
            os.environ["LLM_MODEL"],
            os.environ["LLM_GATEWAY_KEY"],
            max_tokens=args.max_tokens,
            timeout=120,  # provider_http rejects anything above 120 s
        )
        questions, stats = generate_parallel(
            generator,
            index.all_chunks(),
            args.per_chunk,
            os.environ["LLM_MODEL"],
            args.workers,
        )
        bank_path.write_text(
            "\n".join(json.dumps(q.__dict__, ensure_ascii=False) for q in questions)
            + "\n",
            encoding="utf-8",
        )
        report = {
            "chunks": stats.chunks,
            "kept": stats.kept,
            "failures": stats.generation_failures,
            "unparsable": stats.unparsable,
            "rejected": dict(stats.rejected),
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    from docu.eval.dataset import load_questions
    from docu.eval.stats import paired_bootstrap_ci

    bank = [
        json.loads(line) for line in bank_path.read_text("utf-8").splitlines() if line
    ]
    try:
        validate_bank(bank, (c.chunk_id for c in index.all_chunks()))
    except ValueError as error:
        parser.error(str(error))
    bank_vecs = _unit(embedder.embed_documents([b["question"] for b in bank]))
    bank_ids = [b["chunk_id"] for b in bank]
    shard = index.shard_for(PRINCIPAL)
    allowed = shard.allowed_docs(PRINCIPAL)
    dev_questions = [
        item
        for item in load_questions(args.questions)
        if item.split == "dev" and item.category != "out_of_scope"
    ]
    base_rr: list[float] = []
    bank_rr: list[float] = []
    for item in dev_questions:
        qvec = embedder.embed_query(item.text)
        vec_ids = shard.search_vector(qvec, 50, allowed)
        bm_ids = shard.search_bm25(item.text, 50, allowed)
        bank_rank = rank_by_bank(_unit(qvec)[0], bank_vecs, bank_ids, 50)
        keys = [s.casefold() for s in item.gold_spans if s]

        def rr(order: list[str], keys: list[str] = keys) -> float:
            for rank, cid in enumerate(order[:5], 1):
                if any(k in shard.chunk(cid).text.casefold() for k in keys):
                    return 1 / rank
            return 0.0

        base = [c for c, _ in reciprocal_rank_fusion([vec_ids, bm_ids], 10, [2.0, 0.5])]
        withb = [
            c
            for c, _ in reciprocal_rank_fusion(
                [vec_ids, bm_ids, bank_rank], 10, [2.0, 0.5, args.bank_weight]
            )
        ]
        base_rr.append(rr(base))
        bank_rr.append(rr(withb))
    mean, lo, hi = paired_bootstrap_ci(bank_rr, base_rr)
    summary = {
        "index": info,
        "n_questions": len(dev_questions),
        "bank_size": len(bank),
        "bank_weight": args.bank_weight,
        "mrr5_baseline": statistics.mean(base_rr),
        "mrr5_with_bank": statistics.mean(bank_rr),
        "delta_mrr": {"mean": mean, "ci_lo": lo, "ci_hi": hi},
    }
    (args.out / "summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
