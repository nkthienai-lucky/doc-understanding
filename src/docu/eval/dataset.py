from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

Category = Literal["fact", "reasoning", "multi_chunk", "rare_keyword", "out_of_scope"]
Split = Literal["dev", "held_out"]
CATEGORIES: tuple[Category, ...] = (
    "fact",
    "reasoning",
    "multi_chunk",
    "rare_keyword",
    "out_of_scope",
)


class DatasetError(ValueError):
    """Raised when the evaluation dataset violates its schema or protocol."""


@dataclass(frozen=True)
class DatasetPolicy:
    """Size and balance rules a dataset must satisfy before its split is frozen."""

    min_total: int = 0
    max_total: int | None = None
    min_dev: int = 0
    max_dev: int | None = None
    min_held_out: int = 0
    max_held_out: int | None = None
    min_out_of_scope: int = 0
    min_out_of_scope_ratio: float = 0.0
    min_per_category: int = 0


# The pilot protocol the code started with: a small set, tuned and frozen once.
PILOT_POLICY = DatasetPolicy(
    min_total=40,
    max_total=60,
    min_held_out=15,
    max_held_out=20,
    min_out_of_scope=6,
)
# docs/03 section 2-3: 100-200 real ``dev`` questions, at least 15 per category and 15%
# without an answer in the corpus. The held-out size is not fixed there (owner decision),
# so only the stratification rule (each category in both splits) bounds it from below.
DOCS_POLICY = DatasetPolicy(
    min_dev=100,
    max_dev=200,
    min_held_out=len(CATEGORIES),
    min_out_of_scope_ratio=0.15,
    min_per_category=15,
)


@dataclass(frozen=True)
class Question:
    id: str
    text: str
    ground_truth: str
    category: Category
    gold_pages: list[int]
    gold_spans: list[str]
    author_date: str
    split: Split

    def __post_init__(self) -> None:
        if self.category not in CATEGORIES:
            raise DatasetError(f"unknown category: {self.category}")
        if self.split not in ("dev", "held_out"):
            raise DatasetError(f"unknown split: {self.split}")

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> Question:
        try:
            return cls(
                id=str(data["id"]),
                text=str(data["text"]),
                ground_truth=str(data["ground_truth"]),
                category=data["category"],  # type: ignore[arg-type]
                gold_pages=list(data.get("gold_pages", [])),  # type: ignore[call-overload]
                gold_spans=list(data.get("gold_spans", [])),  # type: ignore[call-overload]
                author_date=str(data["author_date"]),
                split=data["split"],  # type: ignore[arg-type]
            )
        except (KeyError, TypeError, ValueError) as error:
            if isinstance(error, DatasetError):
                raise
            raise DatasetError(f"invalid question record: {error}") from error

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "text": self.text,
            "ground_truth": self.ground_truth,
            "category": self.category,
            "gold_pages": self.gold_pages,
            "gold_spans": self.gold_spans,
            "author_date": self.author_date,
            "split": self.split,
        }


def load_questions(path: Path) -> list[Question]:
    questions: list[Question] = []
    try:
        with path.open(encoding="utf-8") as file:
            for line_number, line in enumerate(file, 1):
                if not line.strip():
                    continue
                try:
                    value = json.loads(line)
                except json.JSONDecodeError as error:
                    raise DatasetError(
                        f"invalid JSON on line {line_number}: {error.msg}"
                    ) from error
                if not isinstance(value, dict):
                    raise DatasetError(f"line {line_number} must contain a JSON object")
                questions.append(Question.from_dict(value))
    except OSError as error:
        raise DatasetError(f"could not read dataset {path}") from error
    return questions


def _range_error(name: str, low: int, high: int | None) -> str:
    return (
        f"dataset must contain {low} to {high} {name}"
        if high is not None
        else (f"dataset must contain at least {low} {name}")
    )


