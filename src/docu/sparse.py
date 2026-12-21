"""Inverted-index BM25 (Okapi) that scales past ``rank_bm25``.

``rank_bm25`` scores every chunk in Python for every query term (~22 microseconds
per chunk per query in the benchmarks: 1.4 s at 60k chunks). This index keeps
postings sorted by term, so a query touches only the rows that contain its
terms, and scores them with vectorised numpy. Formula, parameters
(``k1=1.5, b=0.75, epsilon=0.25``) and the negative-IDF floor match
``BM25Okapi`` so results are equivalent (tests compare scores directly).

Rows are the concatenation of blocks in insertion order; the caller keeps its own
chunk list in the same order. Zero-score rows are never returned.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from .bm25 import tokenize_vi
from .chunking import Chunk

K1 = 1.5
B = 0.75
EPSILON = 0.25


@dataclass(frozen=True)
class _Block:
    term_ids: npt.NDArray[np.int32]
    rows: npt.NDArray[np.int32]  # local row inside the block
    tf: npt.NDArray[np.float32]
    doc_len: npt.NDArray[np.float32]


@dataclass
class _Built:
    indptr: npt.NDArray[np.int64]
    rows: npt.NDArray[np.int32]
    tf: npt.NDArray[np.float32]
    doc_len: npt.NDArray[np.float32]
    idf: npt.NDArray[np.float64]
    avgdl: float


class SparseBM25:
    def __init__(self) -> None:
        self._vocab: dict[str, int] = {}
        self._blocks: dict[str, _Block] = {}
        self._built: _Built | None = None

    def __len__(self) -> int:
        return sum(len(b.doc_len) for b in self._blocks.values())

    def add_block(self, key: str, chunks: Sequence[Chunk]) -> None:
        if key in self._blocks:
            raise ValueError(f"block {key!r} already exists")
        term_ids: list[int] = []
        rows: list[int] = []
        tfs: list[float] = []
        lengths: list[float] = []
        for row, chunk in enumerate(chunks):
            tokens = tokenize_vi(chunk.text)
            lengths.append(float(len(tokens)))
            for token, count in Counter(tokens).items():
                term_ids.append(self._vocab.setdefault(token, len(self._vocab)))
                rows.append(row)
                tfs.append(float(count))
        self._blocks[key] = _Block(
            np.asarray(term_ids, dtype=np.int32),
            np.asarray(rows, dtype=np.int32),
            np.asarray(tfs, dtype=np.float32),
            np.asarray(lengths, dtype=np.float32),
        )
        self._built = None

    def remove_block(self, key: str) -> None:
        if self._blocks.pop(key, None) is not None:
            self._built = None

    def _build(self) -> _Built:
        if self._built is not None:
            return self._built
        n_terms = len(self._vocab)
        offset = 0
        term_parts, row_parts, tf_parts, len_parts = [], [], [], []
        for block in self._blocks.values():
            term_parts.append(block.term_ids)
            row_parts.append(block.rows + offset)
            tf_parts.append(block.tf)
            len_parts.append(block.doc_len)
            offset += len(block.doc_len)
        if offset == 0:
            empty = np.zeros(0, dtype=np.float32)
            self._built = _Built(
                np.zeros(n_terms + 1, dtype=np.int64),
                np.zeros(0, dtype=np.int32),
                empty,
                empty,
                np.zeros(n_terms),
                1.0,
            )
            return self._built
        terms = np.concatenate(term_parts)
        order = np.argsort(terms, kind="stable")  # keeps rows ascending per term
        counts = np.bincount(terms, minlength=n_terms)
        indptr = np.zeros(n_terms + 1, dtype=np.int64)
        np.cumsum(counts, out=indptr[1:])
        doc_len = np.concatenate(len_parts)
        # IDF exactly as rank_bm25: df-based, negatives floored to eps * mean IDF.
        df = counts.astype(np.float64)
        idf = np.zeros(n_terms)
        present = df > 0
        idf[present] = np.log(offset - df[present] + 0.5) - np.log(df[present] + 0.5)
        average_idf = float(idf[present].sum() / max(int(present.sum()), 1))
        idf[present & (idf < 0)] = EPSILON * average_idf
        self._built = _Built(
            indptr,
            np.concatenate(row_parts)[order],
            np.concatenate(tf_parts)[order],
            doc_len,
            idf,
            float(doc_len.mean()),
        )
        return self._built

    def scores(self, query: str) -> npt.NDArray[np.float64]:
        """Dense BM25 scores for every row (for tests and small corpora)."""
        built = self._build()
        out = np.zeros(len(built.doc_len), dtype=np.float64)
        for token in tokenize_vi(query):  # duplicates count, as in rank_bm25
            term = self._vocab.get(token)
            if term is None:
                continue
            lo, hi = built.indptr[term], built.indptr[term + 1]
            if lo == hi:
                continue
            rows = built.rows[lo:hi]
            tf = built.tf[lo:hi].astype(np.float64)
            length = built.doc_len[rows].astype(np.float64)
            norm = K1 * (1 - B + B * length / built.avgdl)
            out[rows] += built.idf[term] * (tf * (K1 + 1) / (tf + norm))
        return out

    def search(
        self,
        query: str,
        k: int,
        row_mask: npt.NDArray[np.bool_] | None = None,
    ) -> list[tuple[int, float]]:
        """Top-``k`` ``(row, score)`` with score > 0; ties broken by lower row."""
        if k <= 0 or not self._blocks:
            return []
        scores = self.scores(query)
        if row_mask is not None:
            scores = np.where(row_mask, scores, 0.0)
        candidates = np.flatnonzero(scores > 0)
        if candidates.size == 0:
            return []
        if candidates.size > k:
            keep = np.argpartition(-scores[candidates], k - 1)[:k]
            # include every row tied with the k-th score so tie-breaking is exact
            cutoff = scores[candidates][keep].min()
            candidates = candidates[scores[candidates] >= cutoff]
        order = np.lexsort((candidates, -scores[candidates]))[:k]
        return [(int(candidates[i]), float(scores[candidates[i]])) for i in order]
