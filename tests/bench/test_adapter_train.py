from __future__ import annotations

import numpy as np
import pytest

from bench.adapter_train import mrr, split_by_chunk, train_matrix
from docu.adapter import QueryAdapter


def test_mrr_and_split_are_deterministic_and_correct() -> None:
    passages = np.eye(3, dtype=np.float32)
    assert mrr(passages.copy(), passages, [0, 1, 2]) == pytest.approx(1.0)
    shifted = np.roll(passages, 1, axis=0)  # every query points at the wrong passage
    assert mrr(shifted, passages, [0, 1, 2]) < 1.0
    ids = [f"c{i}" for i in range(10)] * 3
    assert split_by_chunk(ids, 0.2, 1) == split_by_chunk(ids, 0.2, 1)
    assert len(split_by_chunk(ids, 0.2, 1)) == 2


def test_training_recovers_a_rotated_query_space_and_stays_near_identity_with_large_lam() -> (
    None
):
    pytest.importorskip("torch")
    rng = np.random.default_rng(0)
    d, n = 16, 40
    passages = rng.normal(size=(n, d)).astype(np.float32)
    rotation, _ = np.linalg.qr(rng.normal(size=(d, d)))
    queries = (passages @ rotation.T + 0.05 * rng.normal(size=(n, d))).astype(
        np.float32
    )
    gold = list(range(n))
    before = mrr(queries, passages, gold)
    w, _ = train_matrix(queries, passages, gold, lam=0.0, steps=200, lr=5e-2)
    after = mrr(queries @ w.T, passages, gold)
    assert after > before and after > 0.9
    tight, _ = train_matrix(queries, passages, gold, lam=1e4, steps=50, lr=5e-2)
    assert np.abs(tight - np.eye(d)).max() < 0.05


def test_adapter_normalises_output_and_validates_shape(tmp_path) -> None:
    adapter = QueryAdapter(2 * np.eye(3, dtype=np.float32))
    out = adapter([3.0, 0.0, 4.0])
    assert pytest.approx(sum(x * x for x in out)) == 1.0 and out[0] == pytest.approx(
        0.6
    )
    with pytest.raises(ValueError):
        adapter([1.0, 2.0])
    with pytest.raises(ValueError):
        QueryAdapter(np.zeros((2, 3), dtype=np.float32))
    adapter.save(tmp_path / "a.npy")
    assert QueryAdapter.load(tmp_path / "a.npy").dim == 3