def validate_dataset(
    questions: list[Question], policy: DatasetPolicy = PILOT_POLICY
) -> None:
    total = len(questions)
    if total < policy.min_total or (
        policy.max_total is not None and total > policy.max_total
    ):
        raise DatasetError(
            _range_error("questions", policy.min_total, policy.max_total)
        )
    dev_count = sum(question.split == "dev" for question in questions)
    if dev_count < policy.min_dev or (
        policy.max_dev is not None and dev_count > policy.max_dev
    ):
        raise DatasetError(
            _range_error("dev questions", policy.min_dev, policy.max_dev)
        )

    ids = [question.id for question in questions]
    if any(not question_id.strip() for question_id in ids):
        raise DatasetError("question IDs must not be empty")
    if len(ids) != len(set(ids)):
        raise DatasetError("question IDs must be unique")

    held_out_count = sum(question.split == "held_out" for question in questions)
    if held_out_count < policy.min_held_out or (
        policy.max_held_out is not None and held_out_count > policy.max_held_out
    ):
        raise DatasetError(
            _range_error("held_out questions", policy.min_held_out, policy.max_held_out)
        )

    categories = {question.category for question in questions}
    if categories != set(CATEGORIES):
        missing = sorted(set(CATEGORIES) - categories)
        raise DatasetError(
            f"dataset is missing required categories: {', '.join(missing)}"
        )
    per_category = Counter(question.category for question in questions)
    for category in CATEGORIES:
        if per_category[category] < policy.min_per_category:
            raise DatasetError(
                f"category {category!r} needs at least {policy.min_per_category} questions"
            )

    out_of_scope_count = per_category["out_of_scope"]
    if out_of_scope_count < policy.min_out_of_scope:
        raise DatasetError(
            f"dataset must contain at least {policy.min_out_of_scope} out-of-scope questions"
        )
    if out_of_scope_count < policy.min_out_of_scope_ratio * total:
        raise DatasetError(
            f"at least {policy.min_out_of_scope_ratio:.0%} of the questions must be out-of-scope"
        )

    for question in questions:
        if (
            not question.id.strip()
            or not question.text.strip()
            or not question.ground_truth.strip()
        ):
            raise DatasetError(f"question {question.id!r} has an empty required field")
        if question.category == "out_of_scope":
            if question.gold_pages or question.gold_spans:
                raise DatasetError(
                    f"out-of-scope question {question.id!r} must not have gold evidence"
                )
            continue
        if not question.gold_pages and not question.gold_spans:
            raise DatasetError(
                f"in-scope question {question.id!r} requires gold evidence"
            )
        if any(page < 1 for page in question.gold_pages):
            raise DatasetError(f"question {question.id!r} has an invalid gold page")
        if any(
            question.ground_truth.strip() == span.strip()
            for span in question.gold_spans
        ):
            raise DatasetError(
                f"ground truth for question {question.id!r} must not be a verbatim gold span"
            )

    category_splits: dict[Category, Counter[str]] = {
        category: Counter(
            question.split for question in questions if question.category == category
        )
        for category in CATEGORIES
    }
    for category, counts in category_splits.items():
        if not counts["dev"] or not counts["held_out"]:
            raise DatasetError(
                f"split must be stratified: category {category!r} must appear in dev and held_out"
            )


def _split_payload(questions: list[Question]) -> dict[str, list[str]]:
    return {
        split: sorted(question.id for question in questions if question.split == split)
        for split in ("dev", "held_out")
    }


def _split_hash(splits: dict[str, list[str]]) -> str:
    serialized = json.dumps(
        splits, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _content_payload(questions: list[Question]) -> list[dict[str, object]]:
    return [
        question.to_dict()
        for question in sorted(questions, key=lambda question: question.id)
    ]


def _content_hash(questions: list[Question]) -> str:
    serialized = json.dumps(
        _content_payload(questions),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def freeze_split(
    questions: list[Question], path: Path, policy: DatasetPolicy = PILOT_POLICY
) -> str:
    validate_dataset(questions, policy)
    splits = _split_payload(questions)
    fingerprint = _split_hash(splits)
    payload = {
        "splits": splits,
        "sha256": fingerprint,
        "content_sha256": _content_hash(questions),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return fingerprint


def verify_split(questions: list[Question], path: Path) -> None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        splits = payload["splits"]
        recorded_hash = payload["sha256"]
        recorded_content_hash = payload.get("content_sha256")
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as error:
        raise DatasetError(f"invalid frozen split file: {path}") from error

    if not isinstance(splits, dict) or set(splits) != {"dev", "held_out"}:
        raise DatasetError("frozen split must contain dev and held_out IDs")
    expected_hash = _split_hash(splits)
    if recorded_hash != expected_hash:
        raise DatasetError("frozen split hash does not match its IDs")
    if splits != _split_payload(questions):
        raise DatasetError("question IDs or split assignments differ from frozen split")
    if not isinstance(recorded_content_hash, str):
        raise DatasetError("frozen split is missing its content hash")
    if recorded_content_hash != _content_hash(questions):
        raise DatasetError("question content differs from frozen split content hash")


def summarize(questions: list[Question]) -> str:
    """Counts per split and category, as the owner sees them before freezing."""
    lines = [f"{len(questions)} questions"]
    for split in ("dev", "held_out"):
        counts = Counter(q.category for q in questions if q.split == split)
        detail = ", ".join(f"{c}={counts[c]}" for c in CATEGORIES)
        lines.append(f"  {split}: {sum(counts.values())} ({detail})")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """``python -m docu.eval.dataset QUESTIONS.jsonl [--policy docs|pilot] [--freeze SPLIT.json]``."""
    import argparse

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("questions", type=Path)
    parser.add_argument("--policy", choices=("docs", "pilot"), default="docs")
    parser.add_argument("--freeze", type=Path, help="write the frozen split file here")
    args = parser.parse_args(argv)
    policy = DOCS_POLICY if args.policy == "docs" else PILOT_POLICY
    try:
        questions = load_questions(args.questions)
        print(summarize(questions))
        validate_dataset(questions, policy)
        if args.freeze is not None:
            print("split sha256:", freeze_split(questions, args.freeze, policy))
    except DatasetError as error:
        print(f"INVALID: {error}")
        return 1
    print(f"OK ({args.policy} policy)")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
