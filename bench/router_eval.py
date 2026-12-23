"""Offline study of a "can we stop at stage A?" router on the ``dev`` split (issue #58).

Stage A returns the top retrieved passage without calling an LLM. Stopping is *correct*
when the question has an answer and the top-1 chunk contains a gold span; it is a
*wrong stop* otherwise (the top-1 chunk lacks the answer, or the question is out of
scope and the system should abstain). The rule studied is "dense and BM25 agree on the
top-1 chunk and its cosine is at least ``tau``"; ``tau`` is chosen on one half of the
questions and scored on the other half (2-fold, repeated over shuffles), so the
reported wrong-stop rate is not fitted on the data it is measured on.

Output must stay outside the repository.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

from bench.pipeline_eval import PRINCIPAL, build_index


@dataclass(frozen=True)
class Features:
    question_id: str
    category: str
    top_cosine: float
    margin: float  # top-1 minus top-2 cosine
    agree: bool  # dense and BM25 agree on the top-1 chunk
    top1_correct: bool  # top-1 chunk holds a gold span (False for out-of-scope)


def choose_tau(rows: Sequence[Features], max_wrong_stop: float) -> float | None:
    """Smallest cosine threshold whose wrong-stop rate (among stops) is at most
    ``max_wrong_stop``; ``None`` when no threshold has any stop under that cap."""
    for tau in sorted({r.top_cosine for r in rows if r.agree}):
        stops = [r for r in rows if r.agree and r.top_cosine >= tau]
        if (
            stops
            and sum(not r.top1_correct for r in stops) / len(stops) <= max_wrong_stop
        ):
            return tau
    return None


def score_rule(rows: Sequence[Features], tau: float | None) -> dict[str, float | int]:
    if tau is None:
        return {"n": len(rows), "stops": 0, "stop_rate": 0.0, "wrong_stops": 0}
    stops = [r for r in rows if r.agree and r.top_cosine >= tau]
    wrong = sum(not r.top1_correct for r in stops)
    return {
        "n": len(rows),
        "stops": len(stops),
        "stop_rate": len(stops) / len(rows) if rows else 0.0,
        "wrong_stops": wrong,
        "wrong_stop_rate": wrong / len(stops) if stops else 0.0,
    }


def cross_validate(
    rows: Sequence[Features], max_wrong_stop: float, repeats: int, seed: int = 0
) -> dict[str, float]:
    rng = random.Random(seed)
    stop_rates: list[float] = []
    wrong_rates: list[float] = []
    total_stops = 0
    total_wrong = 0
    for _ in range(repeats):
        shuffled = list(rows)
        rng.shuffle(shuffled)
        half = len(shuffled) // 2
        for fit, test in (
            (shuffled[:half], shuffled[half:]),
            (shuffled[half:], shuffled[:half]),
        ):
            result = score_rule(test, choose_tau(fit, max_wrong_stop))
            stop_rates.append(float(result["stop_rate"]))
            if result["stops"]:
                wrong_rates.append(float(result["wrong_stop_rate"]))
            total_stops += int(result["stops"])
            total_wrong += int(result["wrong_stops"])
    return {
        "mean_stop_rate": statistics.mean(stop_rates),
        # optimistic: averages only over folds that stopped at least once
        "mean_wrong_stop_rate_when_stopping": statistics.mean(wrong_rates)
        if wrong_rates
        else 0.0,
        # pooled over every fold: total wrong stops / total stops
        "pooled_wrong_stop_rate": total_wrong / total_stops if total_stops else 0.0,
        "total_stops": total_stops,
        "folds": len(stop_rates),
    }


def collect(
    index: Any, embedder: Any, questions: Sequence[Any]
) -> list[Features]:  # pragma: no cover
    shard = index.shard_for(PRINCIPAL)
    allowed = shard.allowed_docs(PRINCIPAL)
    n = len(shard._chunks)
    if n == 0:
        raise ValueError("the index holds no chunks; no document could be read")
    matrix = shard._buffer[:n].astype(np.float32)
    mask = shard._row_mask(allowed)
    if not bool(mask.any()):
        raise ValueError("no readable document for this principal")
    rows: list[Features] = []
    for q in questions:
        vec = np.asarray(embedder.embed_query(q.text), dtype=np.float32)
        vec = vec / max(float(np.linalg.norm(vec)), 1e-12)
        scores = np.where(mask, matrix @ vec, -np.inf)
        order = np.argsort(-scores)[:2]
        if len(order) < 2:  # a single-chunk shard has no runner-up
            order = np.concatenate([order, order])
        bm25 = shard._bm25.search(q.text, 1, mask)
        agree = bool(bm25) and int(bm25[0][0]) == int(order[0])
        keys = [s.casefold() for s in q.gold_spans if s]
        top_text = shard._chunks[int(order[0])].text.casefold()
        correct = bool(keys) and any(k in top_text for k in keys)
        rows.append(
            Features(
                q.id,
                q.category,
                float(scores[order[0]]),
                float(scores[order[0]] - scores[order[1]]) if n > 1 else 0.0,
                agree,
                correct,
            )
        )
    return rows


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - needs models
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--pdf-dir", type=Path, required=True)
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--blocks-cache", type=Path)
    parser.add_argument("--max-wrong-stop", type=float, default=0.05)
    parser.add_argument("--repeats", type=int, default=200)
    args = parser.parse_args(argv)

    import torch

    torch.set_num_threads(4)
    from docu.eval.dataset import load_questions
    from docu.models import SentenceEmbedder

    embedder = SentenceEmbedder()
    index, info = build_index(args.pdf_dir, embedder, args.blocks_cache)
    questions = [q for q in load_questions(args.questions) if q.split == "dev"]
    rows = collect(index, embedder, questions)
    in_scope = [r for r in rows if r.category != "out_of_scope"]
    if not in_scope:
        parser.error("no in-scope dev questions: nothing to study")
    tau = choose_tau(rows, args.max_wrong_stop)
    summary = {
        "index": info,
        "n": len(rows),
        "n_in_scope": len(in_scope),
        "baseline_top1_correct_in_scope": statistics.mean(
            float(r.top1_correct) for r in in_scope
        ),
        "max_wrong_stop": args.max_wrong_stop,
        "tau_fit_on_all": tau,
        "fit_on_all_is_optimistic": score_rule(rows, tau),
        "cross_validated": cross_validate(rows, args.max_wrong_stop, args.repeats),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    (args.out / "features.jsonl").write_text(
        "\n".join(json.dumps(asdict(r)) for r in rows) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
