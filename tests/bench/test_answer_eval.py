from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from bench.answer_eval import answer_questions, summarize_answers, write_rows
from docu.chunking import Chunk
from docu.generation import ABSTAIN
from docu.types import Hit


def q(qid: str, category: str):
    return SimpleNamespace(
        id=qid, category=category, text=f"câu {qid}", ground_truth=f"đáp án {qid}"
    )


def hits(n: int = 3) -> list[Hit]:
    return [
        Hit(Chunk(f"c{i}", "d", f"đoạn {i}", 1, 1, None, i), 1.0 / (i + 1))
        for i in range(n)
    ]


def fake_generate(messages: list[dict[str, str]]) -> str:
    question = messages[-1]["content"]
    if "oos" in question:
        return ABSTAIN
    if "bad" in question:
        return "Trả lời thiếu trích dẫn hợp lệ [9]."
    if "silent" in question:
        return ABSTAIN  # false abstention on an in-scope question
    return "Câu trả lời [1] và [2]."


def test_answers_are_recorded_and_summarised_by_category() -> None:
    questions = [
        q("a1", "fact"),
        q("bad1", "fact"),
        q("silent1", "reasoning"),
        q("oos1", "out_of_scope"),
        q("oos2", "out_of_scope"),
    ]
    ticks = iter(range(100))
    rows = answer_questions(
        questions,
        lambda _t: hits(),
        fake_generate,
        n_contexts=2,
        clock=lambda: next(ticks),
    )
    assert [r.abstained for r in rows] == [False, False, True, True, True]
    assert rows[0].cited == 2 and rows[1].invalid_cited == 1 and rows[1].cited == 0
    assert rows[0].answer == "Câu trả lời và."  # markers stripped for judging
    assert all(r.seconds == 1 for r in rows)

    summary = summarize_answers(rows)
    assert summary["n"] == 5
    assert summary["false_abstain_rate"] == 1 / 3  # silent1 only
    assert summary["correct_abstain_rate"] == 1.0
    assert summary["answers_with_citation"] == 0.5  # a1 yes, bad1 (only invalid) no
    assert summary["answers_with_invalid_citation"] == 1
    assert summary["categories"]["out_of_scope"]["abstain_rate"] == 1.0


def test_summary_handles_missing_groups_and_rows_are_written_as_jsonl(
    tmp_path: Path,
) -> None:
    rows = answer_questions([q("a1", "fact")], lambda _t: hits(), fake_generate)
    summary = summarize_answers(rows)
    assert summary["correct_abstain_rate"] is None  # no out-of-scope question
    assert summarize_answers([])["false_abstain_rate"] is None

    path = tmp_path / "out" / "answers.jsonl"
    write_rows(rows, path)
    record = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert record["question_id"] == "a1" and record["reference"] == "đáp án a1"
    assert record["contexts"] == [
        "đoạn 0",
        "đoạn 1",
        "đoạn 2",
    ]  # kept for faithfulness judging


def test_on_row_receives_each_row_as_soon_as_it_exists() -> None:
    seen: list[str] = []
    calls: list[str] = []

    def generate(messages: list[dict[str, str]]) -> str:
        calls.append(messages[-1]["content"])
        assert len(seen) == len(calls) - 1  # the previous row was already handed over
        return "Câu trả lời [1]."

    rows = answer_questions(
        [q("a", "fact"), q("b", "fact")],
        lambda _t: hits(),
        generate,
        on_row=lambda row: seen.append(row.question_id),
    )
    assert seen == ["a", "b"] and [r.question_id for r in rows] == seen


def test_transient_provider_failures_are_retried_then_propagate() -> None:
    from docu.generation import GeneratorError

    calls = {"n": 0}
    pauses: list[float] = []

    def flaky(_messages: list[dict[str, str]]) -> str:
        calls["n"] += 1
        if calls["n"] < 3:
            raise GeneratorError("generation provider request failed")
        return "Đáp án [1]"

    rows = answer_questions(
        [q("a1", "fact")], lambda _t: hits(), flaky, sleep=pauses.append
    )
    assert len(rows) == 1 and calls["n"] == 3 and pauses == [5.0, 10.0]

    def always_down(_messages: list[dict[str, str]]) -> str:
        raise GeneratorError("down")

    with pytest.raises(GeneratorError):
        answer_questions(
            [q("a1", "fact")],
            lambda _t: hits(),
            always_down,
            retries=1,
            sleep=lambda _s: None,
        )


def test_elapsed_excludes_retry_pauses() -> None:
    from docu.generation import GeneratorError

    now = {"t": 0.0}
    calls = {"n": 0}

    def clock() -> float:
        return now["t"]

    def sleep(seconds: float) -> None:
        now["t"] += seconds

    def flaky(_messages: list[dict[str, str]]) -> str:
        calls["n"] += 1
        now["t"] += 2.0
        if calls["n"] == 1:
            raise GeneratorError("transient")
        return "Đáp án [1]"

    rows = answer_questions(
        [q("a1", "fact")], lambda _t: hits(), flaky, clock=clock, sleep=sleep
    )
    assert rows[0].seconds == 2.0  # not 2 + 5 (pause) + 2


def test_load_rows_roundtrips_written_rows(tmp_path: Path) -> None:
    from bench.answer_eval import load_rows

    rows = answer_questions([q("a1", "fact")], lambda _t: hits(), fake_generate)
    write_rows(rows, tmp_path / "answers.jsonl")
    assert load_rows(tmp_path / "answers.jsonl") == rows
    assert load_rows(tmp_path / "missing.jsonl") == []
