from __future__ import annotations

import numpy as np
import pytest

from bench.qbank_eval import generate_parallel, rank_by_bank, validate_bank
from docu.chunking import Chunk


def test_rank_by_bank_uses_the_best_question_of_each_chunk() -> None:
    bank = np.array([[1.0, 0.0], [0.0, 1.0], [0.6, 0.8]], dtype=np.float32)
    ids = ["a", "a", "b"]
    query = np.array([0.0, 1.0], dtype=np.float32)
    assert rank_by_bank(query, bank, ids, 5) == ["a", "b"]  # a's 2nd question wins
    assert rank_by_bank(query, bank, ids, 1) == ["a"]
    assert rank_by_bank(query, np.zeros((0, 2), dtype=np.float32), [], 3) == []


class Gen:
    def generate(self, messages: list[dict[str, str]]) -> str:
        text = messages[-1]["content"]
        return (
            '[{"question": "Thời gian thử việc tối đa là bao lâu?", '
            '"answer": "60 ngày", "evidence": "thời gian thử việc tối đa 60 ngày"}]'
            if "thử việc" in text
            else "không phải JSON"
        )


def test_generate_parallel_merges_stats_and_keeps_only_grounded_questions() -> None:
    chunks = [
        Chunk(
            f"c{i}",
            "d",
            "Quy định thời gian thử việc tối đa 60 ngày."
            if i % 2 == 0
            else "Nội dung khác.",
            1,
            1,
            None,
            i,
        )
        for i in range(6)
    ]
    questions, stats = generate_parallel(Gen(), chunks, 1, "fake", workers=3)
    assert {q.chunk_id for q in questions} == {"c0", "c2", "c4"}
    assert stats.chunks == 6 and stats.kept == 3 and stats.unparsable == 3


def test_validate_bank_rejects_empty_and_mismatched_banks() -> None:
    validate_bank([{"chunk_id": "a"}], ["a", "b"])
    with pytest.raises(ValueError, match="empty"):
        validate_bank([], ["a"])
    with pytest.raises(ValueError, match="does not match"):
        validate_bank([{"chunk_id": "zzz"}], ["a"])
