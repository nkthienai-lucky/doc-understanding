from __future__ import annotations

import math

import pytest

from bench.depth_eval import _relevance, ndcg_at_k
from docu.chunking import Chunk


def test_ndcg_is_one_for_ideal_order_and_lower_when_hit_is_late() -> None:
    assert ndcg_at_k([True, False, False], 3, 1) == pytest.approx(1.0)
    late = ndcg_at_k([False, False, True], 3, 1)
    assert late == pytest.approx(1 / math.log2(4))
    assert ndcg_at_k([False] * 3, 3, 1) == 0.0
    # two gold spans: finding one of two at rank 1 is less than ideal
    assert ndcg_at_k([True, False], 2, 2) < 1.0
    with pytest.raises(ValueError):
        ndcg_at_k([True], 0, 1)


def _chunk(text: str) -> Chunk:
    return Chunk("c", "d", text, 1, 1, None, 0)


def test_overlapping_chunks_with_same_span_give_gain_once_and_ndcg_le_one() -> None:
    rel = _relevance([_chunk("alpha beta"), _chunk("alpha beta gamma")], ["alpha"])
    assert rel == [True, False]
    assert ndcg_at_k(rel, 10, 1) == pytest.approx(1.0)
    two = _relevance([_chunk("a b"), _chunk("b c")], ["a", "c"])
    assert two == [True, True]
    assert ndcg_at_k(two, 10, 2) <= 1.0 + 1e-12
