import pytest

from docu.querysplit import MAX_PARTS, split_query

Q = "Hồ sơ có phải nộp bản chính không, hay nộp bản sao được? Bản sao như thế nào thì hợp lệ?"


def test_off_and_single_part_questions_are_not_split():
    assert split_query(Q, "off") == []
    assert split_query("Thời gian thử việc tối đa là bao lâu?", "sentence") == []
    assert split_query("Thời gian thử việc tối đa là bao lâu?", "clause") == []


def test_sentence_mode_splits_on_sentence_marks_only():
    assert split_query(Q, "sentence") == [
        "Hồ sơ có phải nộp bản chính không, hay nộp bản sao được",
        "Bản sao như thế nào thì hợp lệ",
    ]


def test_clause_mode_also_splits_on_commas_and_conjunctions_and_merges_short_parts():
    parts = split_query(Q, "clause")
    assert 2 <= len(parts) <= MAX_PARTS
    assert all(len(p.split()) >= 4 for p in parts)
    assert any("Bản sao như thế nào" in p for p in parts)


def test_at_most_max_parts_and_bad_mode_rejected():
    many = " ".join(f"Câu hỏi số {i} về điều khoản này là gì?" for i in range(8))
    assert len(split_query(many, "sentence")) == MAX_PARTS
    with pytest.raises(ValueError):
        split_query(Q, "bogus")
