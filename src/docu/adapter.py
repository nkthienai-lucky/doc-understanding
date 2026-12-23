"""Query adapter: a small linear map on the query embedding, trained on synthetic
question -> passage pairs of the corpus itself (ADR-006: adaptation to the corpus).

Everyday questions and the law's wording land far apart in the embedding space; a
matrix ``W`` (``d x d``, initialised at identity and kept close to it) moves the query
vector toward the passages that answer such questions. Passage vectors stay frozen,
so no re-indexing is needed. Opt-in: the retriever applies it only when given one.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import numpy.typing as npt


class QueryAdapter:
    def __init__(self, matrix: npt.NDArray[np.float32]) -> None:
        if matrix.ndim != 2 or matrix.shape[0] != matrix.shape[1]:
            raise ValueError("adapter matrix must be square")
        self.matrix = np.asarray(matrix, dtype=np.float32)

    @property
    def dim(self) -> int:
        return int(self.matrix.shape[0])

    def __call__(self, vector: npt.ArrayLike) -> list[float]:
        v = np.asarray(vector, dtype=np.float32)
        if v.shape != (self.dim,):
            raise ValueError(f"expected a {self.dim}-dim query vector, got {v.shape}")
        out = self.matrix @ v
        norm = float(np.linalg.norm(out))
        return [float(x) for x in (out / max(norm, 1e-12))]

    def save(self, path: Path) -> None:
        np.save(path, self.matrix, allow_pickle=False)

    @classmethod
    def load(cls, path: Path) -> QueryAdapter:
        return cls(np.load(path, allow_pickle=False))

    @classmethod
    def identity(cls, dim: int) -> QueryAdapter:
        return cls(np.eye(dim, dtype=np.float32))
