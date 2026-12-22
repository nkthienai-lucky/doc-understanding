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

import threading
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
class _Segment:
    """Postings sorted by term for a contiguous run of blocks."""

    keys: tuple[str, ...]
    n_rows: int
    indptr: npt.NDArray[np.int64]  # length = vocabulary size at build time + 1
    rows: npt.NDArray[np.int32]  # local to the segment
    tf: npt.NDArray[np.float32]
    doc_len: npt.NDArray[np.float32]
    sizes: tuple[int, ...] = ()  # rows per block, aligned with ``keys``

    @property
    def offsets(self) -> list[int]:
        out, total = [], 0
        for size in self.sizes:
            out.append(total)
            total += size
        return out

    def df(self, size: int) -> npt.NDArray[np.float64]:
        counts = np.diff(self.indptr).astype(np.float64)
        out = np.zeros(size)
        out[: len(counts)] = counts
        return out


class SparseBM25:
    """Segmented inverted index: one large main segment plus a small tail.

    New blocks land in the tail (rebuilt per addition, cost proportional to the
    tail); when the tail outgrows ``compact_ratio`` of the main segment (and at
    least ``compact_min_rows`` rows) it is merged into main. Queries score both
    segments with global statistics, so results equal a single-segment index.
    Removing a block from main rebuilds main (rare).
    """

    def __init__(
        self,
        compact_min_rows: int = 2000,
        compact_ratio: float = 0.1,
        k1: float = K1,
        b: float = B,
    ) -> None:
        self.k1 = k1
        self.b = b
        self._build_lock = (
            threading.RLock()
        )  # queries build lazily, possibly in parallel
        self._vocab: dict[str, int] = {}
        self._blocks: dict[str, _Block] = {}
        self._main: _Segment | None = None
        self._tail: _Segment | None = None
        self._stats: tuple[float, float, npt.NDArray[np.float64]] | None = None
        self._compact_min_rows = compact_min_rows
        self._compact_ratio = compact_ratio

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
        terms_arr = np.asarray(term_ids, dtype=np.int32)
        order = np.argsort(terms_arr, kind="stable")  # sorted runs make the merge cheap
        self._blocks[key] = _Block(
            terms_arr[order],
            np.asarray(rows, dtype=np.int32)[order],
            np.asarray(tfs, dtype=np.float32)[order],
            np.asarray(lengths, dtype=np.float32),
        )
        self._tail = None  # rebuilt lazily from the blocks not in main
        self._stats = None

    def remove_block(self, key: str) -> None:
        self.remove_blocks([key])

    def remove_blocks(self, keys: Sequence[str]) -> None:
        """Remove several blocks with one pass over the main segment (no sort)."""
        gone = {k for k in keys if self._blocks.pop(k, None) is not None}
        if not gone:
            return
        if self._main is not None and gone & set(self._main.keys):
            self._main = self._without(self._main, gone)
        self._tail = None
        self._stats = None

    @staticmethod
    def _without(seg: _Segment, gone: set[str]) -> _Segment | None:
        """Drop blocks from a segment without rebuilding it (no sort)."""
        offsets = seg.offsets
        drop = np.zeros(seg.n_rows, dtype=bool)
        for key, start, size in zip(seg.keys, offsets, seg.sizes, strict=True):
            if key in gone:
                drop[start : start + size] = True
        if bool(drop.all()):
            return None
        new_row = np.cumsum(~drop, dtype=np.int64) - 1  # old row -> new row
        counts = np.diff(seg.indptr)
        terms = np.repeat(np.arange(len(counts), dtype=np.int32), counts)
        keep = ~drop[seg.rows]
        indptr = np.zeros(len(counts) + 1, dtype=np.int64)
        np.cumsum(np.bincount(terms[keep], minlength=len(counts)), out=indptr[1:])
        survivors = [
            (key, size)
            for key, size in zip(seg.keys, seg.sizes, strict=True)
            if key not in gone
        ]
        return _Segment(
            tuple(k for k, _ in survivors),
            int((~drop).sum()),
            indptr,
            new_row[seg.rows[keep]].astype(np.int32),
            seg.tf[keep],
            seg.doc_len[~drop],
            tuple(size for _, size in survivors),
        )

    def _segment(self, keys: Sequence[str]) -> _Segment | None:
        if not keys:
            return None
        n_terms = len(self._vocab)
        offset = 0
        term_parts, row_parts, tf_parts, len_parts = [], [], [], []
        for key in keys:
            block = self._blocks[key]
            term_parts.append(block.term_ids)
            row_parts.append(block.rows + offset)
            tf_parts.append(block.tf)
            len_parts.append(block.doc_len)
            offset += len(block.doc_len)
        terms = np.concatenate(term_parts)
        order = np.argsort(terms, kind="stable")  # keeps rows ascending per term
        counts = np.bincount(terms, minlength=n_terms)
        indptr = np.zeros(n_terms + 1, dtype=np.int64)
        np.cumsum(counts, out=indptr[1:])
        return _Segment(
            tuple(keys),
            offset,
            indptr,
            np.concatenate(row_parts)[order],
            np.concatenate(tf_parts)[order],
            np.concatenate(len_parts),
            tuple(len(self._blocks[k].doc_len) for k in keys),
        )

    def _segments(self) -> list[_Segment]:
        main_keys = set(self._main.keys) if self._main else set()
        rest = [k for k in self._blocks if k not in main_keys]
        main_rows = self._main.n_rows if self._main else 0
        tail_rows = sum(len(self._blocks[k].doc_len) for k in rest)
        if self._main is None or (
            tail_rows >= self._compact_min_rows
            and tail_rows > self._compact_ratio * main_rows
        ):
            self._main = self._segment(list(self._blocks))  # compaction
            self._tail = None
            rest = []
        if rest and (self._tail is None or self._tail.keys != tuple(rest)):
            self._tail = self._segment(rest)
        elif not rest:
            self._tail = None
        return [s for s in (self._main, self._tail) if s is not None]

    def _global(
        self, segments: list[_Segment]
    ) -> tuple[float, float, npt.NDArray[np.float64]]:
        """``(avgdl, average_idf, idf)`` over both segments, as one index would."""
        if self._stats is not None:
            return self._stats
        size = len(self._vocab)
        n = sum(seg.n_rows for seg in segments)
        df = sum((seg.df(size) for seg in segments), np.zeros(size))
        present = df > 0
        idf = np.zeros(size)
        idf[present] = np.log(n - df[present] + 0.5) - np.log(df[present] + 0.5)
        average_idf = float(idf[present].sum() / max(int(present.sum()), 1))
        idf[present & (idf < 0)] = EPSILON * average_idf
        total_len = sum(float(seg.doc_len.sum()) for seg in segments)
        self._stats = (total_len / max(n, 1), average_idf, idf)
        return self._stats

    def warm(self) -> None:
        """Build the segments and global statistics now instead of at the first query.

        The first build copies and sorts every posting (a 1.9 GB transient peak at 500k
        chunks, several seconds): better paid at start-up than by the first user.
        """
        with self._build_lock:
            segments = self._segments()
            if segments:
                self._global(segments)

    def scores(self, query: str) -> npt.NDArray[np.float64]:
        """Dense BM25 scores for every row (for tests and small corpora)."""
        with self._build_lock:
            segments = self._segments()
            if not segments:
                return np.zeros(0)
            avgdl, _, idf = self._global(segments)
        parts = []
        for seg in segments:
            out = np.zeros(seg.n_rows, dtype=np.float64)
            # rank_bm25 scores a repeated query token once per occurrence; scoring
            # it once and multiplying by the count is the same sum, half the work.
            for token, times in Counter(tokenize_vi(query)).items():
                term = self._vocab.get(token)
                if term is None or term + 1 >= len(seg.indptr):
                    continue
                lo, hi = seg.indptr[term], seg.indptr[term + 1]
                if lo == hi:
                    continue
                rows = seg.rows[lo:hi]
                tf = seg.tf[lo:hi]
                norm = self.k1 * (1 - self.b + self.b * seg.doc_len[rows] / avgdl)
                out[rows] += (times * idf[term]) * (tf * (self.k1 + 1) / (tf + norm))
            parts.append(out)
        return np.concatenate(parts)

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
