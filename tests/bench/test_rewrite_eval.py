from __future__ import annotations

from bench.rewrite_eval import parse_queries, rewrite_one
from docu.generation import GeneratorError
from docu.pipeline import MAX_EXTRA_QUERIES


def test_parse_queries_tolerates_fences_and_rejects_garbage() -> None:
    raw = '```json\n{"queries": ["thai sản của lao động nam", " ", 7, "trợ cấp thai sản"]}\n```'
    assert parse_queries(raw) == ["thai sản của lao động nam", "trợ cấp thai sản"]
    assert parse_queries("không có json") == []
    assert parse_queries('{"queries": "x"}') == []
    many = '{"queries": [' + ",".join(f'"q{i}"' for i in range(9)) + "]}"
    assert len(parse_queries(many)) == MAX_EXTRA_QUERIES


class Flaky:
    def __init__(self, fail: int) -> None:
        self.calls = 0
        self.fail = fail

    def generate(self, _messages: list[dict[str, str]]) -> str:
        self.calls += 1
        if self.calls <= self.fail:
            raise GeneratorError("x")
        return '{"queries": ["a b c d"]}'


def test_rewrite_one_retries_then_gives_up(monkeypatch) -> None:
    monkeypatch.setattr("bench.rewrite_eval.time.sleep", lambda _s: None)
    assert rewrite_one(Flaky(2), "câu hỏi") == ["a b c d"]
    assert rewrite_one(Flaky(10), "câu hỏi", retries=1) == []
