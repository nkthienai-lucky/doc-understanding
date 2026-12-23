from __future__ import annotations

import math
from types import SimpleNamespace

from bench.stage_latency import measure, summarize_stage


def test_summarize_stage_handles_empty_and_percentiles() -> None:
    assert math.isnan(summarize_stage([])["p50"])
    stats = summarize_stage([10.0, 20.0, 30.0, 40.0])
    assert stats["n"] == 4 and stats["p50"] == 25.0 and stats["p95"] >= 30.0


class FakeRetriever:
    def __init__(self) -> None:
        self.calls = 0

    def retrieve(self, _text: str, _principal: object) -> SimpleNamespace:
        self.calls += 1
        return SimpleNamespace(
            reranked=self.calls % 2 == 0, stage_ms={"embed_query": 5.0, "search": 1.0}
        )


def test_measure_drops_warmup_and_reports_rerank_fraction() -> None:
    retriever = FakeRetriever()
    result = measure(retriever, ["a", "b", "c", "d"], repeats=2)
    assert retriever.calls == 3 + 8  # 3 warm-up calls + 2 passes of 4 questions
    assert result["embed_query"]["n"] == 8 and result["embed_query"]["p50"] == 5.0
    assert result["rerank"]["n"] == 0  # no rerank stage reported
    assert 0.0 <= result["rerank_fraction"]["p50"] <= 1.0
