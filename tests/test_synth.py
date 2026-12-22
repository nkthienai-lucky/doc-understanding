import json
from dataclasses import dataclass

import pytest

from docu.generation import GeneratorError
from docu.synth import (
    SyntheticQuestion,
    build_messages,
    filter_lowest,
    filter_per_chunk,
    generate_for_chunks,
    parse_response,
    validate_item,
)

CHUNK = (
    "Điều 25. Thời gian thử việc. Thời gian thử việc do hai bên thỏa thuận "
    "nhưng chỉ được thử việc một lần đối với một công việc."
)


@dataclass
class C:
    chunk_id: str
    doc_id: str
    text: str


def item(q="Thử việc được mấy lần cho một công việc vậy?", ev=None):
    return {
        "question": q,
        "answer": "Một lần",
        "evidence": ev or "chỉ được thử việc một lần đối với một công việc",
    }


class Fake:
    def __init__(self, replies):
        self.replies = list(replies)

    def generate(self, messages):
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def test_build_messages_requires_positive_n():
    assert build_messages(CHUNK, 2)[1]["content"].count(CHUNK) == 1
    with pytest.raises(ValueError):
        build_messages(CHUNK, 0)


def test_parse_response_tolerates_think_and_fences():
    raw = "<think>x [1]</think>```json\n" + json.dumps([item()]) + "\n```"
    assert parse_response(raw) == [item()]
    assert parse_response("không có json") == []
    assert parse_response("[1, 2]") == []
    assert parse_response("[{bad") == []


def test_parse_response_accepts_one_object_per_line_and_skips_garbage():
    a, b = item(), item("Thử việc có được làm lại không nhỉ?")
    raw = json.dumps(a) + "\n\n" + json.dumps(b) + "\nghi chú thừa {hỏng"
    assert parse_response(raw) == [a, b]


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({}, "ok"),
        ({"question": "ngắn"}, "question_length"),
        ({"answer": " "}, "empty_answer"),
        (
            {"evidence": "đoạn này không có trong văn bản gốc nhé"},
            "evidence_not_verbatim",
        ),
        ({"evidence": "ngắn"}, "evidence_not_verbatim"),
        (
            {"question": "Thời gian thử việc do hai bên thỏa thuận"},
            "question_copied_from_chunk",
        ),
        ({"question": None}, "missing_field"),
    ],
)
def test_validate_item(changes, reason):
    ok, why = validate_item({**item(), **changes}, CHUNK)
    assert why == reason
    assert ok == (reason == "ok")


def test_validate_ignores_case_and_whitespace_in_evidence():
    ev = "CHỈ ĐƯỢC  thử việc một lần\nđối với một công việc"
    assert validate_item(item(ev=ev), CHUNK)[0]


def test_generate_counts_failures_rejections_and_duplicates():
    good = json.dumps([item(), item(), item("Thử việc có được làm lại không nhỉ?")])
    bad = json.dumps([item(ev="bằng chứng bịa ra không có trong đoạn")])
    gen = Fake([good, bad, GeneratorError("x"), "rác"])
    chunks = [C(f"c{i}", "d", CHUNK) for i in range(4)]
    out, stats = generate_for_chunks(gen, chunks, 3, "test-model")
    assert [q.chunk_id for q in out] == ["c0", "c0"]
    assert all(q.synthetic and q.generator == "test-model" for q in out)
    assert stats.chunks == 4
    assert stats.generation_failures == 1
    assert stats.unparsable == 1
    assert stats.kept == 2
    assert stats.rejected["duplicate"] == 1
    assert stats.rejected["evidence_not_verbatim"] == 1


def test_filter_lowest_drops_fraction_and_keeps_order():
    replies = [
        json.dumps([item(f"Câu hỏi số {i} về thử việc là gì?") for i in range(5)])
    ]
    qs, _ = generate_for_chunks(Fake(replies), [C("c", "d", CHUNK)], 5, "m")
    score = {q.question: float(i) for i, q in enumerate(qs)}
    kept = filter_lowest(qs, lambda q: score[q.question], 0.4)
    assert kept == qs[2:]
    assert filter_lowest([], lambda q: 0.0) == []
    assert filter_lowest(qs, lambda q: 0.0, 0.0) == qs
    with pytest.raises(ValueError):
        filter_lowest(qs, lambda q: 0.0, 1.0)


def test_filter_per_chunk_keeps_best_and_never_empties_a_chunk():
    def q(chunk, text):
        return SyntheticQuestion(chunk, "d", text, "a", "e" * 25, "m")

    qs = [q("a", "a1"), q("a", "a2"), q("a", "a3"), q("b", "b1")]
    rank = {"a1": 5.0, "a2": 1.0, "a3": 2.0, "b1": 99.0}
    kept = filter_per_chunk(qs, lambda x: rank[x.question], 2)
    assert [x.question for x in kept] == ["a2", "a3", "b1"]
    assert [x.question for x in filter_per_chunk(qs, lambda x: 0.0, 9)] == [
        "a1",
        "a2",
        "a3",
        "b1",
    ]
    assert filter_per_chunk([], lambda x: 0.0, 1) == []
    with pytest.raises(ValueError):
        filter_per_chunk(qs, lambda x: 0.0, 0)
