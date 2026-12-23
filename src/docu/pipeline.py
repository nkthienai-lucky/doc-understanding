"""Hybrid retrieval pipeline: permission-scoped index, RRF, optional rerank, cache.

Implements the configuration that won the M1/M2 experiments
(docs/benchmarks/2026-12-21-m1-rerank-experiments.md) behind small protocols so
the models can be swapped or faked in tests:

* vector + BM25 candidates, fused with reciprocal rank fusion;
* a cross-encoder rerank of the top ``rerank_n`` fused candidates, skipped when
  the vector and BM25 rankings agree on the first chunk;
* ADR-005: the permission filter runs *inside* both searches (never after the
  top-k cut), and cached results are keyed by tenant, ACL scope and index
  version and re-checked against the caller's permissions on every hit.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import statistics
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

import numpy as np
import numpy.typing as npt

from .accents import AccentRestorer, is_unaccented
from .bm25 import reciprocal_rank_fusion
from .chunking import Chunk
from .corpus import normalize_text
from .glossary import expand_query
from .querysplit import split_query
from .sparse import SparseBM25
from .types import Hit

if TYPE_CHECKING:
    from .shards import ShardedIndex


def _numpy_matmul(
    matrix: npt.NDArray[np.float32], query: npt.NDArray[np.float32]
) -> npt.NDArray[np.float32]:
    return matrix @ query


def _run_here[T](work: Callable[[], T]) -> T:
    return work()


class Embedder(Protocol):
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, query: str) -> list[float]: ...


class Reranker(Protocol):
    def score(self, query: str, passages: Sequence[str]) -> Sequence[float]: ...


MAX_EXTRA_QUERIES = 4


@dataclass(frozen=True)
class RetrievalConfig:
    candidates: int = 50
    rerank_n: int = 6
    # Weight of the fused (RRF) rank prior added to the z-scored reranker score:
    # 0 = pure rerank order. Chosen by cross-validation on the smoke set
    # (docs/benchmarks/2026-12-21-m1-rerank-experiments.md, round 14).
    rank_prior_weight: float = 4.0
    top_k: int = 5
    # Fusion chosen on 192 questions (smoke + paraphrased) with the dense model
    # that wins there (docs/benchmarks, round 16). Dense-led: with a good embedder
    # the BM25-heavy weights of round 15 *hurt* paraphrased questions.
    rrf_k: int = 10
    vector_weight: float = 2.0
    bm25_weight: float = 0.5
    # An unaccented query is restored (see docu.accents) before the dense search and
    # leans a bit more on BM25, whose tokens are accent-insensitive (round 17).
    restore_accents: bool = True
    unaccented_bm25_weight: float = 1.0
    skip_rerank_when_agree: bool = True
    cache_size: int = 1024
    # Multi-query retrieval for multi-part questions (docu.querysplit): ``off`` (default),
    # ``sentence`` or ``clause``. Each clause adds its own dense and BM25 rankings to the
    # fusion at ``sub_query_weight`` times the weight of the matching channel.
    multi_query: str = "off"
    sub_query_weight: float = 0.5
    # Legal-glossary expansion (docu.glossary): everyday wording -> the law's own terms.
    glossary: bool = False
    # Keep only legal phrases found in at most this many passages (0 = no filter): rare
    # terms discriminate, generic ones ("lương hưu") only blur the query.
    glossary_max_df: int = 0

    def __post_init__(self) -> None:
        if min(self.candidates, self.top_k, self.rrf_k) <= 0:
            raise ValueError("candidates, top_k and rrf_k must be positive")
        if self.rerank_n < 0 or self.cache_size < 0:
            raise ValueError("rerank_n and cache_size must not be negative")
        if self.rank_prior_weight < 0 or self.vector_weight < 0 or self.bm25_weight < 0:
            raise ValueError("weights must not be negative")
        if self.multi_query not in ("off", "sentence", "clause"):
            raise ValueError("multi_query must be off, sentence or clause")
        if self.sub_query_weight < 0:
            raise ValueError("sub_query_weight must not be negative")


def fsync_dir(directory: Path) -> None:
    """Flush a directory entry (rename) to disk; best effort where unsupported."""
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def remove_stale_tmp(directory: Path) -> int:
    """Delete ``*.tmp`` files a crashed save left behind (top level and one level of
    tenant shards); returns how many were removed."""
    removed = 0
    if not directory.is_dir():
        return 0
    for path in [*directory.glob("*.tmp"), *directory.glob("*/*.tmp")]:
        if path.is_file():
            path.unlink(missing_ok=True)
            removed += 1
    return removed


@dataclass(frozen=True)
class Principal:
    """Who is asking: one tenant and the groups they belong to."""

    tenant: str
    groups: frozenset[str] = frozenset()

    @property
    def scope_hash(self) -> str:
        raw = json.dumps([self.tenant, sorted(self.groups)], ensure_ascii=True)
        return hashlib.sha256(raw.encode()).hexdigest()[:16]


@dataclass(frozen=True)
class DocumentRecord:
    doc_id: str
    tenant: str
    version: str
    acl_groups: frozenset[str] = frozenset()  # empty: whole tenant may read

    def readable_by(self, principal: Principal) -> bool:
        if self.tenant != principal.tenant:
            return False
        return not self.acl_groups or bool(self.acl_groups & principal.groups)


@dataclass
class RetrievalResult:
    hits: list[Hit]
    cache_hit: bool = False
    reranked: bool = False
    stage_ms: dict[str, float] = field(default_factory=dict)


def canonical_query(query: str) -> str:
    """Cache key form: NFC, collapsed whitespace, case-folded, diacritics kept.

    Dense retrieval depends on diacritics, so "thu viec" and "thử việc" must not
    share a cached result."""
    return normalize_text(query).casefold()


def combine_scores(scores: Sequence[float], rank_prior_weight: float) -> list[float]:
    """z-score the reranker scores and subtract a prior that grows with fused rank.

    ``total_i = z_i - weight * i / (n - 1)`` where ``i`` is the candidate's rank
    in the fused list (0 = best). Pure reranker order at ``weight = 0``; a large
    weight keeps the fused order.
    """
    n = len(scores)
    if n == 0:
        return []
    mean = statistics.fmean(scores)
    spread = statistics.pstdev(scores) or 1.0
    denominator = max(1, n - 1)
    return [
        (float(score) - mean) / spread - rank_prior_weight * i / denominator
        for i, score in enumerate(scores)
    ]


class HybridIndex:
    """In-memory chunk store with exact vector search, BM25 and ACL masks.

    Vectors live in a capacity-doubling buffer, so adding a document only writes at
    the end; removing one compacts the buffer (rare). Per-mutation caches keep the
    per-query cost independent of the number of documents.
    """

    def __init__(self, vector_dtype: str = "float32") -> None:
        if vector_dtype not in {"float32", "float16"}:
            raise ValueError("vector_dtype must be float32 or float16")
        # float16 halves the vector memory and, with ``torch_matmul``, the product time;
        # score resolution drops to ~5e-4 (docs/benchmarks, round 31).
        self.vector_dtype = np.dtype(vector_dtype)
        self._docs: dict[str, DocumentRecord] = {}
        self._chunks: list[Chunk] = []
        self._buffer: npt.NDArray[np.floating[Any]] | None = None
        self._code_buffer: npt.NDArray[np.int32] = np.zeros(0, dtype=np.int32)
        self._code_of: dict[str, int] = {}
        self._next_code = 0
        self._id_map: dict[str, Chunk] | None = None
        self._bm25 = SparseBM25()
        # One restorer per tenant: statistics of one tenant's documents must not steer
        # another tenant's query restoration (ADR-005 isolation).
        self._restorers: dict[str, AccentRestorer] = {}
        self._version: str | None = None
        self._tenant_versions: dict[str, str] = {}
        self._allowed: dict[tuple[str, frozenset[str]], set[str]] = {}
        # Soft deletion: a removed document disappears at once (its rows lose their
        # ACL code) and is physically dropped by ``compact`` once enough has piled up.
        self.embedder_id = (
            ""  # model that produced the stored vectors (checked on load)
        )
        self._block_of: dict[str, str] = {}
        self._dead_blocks: list[tuple[str, int]] = []  # (block key, rows)
        self._dead_rows = 0
        self._generation = 0
        self._mutations = (
            0  # bumped by every change; lets a saver tell clean from dirty
        )
        self.compact_min_rows = 1000
        self.compact_ratio = 0.2

    def add_document(
        self,
        record: DocumentRecord,
        chunks: Sequence[Chunk],
        vectors: Sequence[Sequence[float] | npt.NDArray[np.float32]],
    ) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("chunks and vectors must have the same length")
        if any(chunk.doc_id != record.doc_id for chunk in chunks):
            raise ValueError("every chunk must belong to the document")
        rows = np.asarray(vectors, dtype=np.float32).reshape(len(chunks), -1)
        norms = np.linalg.norm(rows, axis=1, keepdims=True) if len(chunks) else rows
        if len(chunks) and bool((norms == 0).any()):
            raise ValueError("zero vector")
        existing = self._docs.get(record.doc_id)
        if existing is not None and existing.tenant != record.tenant:
            # Defence in depth: a document id must never move between tenants.
            raise ValueError("document id belongs to another tenant")
        if (
            len(chunks)
            and self._buffer is not None
            and rows.shape[1] != self._buffer.shape[1]
        ):
            # Validate before mutating: a failed re-ingest must not lose the old rows.
            raise ValueError("vector dimension differs from the index")
        if existing is not None:
            self._soft_remove(record.doc_id)
        self._docs[record.doc_id] = record
        code = self._next_code
        self._next_code += 1
        self._code_of[record.doc_id] = code
        if len(chunks):
            self._append(rows / norms, code)
        self._chunks.extend(chunks)
        if self._id_map is not None:  # keep the lookup in step instead of rebuilding it
            self._id_map.update((c.chunk_id, c) for c in chunks)
        self._generation += 1
        block = f"{record.doc_id}#{self._generation}"
        self._block_of[record.doc_id] = block
        self._bm25.add_block(block, chunks)
        self._restorers.setdefault(record.tenant, AccentRestorer()).add_texts(
            c.text for c in chunks
        )
        self._invalidate()
        self._maybe_compact()

    def _append(self, rows: npt.NDArray[np.float32], code: int) -> None:
        n = len(self._chunks)
        needed = n + len(rows)
        if self._buffer is None:
            capacity = max(1024, needed)
            self._buffer = np.zeros((capacity, rows.shape[1]), dtype=self.vector_dtype)
            self._code_buffer = np.zeros(capacity, dtype=np.int32)
        elif needed > len(self._buffer):
            capacity = max(needed, 2 * len(self._buffer))
            grown = np.zeros((capacity, self._buffer.shape[1]), dtype=self.vector_dtype)
            grown[:n] = self._buffer[:n]
            self._buffer = grown
            codes = np.zeros(capacity, dtype=np.int32)
            codes[:n] = self._code_buffer[:n]
            self._code_buffer = codes
        elif rows.shape[1] != self._buffer.shape[1]:
            raise ValueError("vector dimension differs from the index")
        self._buffer[n:needed] = rows
        self._code_buffer[n:needed] = code

    def _invalidate(self) -> None:
        self._mutations += 1
        self._version = None
        self._tenant_versions = {}
        self._allowed = {}

    def _soft_remove(self, doc_id: str) -> None:
        code = self._code_of.pop(doc_id)
        rows = int((self._code_buffer[: len(self._chunks)] == code).sum())
        del self._docs[doc_id]
        self._dead_blocks.append((self._block_of.pop(doc_id), rows))
        self._dead_rows += rows

    def remove_document(self, doc_id: str) -> None:
        """Hide the document immediately; physical cleanup is amortised."""
        if doc_id not in self._docs:
            return
        self._soft_remove(doc_id)
        self._invalidate()
        self._maybe_compact()

    def _maybe_compact(self) -> None:
        if self._dead_rows >= max(
            self.compact_min_rows, self.compact_ratio * max(len(self._chunks), 1)
        ):
            self.compact()

    def _live_rows(self) -> npt.NDArray[np.bool_]:
        codes = self._code_buffer[: len(self._chunks)]
        return np.isin(codes, np.fromiter(self._code_of.values(), dtype=np.int32))

    def compact(self) -> None:
        """Physically drop soft-deleted rows (one pass over the vectors and postings)."""
        if not self._dead_blocks:
            return
        live = self._live_rows()
        if self._buffer is not None:
            kept = int(live.sum())
            # Copy-on-write: a snapshot being written outside the lock may still hold a
            # view of the old buffer, so compaction must never rewrite it in place.
            grown = np.zeros_like(self._buffer)
            grown[:kept] = self._buffer[: len(live)][live]
            self._buffer = grown
            self._code_buffer[:kept] = self._code_buffer[: len(live)][live]
        self._chunks = [c for c, keep in zip(self._chunks, live, strict=True) if keep]
        self._bm25.remove_blocks([key for key, _ in self._dead_blocks])
        self._dead_blocks = []
        self._dead_rows = 0
        self._id_map = None  # drop entries of removed chunks
        self._invalidate()

    @property
    def index_version(self) -> str:
        if self._version is None:
            parts = sorted(
                (d.doc_id, d.version, sorted(d.acl_groups)) for d in self._docs.values()
            )
            raw = json.dumps(parts, ensure_ascii=True)  # unambiguous: no joined strings
            self._version = hashlib.sha256(raw.encode()).hexdigest()[:16]
        return self._version

    def tenant_version(self, tenant: str) -> str:
        """Version of one tenant's documents and ACLs only (cache key, ADR-005 §2).

        Ingesting into another tenant leaves it unchanged; any document or ACL change
        of ``tenant`` changes it.
        """
        version = self._tenant_versions.get(tenant)
        if version is None:
            parts = sorted(
                (d.doc_id, d.version, sorted(d.acl_groups))
                for d in self._docs.values()
                if d.tenant == tenant
            )
            raw = json.dumps([tenant, parts], ensure_ascii=True)
            version = hashlib.sha256(raw.encode()).hexdigest()[:16]
            self._tenant_versions[tenant] = version
        return version

    def set_acl(self, doc_id: str, acl_groups: frozenset[str]) -> None:
        """Change who may read a document without re-ingesting it.

        The ACL is part of ``index_version``, so cached results of every scope are
        invalidated together.
        """
        record = self._docs.get(doc_id)
        if record is None:
            raise KeyError(doc_id)
        self._docs[doc_id] = DocumentRecord(
            record.doc_id, record.tenant, record.version, acl_groups
        )
        self._invalidate()

    def record(self, doc_id: str) -> DocumentRecord | None:
        return self._docs.get(doc_id)

    def all_chunks(self) -> list[Chunk]:
        if not self._dead_rows:
            return list(self._chunks)
        live = self._live_rows()
        return [c for c, keep in zip(self._chunks, live, strict=True) if keep]

    def __len__(self) -> int:
        return len(self._chunks) - self._dead_rows

    def allowed_docs(self, principal: Principal) -> set[str]:
        key = (principal.tenant, principal.groups)
        cached = self._allowed.get(key)
        if cached is None:
            cached = {d.doc_id for d in self._docs.values() if d.readable_by(principal)}
            self._allowed[key] = cached
        return cached

    def restore_accents(self, query: str, tenant: str) -> str:
        restorer = self._restorers.get(tenant)
        return restorer.restore(query) if restorer is not None else query

    def warm(self) -> None:
        """Pay the lazy BM25 build now (see ``SparseBM25.warm``)."""
        self._bm25.warm()

    def shard_for(self, principal: Principal) -> HybridIndex:
        """The index that serves ``principal`` (itself; see ``ShardedIndex``)."""
        return self

    def chunk(self, chunk_id: str) -> Chunk:
        if self._id_map is None:
            self._id_map = {c.chunk_id: c for c in self.all_chunks()}
        return self._id_map[chunk_id]

    def _row_mask(self, allowed: set[str]) -> npt.NDArray[np.bool_]:
        codes = self._code_buffer[: len(self._chunks)]
        wanted = np.array([self._code_of[d] for d in allowed if d in self._code_of])
        return np.isin(codes, wanted)

    @staticmethod
    def _product(
        matmul: Callable[..., Any] | None,
        matrix: npt.NDArray[np.floating[Any]],
        query: npt.NDArray[np.float32],
    ) -> npt.NDArray[np.float32]:
        """``matrix @ query`` as float32 scores whatever the stored precision."""
        product = (matmul or _numpy_matmul)(
            matrix, query.astype(matrix.dtype, copy=False)
        )
        return np.asarray(product, dtype=np.float32)

    def search_vector(
        self,
        query_vector: Sequence[float],
        k: int,
        allowed: set[str],
        matmul: Callable[
            [npt.NDArray[np.float32], npt.NDArray[np.float32]], npt.NDArray[np.float32]
        ]
        | None = None,
    ) -> list[str]:
        if not self._chunks or not allowed or self._buffer is None:
            return []
        n = len(self._chunks)
        matrix = self._buffer[:n]
        mask = self._row_mask(allowed)
        count = int(mask.sum())
        if count == 0:
            return []
        query = np.asarray(query_vector, dtype=np.float32)
        query = query / max(float(np.linalg.norm(query)), 1e-12)
        if count * 4 < n:  # small readable subset: gather it, then multiply
            rows = np.flatnonzero(mask)
            scores = self._product(matmul, matrix[rows], query)
        else:  # large subset: one matmul over the whole matrix, no copy
            rows = np.arange(n)
            scores = np.where(mask, self._product(matmul, matrix, query), -np.inf)
        top = np.argpartition(-scores, min(k, len(scores)) - 1)[:k]
        order = top[np.lexsort((rows[top], -scores[top]))]
        return [
            self._chunks[int(rows[i])].chunk_id for i in order if scores[i] > -np.inf
        ]

    def search_bm25(self, query: str, k: int, allowed: set[str]) -> list[str]:
        if not self._chunks or not allowed:
            return []
        mask = self._row_mask(allowed)
        return [
            self._chunks[row].chunk_id for row, _ in self._bm25.search(query, k, mask)
        ]

    # -- persistence -----------------------------------------------------------
    # Vectors go to a plain ``.npy`` and everything else to JSON: no pickle, so a
    # tampered data directory cannot execute code when loaded.

    def snapshot(self, embedder_id: str = "") -> Callable[[Path], None]:
        """Capture a consistent state cheaply; the returned writer does the slow I/O.

        Call under the service's write lock (or any lock excluding mutations). Only
        O(rows) pointer work happens here: ``Chunk`` and ``DocumentRecord`` are frozen,
        and the vector buffer is only ever appended past ``len(self._chunks)`` or
        replaced wholesale (``compact`` is copy-on-write), so a prefix view stays
        valid and unchanged after the lock is released. The writer can run lock-free.
        """
        rows = len(self._chunks)
        docs = list(self._docs.values())
        chunks = self.all_chunks()
        live = self._live_rows() if self._dead_rows else None
        view = None if self._buffer is None else self._buffer[:rows]
        dtype = self.vector_dtype

        def write(directory: Path) -> None:
            directory.mkdir(parents=True, exist_ok=True)
            meta: dict[str, Any] = {
                "embedder": embedder_id,
                "docs": [
                    {**asdict(d), "acl_groups": sorted(d.acl_groups)} for d in docs
                ],
                "chunks": [asdict(c) for c in chunks],
            }
            if view is None:
                matrix = np.zeros((0, 0), dtype=dtype)
            elif live is not None:
                matrix = view[live]
            else:
                matrix = view
            save_id = uuid.uuid4().hex[:12]
            vectors_name = f"vectors-{save_id}.npy"
            meta["vectors"] = vectors_name
            # The vectors file has a fresh name and is written first; ``meta.json``
            # (which names it) is replaced last in one atomic rename, so a crash leaves
            # either the old consistent pair or the new one, never a new meta with old
            # vectors.
            for name, emit in (
                (vectors_name, lambda f: np.save(f, matrix, allow_pickle=False)),
                (
                    "meta.json",
                    lambda f: f.write(json.dumps(meta, ensure_ascii=False).encode()),
                ),
            ):
                tmp = directory / (name + ".tmp")
                with tmp.open("wb") as handle:
                    emit(handle)
                    handle.flush()
                    os.fsync(handle.fileno())
                tmp.replace(
                    directory / name
                )  # atomic: readers never see a partial file
                fsync_dir(directory)  # make the rename itself durable
            for stale in directory.glob("vectors*.npy"):
                if stale.name != vectors_name:
                    stale.unlink(missing_ok=True)

        return write

    def save(self, directory: Path, embedder_id: str = "") -> None:
        self.snapshot(embedder_id)(directory)

    @classmethod
    def load(cls, directory: Path, vector_dtype: str = "float32") -> HybridIndex:
        meta = json.loads((directory / "meta.json").read_text(encoding="utf-8"))
        matrix = np.load(
            directory / str(meta.get("vectors", "vectors.npy")), allow_pickle=False
        )
        if matrix.shape[0] != len(meta["chunks"]):
            raise ValueError("index files are inconsistent")
        index = cls(vector_dtype)
        index.embedder_id = str(meta.get("embedder", ""))
        by_doc: dict[str, list[tuple[Chunk, npt.NDArray[np.float32]]]] = {}
        for chunk_data, row in zip(meta["chunks"], matrix, strict=True):
            chunk = Chunk(**chunk_data)
            by_doc.setdefault(chunk.doc_id, []).append((chunk, row))
        for doc in meta["docs"]:
            record = DocumentRecord(
                doc["doc_id"],
                doc["tenant"],
                doc["version"],
                frozenset(doc["acl_groups"]),
            )
            pairs = by_doc.get(record.doc_id, [])
            index.add_document(record, [c for c, _ in pairs], [r for _, r in pairs])
        return index


class Persister:
    """Two-phase, coalescing saver: snapshot under the lock, write outside it.

    ``prepare`` runs while the caller holds the write lock and returns a ``flush``
    callable to run *after* releasing it. Saves are serialised by one lock; a flush
    whose change an already finished save covers returns at once, and otherwise the
    newest prepared snapshot is written (it includes every earlier change), so a burst
    of N mutations costs far fewer than N full writes. A failed save raises to the
    caller whose flush performed it and leaves the change unsaved, so the next flush
    retries it. When ``flush`` returns, the change that created it is on disk.
    """

    def __init__(
        self, index: HybridIndex | ShardedIndex, directory: Path, embedder_id: str
    ) -> None:
        self.index = index
        self.directory = directory
        self.embedder_id = embedder_id
        self._save_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._seq = 0
        self._saved = 0
        self._latest: tuple[int, Callable[[Path], None]] | None = None

    def prepare(self) -> Callable[[], None]:
        job = self.index.snapshot(self.embedder_id)
        with self._state_lock:
            self._seq += 1
            seq = self._seq
            self._latest = (seq, job)
        return partial(self._flush, seq)

    def _flush(self, seq: int) -> None:
        with self._save_lock:
            if self._saved >= seq:
                return  # a newer snapshot (taken after this change) is already on disk
            with self._state_lock:
                assert self._latest is not None
                latest_seq, job = self._latest
            job(self.directory)
            self._saved = latest_seq

    def save_now(self) -> None:
        """Synchronous full save; the caller must exclude mutations."""
        with self._save_lock:
            self.index.save(self.directory, self.embedder_id)


class Retriever:
    """Hybrid retrieval over a :class:`HybridIndex`.

    Thread-safety: ``retrieve`` may be called from many threads at once. Index
    reads happen under ``read_lock`` (a reader/writer lock's read side in the
    service); model work (query embedding, reranking) goes through ``run`` so the
    caller can pin it to one inference thread without holding the index lock.
    """

    def __init__(
        self,
        index: HybridIndex | ShardedIndex,
        embedder: Embedder,
        reranker: Reranker | None = None,
        config: RetrievalConfig | None = None,
        read_lock: Callable[
            [], contextlib.AbstractContextManager[Any]
        ] = contextlib.nullcontext,
        vector_matmul: Callable[..., Any] | None = None,
        query_transform: Callable[[Sequence[float]], Sequence[float]] | None = None,
    ) -> None:
        # Optional map applied to every query embedding (docu.adapter.QueryAdapter).
        self.query_transform = query_transform
        # When set, the vector product runs on the inference thread (via ``run``) so it
        # shares one thread pool with the embedder instead of competing with it.
        self.vector_matmul = vector_matmul
        self.index = index
        self.embedder = embedder
        self.reranker = reranker
        self.config = config or RetrievalConfig()
        self.read_lock = read_lock
        self._cache: OrderedDict[tuple[str, str, str, str], list[Hit]] = OrderedDict()
        self._cache_lock = threading.Lock()
        self._df_cache: dict[tuple[str, str], int] = {}

    def cache_key(self, query: str, principal: Principal) -> tuple[str, str, str, str]:
        """Public key of the retrieval cache; also scopes the answer cache."""
        return self._cache_key(query, principal)

    def readable_doc_ids(self, principal: Principal) -> set[str]:
        with self.read_lock():
            return set(self.index.shard_for(principal).allowed_docs(principal))

    def _cache_key(
        self, query: str, principal: Principal, extra: Sequence[str] = ()
    ) -> tuple[str, str, str, str]:
        cfg = self.config
        shape = (
            f"{cfg.candidates}/{cfg.rerank_n}/{cfg.top_k}/{cfg.rrf_k}/"
            f"{cfg.skip_rerank_when_agree}/{cfg.rank_prior_weight}/"
            f"{cfg.vector_weight}/{cfg.bm25_weight}/{cfg.restore_accents}/"
            f"{cfg.unaccented_bm25_weight}/{cfg.multi_query}/{cfg.sub_query_weight}/{cfg.glossary}/{cfg.glossary_max_df}"
        )
        return (
            principal.tenant + ":" + principal.scope_hash,
            canonical_query(query)
            + (
                "\x1f" + "\x1f".join(canonical_query(e) for e in extra) if extra else ""
            ),
            self.index.shard_for(principal).tenant_version(principal.tenant),
            shape + (":r" if self.reranker else ":n"),
        )

    def _glossary_queries(self, query: str, principal: Principal) -> list[str]:
        max_df = self.config.glossary_max_df
        if max_df <= 0:
            return expand_query(query)
        with self.read_lock():
            index = self.index.shard_for(principal)
            version = index.tenant_version(principal.tenant)
            texts = [c.text.casefold() for c in index.all_chunks()]

        def rare(phrase: str) -> bool:
            key = (version, phrase)
            df = self._df_cache.get(key)
            if df is None:
                needle = phrase.casefold()
                df = sum(needle in text for text in texts)
                if len(self._df_cache) > 4096:
                    self._df_cache.clear()
                self._df_cache[key] = df
            return 0 < df <= max_df

        return expand_query(query, keep=rare)

    def retrieve(
        self,
        query: str,
        principal: Principal,
        run: Callable[[Callable[[], Any]], Any] = _run_here,
        extra_queries: Sequence[str] = (),
    ) -> RetrievalResult:
        """``extra_queries``: rewrites of the question (for example in the wording of the
        law, produced by an LLM) searched like clauses of a multi-part question."""
        cfg = self.config
        extra = [e for e in extra_queries if e.strip()][:MAX_EXTRA_QUERIES]
        if cfg.glossary:
            extra = [*extra, *self._glossary_queries(query, principal)][
                :MAX_EXTRA_QUERIES
            ]
        timings: dict[str, float] = {}
        unaccented = cfg.restore_accents and is_unaccented(query)

        # A: cache and the (accent-restored) dense query, under the read lock.
        with self.read_lock():
            index = self.index.shard_for(principal)
            allowed = index.allowed_docs(principal)
            key = self._cache_key(query, principal, extra)
            with self._cache_lock:
                cached = self._cache.get(key) if cfg.cache_size else None
                if cached is not None:
                    self._cache.move_to_end(key)
            if cached is not None:
                # ADR-005 §4: re-check every cited document on a hit.
                hits = [h for h in cached if h.chunk.doc_id in allowed]
                return RetrievalResult(hits=hits, cache_hit=True)
            dense_query = (
                index.restore_accents(query, principal.tenant) if unaccented else query
            )
            clauses = [*split_query(query, cfg.multi_query), *extra]
            dense_clauses = [
                index.restore_accents(c, principal.tenant) if unaccented else c
                for c in clauses
            ]

        # B: model work, on the inference thread, without the index lock.
        t0 = time.perf_counter()
        qvec = run(partial(self.embedder.embed_query, dense_query))
        clause_vecs = [
            run(partial(self.embedder.embed_query, c)) for c in dense_clauses
        ]
        if self.query_transform is not None:
            qvec = self.query_transform(qvec)
            clause_vecs = [self.query_transform(v) for v in clause_vecs]
        t1 = time.perf_counter()

        # C: index search; parallel with other queries' searches.
        with self.read_lock():
            index = self.index.shard_for(principal)  # may have changed during B
            allowed = index.allowed_docs(principal)
            key = self._cache_key(query, principal, extra)
            if self.vector_matmul is not None:
                vector_ids = run(
                    partial(
                        index.search_vector,
                        qvec,
                        cfg.candidates,
                        allowed,
                        self.vector_matmul,
                    )
                )
            else:
                vector_ids = index.search_vector(qvec, cfg.candidates, allowed)
            bm25_ids = index.search_bm25(query, cfg.candidates, allowed)
            bm25_weight = cfg.unaccented_bm25_weight if unaccented else cfg.bm25_weight
            rankings = [vector_ids, bm25_ids]
            weights = [cfg.vector_weight, bm25_weight]
            for clause, clause_vec in zip(clauses, clause_vecs, strict=True):
                rankings.append(
                    index.search_vector(clause_vec, cfg.candidates, allowed)
                )
                weights.append(cfg.vector_weight * cfg.sub_query_weight)
                rankings.append(index.search_bm25(clause, cfg.candidates, allowed))
                weights.append(bm25_weight * cfg.sub_query_weight)
            fused = [
                cid for cid, _ in reciprocal_rank_fusion(rankings, cfg.rrf_k, weights)
            ]
            agree = bool(vector_ids and bm25_ids and vector_ids[0] == bm25_ids[0])
            rerank = (
                self.reranker is not None
                and cfg.rerank_n > 0
                and len(fused) > 1
                and not (cfg.skip_rerank_when_agree and agree)
            )
            shortlist = fused[: cfg.rerank_n] if rerank else []
            shortlist_texts = [index.chunk(c).text for c in shortlist]
            t2 = time.perf_counter()
            timings["embed_query"] = (t1 - t0) * 1000
            timings["search"] = (t2 - t1) * 1000

            if not rerank:
                hits = [
                    Hit(chunk=index.chunk(cid), score=1.0 / (rank + 1))
                    for rank, cid in enumerate(fused[: cfg.top_k])
                ]

        if rerank and self.reranker is not None:
            reranker = self.reranker
            scores = run(partial(reranker.score, dense_query, shortlist_texts))
            totals = combine_scores(scores, cfg.rank_prior_weight)
            order = sorted(range(len(shortlist)), key=lambda i: (-totals[i], i))
            ranked = [shortlist[i] for i in order] + fused[cfg.rerank_n :]
            timings["rerank"] = (time.perf_counter() - t2) * 1000
            with self.read_lock():
                index = self.index.shard_for(principal)
                allowed = index.allowed_docs(
                    principal
                )  # may have changed during rerank
                hits = []
                for cid in ranked[: cfg.top_k]:
                    try:
                        chunk = index.chunk(cid)
                    except KeyError:  # deleted while the cross-encoder ran
                        continue
                    if chunk.doc_id in allowed:  # ADR-005: re-check on every hit
                        hits.append(Hit(chunk=chunk, score=1.0 / (len(hits) + 1)))
        if cfg.cache_size:
            with self._cache_lock:
                self._cache[key] = hits
                self._cache.move_to_end(key)
                while len(self._cache) > cfg.cache_size:
                    self._cache.popitem(last=False)
        return RetrievalResult(hits=hits, reranked=rerank, stage_ms=timings)
