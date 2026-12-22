from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from docu.eval.dataset import (
    DatasetError,
    Question,
    freeze_split,
    load_questions,
    validate_dataset,
    verify_split,
)

CATEGORIES = ("fact", "reasoning", "multi_chunk", "rare_keyword", "out_of_scope")


def make_dataset() -> list[Question]:
    questions = []
    for index in range(40):
        category = CATEGORIES[index % len(CATEGORIES)]
        held_out = index < 15
        questions.append(
            Question(
                id=f"q{index:02}",
                text=f"Question {index}",
                ground_truth=f"Ground truth {index}",
                category=category,
                gold_pages=[] if category == "out_of_scope" else [index + 1],
                gold_spans=[] if category == "out_of_scope" else [f"Evidence {index}"],
                author_date="2026-11-17",
                split="held_out" if held_out else "dev",
            )
        )
    return questions


def test_validate_requires_40_to_60_questions_and_15_to_20_held_out() -> None:
    questions = make_dataset()

    validate_dataset(questions)

    with pytest.raises(DatasetError, match="40 to 60"):
        validate_dataset(questions[:-1])
    with pytest.raises(DatasetError, match="15 to 20"):
        validate_dataset([replace(q, split="dev") for q in questions])


def test_validate_requires_at_least_6_out_of_scope_and_all_categories() -> None:
    questions = make_dataset()
    assert sum(q.category == "out_of_scope" for q in questions) >= 6

    too_few_oos = [
        replace(q, category="fact", gold_pages=[1], gold_spans=["Evidence"])
        if q.category == "out_of_scope"
        and q.id not in {"q04", "q09", "q14", "q19", "q24"}
        else q
        for q in questions
    ]
    with pytest.raises(DatasetError, match="6 out-of-scope"):
        validate_dataset(too_few_oos)

    missing_category = [
        replace(q, category="fact") if q.category == "reasoning" else q
        for q in questions
    ]
    with pytest.raises(DatasetError, match="categories"):
        validate_dataset(missing_category)


def test_in_scope_requires_gold_evidence_out_of_scope_does_not() -> None:
    questions = make_dataset()
    empty_evidence = [
        replace(q, gold_pages=[], gold_spans=[]) if q.category == "fact" else q
        for q in questions
    ]
    with pytest.raises(DatasetError, match="gold evidence"):
        validate_dataset(empty_evidence)

    validate_dataset(make_dataset())


def test_ground_truth_not_verbatim_copy_of_gold_span() -> None:
    questions = make_dataset()
    questions[0] = replace(questions[0], ground_truth=questions[0].gold_spans[0])

    with pytest.raises(DatasetError, match="verbatim"):
        validate_dataset(questions)


def test_verify_split_fails_if_question_moves_between_splits(tmp_path: Path) -> None:
    questions = make_dataset()
    split_path = tmp_path / "split.json"
    freeze_split(questions, split_path)
    questions[0] = replace(questions[0], split="dev")

    with pytest.raises(DatasetError, match="split"):
        verify_split(questions, split_path)


def test_split_is_stratified_by_category(tmp_path: Path) -> None:
    questions = make_dataset()
    split_path = tmp_path / "split.json"

    fingerprint = freeze_split(questions, split_path)
    data = json.loads(split_path.read_text(encoding="utf-8"))

    assert data["sha256"] == fingerprint
    assert set(data["splits"]) == {"dev", "held_out"}
    for category in CATEGORIES:
        ids = {q.id for q in questions if q.category == category}
        assert ids & set(data["splits"]["dev"])
        assert ids & set(data["splits"]["held_out"])
    assert load_questions
    verify_split(questions, split_path)


def make_docs03_dataset(dev: int = 120, held_out: int = 25) -> list[Question]:
    """A dataset that satisfies docs/03: 100-200 dev, >=15 per category, >=15% OOS."""
    questions = []
    for index in range(dev + held_out):
        category = CATEGORIES[index % len(CATEGORIES)]
        questions.append(
            Question(
                id=f"d{index:03}",
                text=f"Câu {index}",
                ground_truth=f"Đáp án {index}",
                category=category,
                gold_pages=[] if category == "out_of_scope" else [index % 90 + 1],
                gold_spans=[]
                if category == "out_of_scope"
                else [f"Bằng chứng {index}"],
                author_date="2026-12-22",
                split="held_out" if index % (dev + held_out) >= dev else "dev",
            )
        )
    # keep every category in held_out (stratification): the tail already cycles them
    return questions


def test_docs03_policy_accepts_a_conforming_dataset(tmp_path: Path) -> None:
    from docu.eval.dataset import DOCS_POLICY

    questions = make_docs03_dataset()
    validate_dataset(questions, DOCS_POLICY)
    freeze_split(questions, tmp_path / "split.json", DOCS_POLICY)


def test_docs03_policy_rejects_wrong_sizes_and_balance() -> None:
    from docu.eval.dataset import DOCS_POLICY

    with pytest.raises(DatasetError, match="100 to 200 dev"):
        validate_dataset(make_docs03_dataset(dev=60), DOCS_POLICY)
    with pytest.raises(DatasetError, match="100 to 200 dev"):
        validate_dataset(make_docs03_dataset(dev=210), DOCS_POLICY)

    few_oos = [
        replace(q, category="fact", gold_pages=[1], gold_spans=["Bằng chứng"])
        if q.category == "out_of_scope" and index % 3
        else q
        for index, q in enumerate(make_docs03_dataset())
    ]
    with pytest.raises(DatasetError, match="out-of-scope|at least"):
        validate_dataset(few_oos, DOCS_POLICY)

    thin = [
        q
        for q in make_docs03_dataset()
        if not (
            q.category == "rare_keyword" and q.split == "dev" and int(q.id[1:]) > 20
        )
    ]
    with pytest.raises(DatasetError, match="needs at least 15|100 to 200"):
        validate_dataset(thin, DOCS_POLICY)


def test_pilot_policy_is_still_the_default() -> None:
    from docu.eval.dataset import PILOT_POLICY

    validate_dataset(make_dataset())
    validate_dataset(make_dataset(), PILOT_POLICY)
    with pytest.raises(DatasetError, match="40 to 60"):
        validate_dataset(
            make_docs03_dataset()
        )  # a docs/03-sized set is not a pilot set


def _write_jsonl(path: Path, questions: list[Question]) -> None:
    path.write_text(
        "\n".join(json.dumps(q.to_dict(), ensure_ascii=False) for q in questions)
        + "\n",
        encoding="utf-8",
    )


def test_cli_validates_and_freezes_a_conforming_dataset(tmp_path: Path, capsys) -> None:
    from docu.eval.dataset import main

    path = tmp_path / "dev.jsonl"
    _write_jsonl(path, make_docs03_dataset())
    split = tmp_path / "split.json"
    assert main([str(path), "--freeze", str(split)]) == 0
    out = capsys.readouterr().out
    assert "145 questions" in out and "OK (docs policy)" in out and split.exists()


def test_cli_reports_an_invalid_dataset_without_freezing(
    tmp_path: Path, capsys
) -> None:
    from docu.eval.dataset import main

    path = tmp_path / "dev.jsonl"
    _write_jsonl(path, make_dataset())  # pilot-sized: fine for pilot, not for docs/03
    split = tmp_path / "split.json"
    assert main([str(path), "--freeze", str(split)]) == 1
    assert "INVALID" in capsys.readouterr().out and not split.exists()
    assert main([str(path), "--policy", "pilot"]) == 0
    assert main([str(tmp_path / "missing.jsonl")]) == 1
