import math

import pytest

from bench.answer_load import (
    SYNTH_KEY,
    SYNTH_METRICS_TOKEN,
    SyntheticServer,
    build_queries,
    measure,
    parse_cache_counters,
    report,
)
from bench.service_load import Stats


@pytest.mark.parametrize("ratio", [0.0, 0.5, 0.9, 1.0])
def test_build_queries_repeat_ratio_is_exact_and_repeats_follow_first_use(ratio):
    queries = build_queries(100, ratio, seed=3)
    assert len(queries) == 100
    assert len(set(queries)) == max(1, 100 - round(100 * ratio))
    seen = set()
    for q in queries:  # unique questions are introduced in numeric order
        if q not in seen:
            assert q.endswith(f"so {len(seen)}")
            seen.add(q)


def test_build_queries_is_deterministic_and_validates():
    assert build_queries(30, 0.5, seed=1) == build_queries(30, 0.5, seed=1)
    assert build_queries(30, 0.5, seed=1) != build_queries(30, 0.5, seed=2)
    assert build_queries(1, 0.9) == ["thu viec nghi phep cau hoi so 0"]
    with pytest.raises(ValueError):
        build_queries(0, 0.5)
    with pytest.raises(ValueError):
        build_queries(10, 1.5)


def test_parse_cache_counters():
    text = (
        "# TYPE docu_answer_cache_total counter\n"
        'docu_answer_cache_total{result="hit"} 7\n'
        'docu_answer_cache_total{result="miss"} 3\n'
    )
    assert parse_cache_counters(text) == (7, 3)
    assert parse_cache_counters("nothing\n") == (0, 0)


def test_report_statistics():
    stats = Stats(latencies_ms=[10.0, 20.0, 30.0, 40.0], errors=1)
    row = report(stats, wall_s=2.0, concurrency=4, repeat_ratio=0.5, hits=3, misses=1)
    assert row["qps"] == 2.0 and row["requests"] == 5.0 and row["errors"] == 1.0
    assert row["p50_ms"] == 20.0 and row["p95_ms"] == 40.0
    assert row["cache_hit_rate"] == 0.75
    empty = report(Stats(), 1.0, 1, 0.0, 0, 0)
    assert math.isnan(empty["cache_hit_rate"]) and math.isnan(empty["p50_ms"])


def test_synthetic_service_end_to_end_cache_effect():
    delay_ms = 100.0
    rows = {}
    for ratio in (0.0, 0.9):
        queries = build_queries(20, ratio, seed=0)
        with SyntheticServer(delay_ms, cache_size=64) as server:
            rows[ratio] = measure(
                server.url, SYNTH_KEY, SYNTH_METRICS_TOKEN, queries, 1, ratio
            )
    assert rows[0.0]["errors"] == rows[0.9]["errors"] == 0
    assert rows[0.0]["cache_hit_rate"] == 0.0
    assert rows[0.9]["cache_hit_rate"] == pytest.approx(0.9)  # concurrency 1: no races
    assert rows[0.0]["p50_ms"] >= delay_ms
    assert rows[0.9]["p50_ms"] < delay_ms  # most requests never reach the generator
    assert rows[0.9]["qps"] > rows[0.0]["qps"]
