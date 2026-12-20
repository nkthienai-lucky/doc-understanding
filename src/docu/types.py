"""Shared result types.

``Hit`` is copied from docs-qa ``store.py`` (commit 398631f) without the
PostgreSQL store, so the citation contract and retrievers do not depend on
psycopg.
"""

from __future__ import annotations

from dataclasses import dataclass

from .chunking import Chunk


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float


@dataclass(frozen=True)
class DocumentInfo:
    doc_id: str
    source: str
    chunk_count: int
