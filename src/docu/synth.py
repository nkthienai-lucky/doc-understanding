"""Synthetic question generation at ingest time (ADR-006).

Synthetic questions are never part of ``dev`` or ``held-out`` (docs/03 §2): they
carry ``synthetic=True`` and live outside the evaluation files. Each one must be
grounded: its ``evidence`` has to be a verbatim passage of the source chunk
(ADR-006 §3), and the lowest-scoring fraction is dropped (doc2query--).
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from .generation import GeneratorError

MIN_QUESTION_CHARS = 12
MAX_QUESTION_CHARS = 240
MIN_EVIDENCE_CHARS = 20


class ChunkLike(Protocol):
    chunk_id: str
    doc_id: str
    text: str


class Generator(Protocol):
    def generate(self, messages: list[dict[str, str]]) -> str: ...


@dataclass(frozen=True)
class SyntheticQuestion:
    chunk_id: str
    doc_id: str
    question: str
    answer: str
    evidence: str
    generator: str
    synthetic: bool = True


@dataclass
class SynthStats:
    chunks: int = 0
    generation_failures: int = 0
    unparsable: int = 0
    kept: int = 0
    rejected: Counter[str] = field(default_factory=Counter)


SYSTEM = (
    "Bạn tạo câu hỏi kiểm tra cho một đoạn văn bản pháp luật tiếng Việt. "
    "Chỉ dùng thông tin trong đoạn. Chỉ trả về JSON, không giải thích."
)


def build_messages(chunk_text: str, n: int) -> list[dict[str, str]]:
    if n <= 0:
        raise ValueError("n must be positive")
    user = (
        f'Đoạn văn:\n"""\n{chunk_text}\n"""\n\n'
        f"Viết {n} câu hỏi mà người dùng bình thường có thể hỏi và đoạn này trả lời được. "
        "Dùng cách nói đời thường, đừng chép nguyên văn, đừng nhắc số Điều. "
        "Mỗi câu kèm câu trả lời ngắn và một đoạn bằng chứng CHÉP NGUYÊN VĂN từ đoạn văn. "
        'Định dạng: [{"question": "...", "answer": "...", "evidence": "..."}]'
    )
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip().casefold()


def parse_response(raw: str) -> list[dict[str, Any]]:
    """Extract JSON objects from a reply.

    Accepts a JSON array, or a sequence of objects (one per line, which small
    models often emit instead). Think blocks and code fences are ignored.
    """
    text = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL)
    start, end = text.find("["), text.rfind("]")
    if 0 <= start < end:
        try:
            value = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            value = None
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    decoder = json.JSONDecoder()
    items: list[dict[str, Any]] = []
    position = text.find("{")
    while position >= 0:
        try:
            value, stop = decoder.raw_decode(text, position)
        except json.JSONDecodeError:
            position = text.find("{", position + 1)
            continue
        if isinstance(value, dict):
            items.append(value)
        position = text.find("{", stop)
    return items


def validate_item(item: dict[str, Any], chunk_text: str) -> tuple[bool, str]:
    """Return ``(ok, reason)``; ``reason`` names the first failed check."""
    question = item.get("question")
    answer = item.get("answer")
    evidence = item.get("evidence")
    if not (
        isinstance(question, str)
        and isinstance(answer, str)
        and isinstance(evidence, str)
    ):
        return False, "missing_field"
    question, answer, evidence = question.strip(), answer.strip(), evidence.strip()
    if not MIN_QUESTION_CHARS <= len(question) <= MAX_QUESTION_CHARS:
        return False, "question_length"
    if not answer:
        return False, "empty_answer"
    if len(evidence) < MIN_EVIDENCE_CHARS or _norm(evidence) not in _norm(chunk_text):
        return False, "evidence_not_verbatim"
    if _norm(question) in _norm(chunk_text):
        return False, "question_copied_from_chunk"
    return True, "ok"


def generate_for_chunks(
    generator: Generator,
    chunks: Sequence[ChunkLike],
    n_per_chunk: int,
    generator_name: str,
) -> tuple[list[SyntheticQuestion], SynthStats]:
    stats = SynthStats()
    seen: set[tuple[str, str]] = set()
    out: list[SyntheticQuestion] = []
    for chunk in chunks:
        stats.chunks += 1
        try:
            raw = generator.generate(build_messages(chunk.text, n_per_chunk))
        except GeneratorError:
            stats.generation_failures += 1
            continue
        items = parse_response(raw)
        if not items:
            stats.unparsable += 1
            continue
        for item in items[:n_per_chunk]:
            ok, reason = validate_item(item, chunk.text)
            if not ok:
                stats.rejected[reason] += 1
                continue
            key = (chunk.chunk_id, _norm(str(item["question"])))
            if key in seen:
                stats.rejected["duplicate"] += 1
                continue
            seen.add(key)
            out.append(
                SyntheticQuestion(
                    chunk_id=chunk.chunk_id,
                    doc_id=chunk.doc_id,
                    question=str(item["question"]).strip(),
                    answer=str(item["answer"]).strip(),
                    evidence=str(item["evidence"]).strip(),
                    generator=generator_name,
                )
            )
    stats.kept = len(out)
    return out, stats


def filter_lowest(
    questions: Sequence[SyntheticQuestion],
    score: Callable[[SyntheticQuestion], float],
    drop_fraction: float = 0.3,
) -> list[SyntheticQuestion]:
    """doc2query--: drop the ``drop_fraction`` of questions with the lowest score."""
    if not 0 <= drop_fraction < 1:
        raise ValueError("drop_fraction must be in [0, 1)")
    if not questions:
        return []
    ranked = sorted(questions, key=score)
    cut = int(len(ranked) * drop_fraction)
    dropped = {id(q) for q in ranked[:cut]}
    return [q for q in questions if id(q) not in dropped]


def filter_per_chunk(
    questions: Sequence[SyntheticQuestion],
    score: Callable[[SyntheticQuestion], float],
    keep_per_chunk: int,
) -> list[SyntheticQuestion]:
    """Keep the ``keep_per_chunk`` lowest-scoring questions of each chunk.

    ``score`` is "lower is better" (for example the round-trip rank of the source
    chunk). Unlike a global cut (``filter_lowest``), no chunk with at least one
    question ever loses all of them, so hard passages stay covered. Original
    order is kept.
    """
    if keep_per_chunk <= 0:
        raise ValueError("keep_per_chunk must be positive")
    by_chunk: dict[str, list[SyntheticQuestion]] = {}
    for question in questions:
        by_chunk.setdefault(question.chunk_id, []).append(question)
    kept: set[int] = set()
    for group in by_chunk.values():
        best = sorted(group, key=score)[:keep_per_chunk]
        kept.update(id(q) for q in best)
    return [q for q in questions if id(q) in kept]
