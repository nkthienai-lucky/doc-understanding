"""Split a multi-part question into clauses for multi-query retrieval.

A question that asks several things ("... có phải nộp bản chính không, và bản sao nào là
hợp lệ?") embeds as one blurred vector, so the passages of the second and third point
rank low (issue #82: ~30% of ``multi_chunk`` questions lacked evidence in the top 5).
Retrieving for each clause as well as for the whole question brings them back. No LLM.
"""

from __future__ import annotations

import re

MIN_WORDS = 4
MAX_PARTS = 3  # clauses besides the original question
_SENTENCE = re.compile(r"(?<=[?.;!])\s+|\n+")
_CLAUSE = re.compile(r"(?<=,)\s+|\s+(?:và|hay|còn|đồng thời|hoặc)\s+", re.IGNORECASE)


def _words(text: str) -> int:
    return len(text.split())


def _merge_short(parts: list[str]) -> list[str]:
    merged: list[str] = []
    for part in parts:
        part = part.strip(" ,;.?!\t")
        if not part:
            continue
        if merged and _words(part) < MIN_WORDS:
            merged[-1] = f"{merged[-1]} {part}"
        elif not merged and _words(part) < MIN_WORDS:
            merged.append(part)
        else:
            merged.append(part)
    # a leading short fragment that stayed alone is joined to the next one
    if len(merged) > 1 and _words(merged[0]) < MIN_WORDS:
        merged[1] = f"{merged[0]} {merged[1]}"
        merged = merged[1:]
    return merged


def split_query(text: str, mode: str) -> list[str]:
    """Clauses of ``text`` (without the original). ``mode``: ``off``, ``sentence`` or
    ``clause``. Returns ``[]`` when the question has a single part."""
    if mode == "off":
        return []
    if mode not in ("sentence", "clause"):
        raise ValueError("mode must be off, sentence or clause")
    parts = _SENTENCE.split(text.strip())
    if mode == "clause":
        parts = [piece for part in parts for piece in _CLAUSE.split(part)]
    parts = _merge_short([p for p in parts if p])
    if len(parts) < 2:
        return []
    return parts[:MAX_PARTS]
