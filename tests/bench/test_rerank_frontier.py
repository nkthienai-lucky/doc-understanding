from __future__ import annotations

import pytest

from bench.rerank_frontier import parse_config, pick_best


def test_parse_config_and_rejections() -> None:
    assert parse_config("bge:96:4") == ("bge", 96, 4)
    assert parse_config("mini:0:6") == ("mini", 0, 6)
    for bad in ("bge:96", "xyz:1:1", "bge:-1:4", "bge:96:0"):
        with pytest.raises(ValueError):
            parse_config(bad)


def test_pick_best_respects_budget_and_ignores_nan() -> None:
    nan = float("nan")
    results = {
        "a": {"mrr_at_5": 0.90, "rerank_p95_ms": 400.0},
        "b": {"mrr_at_5": 0.88, "rerank_p95_ms": 240.0},
        "c": {"mrr_at_5": 0.89, "rerank_p95_ms": nan},
        "d": {"mrr_at_5": 0.86, "rerank_p95_ms": 100.0},
    }
    assert pick_best(results, 250.0) == "b"
    assert pick_best(results, 50.0) is None
