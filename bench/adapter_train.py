"""Train the query adapter (``docu.adapter``) on synthetic question -> passage pairs.

Inputs: ``bank.jsonl`` from ``qbank_eval generate`` (``question``, ``chunk_id``). Passage
vectors are frozen. Hyper-parameters (``lam`` pull toward identity, number of steps) are
chosen on a validation split **by passage** (questions of 20% of the passages are never
trained on) using the synthetic data only: the ``dev`` questions are not read here. The
final matrix is trained on all pairs with the chosen setting.
Output must stay outside the repository.
"""

from __future__ import annotations

import argparse
import json
import random
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from bench.pipeline_eval import build_index
from docu.adapter import QueryAdapter

TAU = 0.05


def _unit(x: npt.NDArray[np.float32]) -> npt.NDArray[np.float32]:
    return np.asarray(
        x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-12),
        dtype=np.float32,
    )


def mrr(
    queries: npt.NDArray[np.float32],
    passages: npt.NDArray[np.float32],
    gold: Sequence[int],
) -> float:
    """Mean reciprocal rank of the gold passage under cosine similarity."""
    scores = _unit(queries) @ _unit(passages).T
    total = 0.0
    for row, g in zip(scores, gold, strict=True):
        total += 1.0 / (1 + int((row > row[g]).sum()))
    return total / max(len(gold), 1)


def train_matrix(
    queries: npt.NDArray[np.float32],
    passages: npt.NDArray[np.float32],
    gold: Sequence[int],
    lam: float,
    steps: int,
    lr: float = 1e-3,
    val: tuple[npt.NDArray[np.float32], Sequence[int]] | None = None,
) -> tuple[npt.NDArray[np.float32], list[float]]:
    """Adam on InfoNCE with a pull toward identity; returns W and the validation MRR
    after every 10 steps (empty without ``val``)."""
    import torch

    d = queries.shape[1]
    q = torch.from_numpy(_unit(queries))
    c = torch.from_numpy(_unit(passages))
    y = torch.tensor(list(gold))
    eye = torch.eye(d)
    w = torch.nn.Parameter(eye.clone())
    opt = torch.optim.Adam([w], lr=lr)
    history: list[float] = []
    for step in range(1, steps + 1):
        opt.zero_grad()
        logits = torch.nn.functional.normalize(q @ w.T, dim=-1) @ c.T / TAU
        loss = (
            torch.nn.functional.cross_entropy(logits, y)
            + lam * ((w - eye) ** 2).mean() * d
        )
        loss.backward()
        opt.step()
        if val is not None and step % 10 == 0:
            vq, vg = val
            history.append(mrr(vq @ w.detach().numpy().T, passages, vg))
    return w.detach().numpy().astype(np.float32), history


def split_by_chunk(chunk_ids: Sequence[str], fraction: float, seed: int) -> set[str]:
    unique = sorted(set(chunk_ids))
    rng = random.Random(seed)
    rng.shuffle(unique)
    return set(unique[: max(1, int(len(unique) * fraction))])


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - needs models
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--pdf-dir", type=Path, required=True)
    parser.add_argument("--bank", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--blocks-cache", type=Path)
    parser.add_argument("--lams", type=float, nargs="+", default=[0.3, 3.0, 30.0])
    parser.add_argument("--max-steps", type=int, default=300)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--split",
        choices=["chunk", "question"],
        default="chunk",
        help="validation split: whole passages (generalise to unseen passages) or "
        "questions (generalise to new questions about the corpus the model adapts to)",
    )
    args = parser.parse_args(argv)

    import torch

    torch.set_num_threads(4)
    from docu.models import SentenceEmbedder

    embedder = SentenceEmbedder()
    index, info = build_index(args.pdf_dir, embedder, args.blocks_cache)
    chunks = index.all_chunks()
    ids = [c.chunk_id for c in chunks]
    pos_of = {cid: i for i, cid in enumerate(ids)}
    passages = np.asarray(
        embedder.embed_documents([c.text for c in chunks]), dtype=np.float32
    )
    bank = [
        json.loads(line) for line in args.bank.read_text("utf-8").splitlines() if line
    ]
    bank = [b for b in bank if b["chunk_id"] in pos_of]
    queries = np.asarray(
        [embedder.embed_query(b["question"]) for b in bank], dtype=np.float32
    )
    gold = [pos_of[b["chunk_id"]] for b in bank]
    if args.split == "chunk":
        held = split_by_chunk([b["chunk_id"] for b in bank], 0.2, args.seed)
        is_val = np.array([b["chunk_id"] in held for b in bank])
    else:
        rng = random.Random(args.seed)
        is_val = np.array([rng.random() < 0.2 for _ in bank])
    tr_q, tr_g = (
        queries[~is_val],
        [g for g, v in zip(gold, is_val, strict=True) if not v],
    )
    va_q, va_g = queries[is_val], [g for g, v in zip(gold, is_val, strict=True) if v]
    base_val = mrr(va_q, passages, va_g)
    print(
        f"pairs={len(bank)} train={len(tr_g)} val={len(va_g)} val MRR identity={base_val:.3f}",
        flush=True,
    )

    best: dict[str, Any] = {"lam": None, "steps": 0, "mrr": base_val}
    for lam in args.lams:
        _, hist = train_matrix(
            tr_q, passages, tr_g, lam, args.max_steps, val=(va_q, va_g)
        )
        top = max(range(len(hist)), key=lambda i: hist[i]) if hist else 0
        print(
            f"lam={lam}: best val MRR {hist[top]:.3f} at step {(top + 1) * 10}",
            flush=True,
        )
        if hist and hist[top] > best["mrr"]:
            best = {"lam": lam, "steps": (top + 1) * 10, "mrr": hist[top]}
    summary = {
        "index": info,
        "pairs": len(bank),
        "val_mrr_identity": base_val,
        "chosen": best,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    if best["lam"] is None:
        print("no setting beats identity on validation: no adapter written")
    else:
        w, _ = train_matrix(queries, passages, gold, best["lam"], best["steps"])
        QueryAdapter(w).save(args.out / "adapter.npy")
    (args.out / "summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
