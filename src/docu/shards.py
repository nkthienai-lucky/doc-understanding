"""Tenant-sharded index: one ``HybridIndex`` per tenant behind the same interface.

A query scans only its own tenant's shard, so its cost no longer grows with the other
tenants' documents (measured in ``docs/benchmarks/2026-12-21-scaling.md``, round 20).
Isolation also becomes structural: a tenant's vectors never share a matrix with
another tenant's. ACL groups are still enforced inside each shard (ADR-005).
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np
import numpy.typing as npt

from .chunking import Chunk
from .pipeline import DocumentRecord, HybridIndex, Principal, fsync_dir

MANIFEST = "shards.json"


def _dir_name(tenant: str) -> str:
    return "tenant-" + hashlib.sha256(tenant.encode()).hexdigest()[:16]


class ShardedIndex:
    def __init__(self, vector_dtype: str = "float32") -> None:
        self.vector_dtype = vector_dtype
        self._shards: dict[str, HybridIndex] = {}
        self._tenant_of: dict[str, str] = {}  # doc_id -> tenant
        self._empty = (
            HybridIndex()
        )  # served to tenants without documents; never written
        self.embedder_id = ""
        # Tenants whose shard changed since it was last written; only these are rewritten.
        self._dirty: set[str] = set()
        self._dirty_lock = threading.Lock()

    def _mark(self, tenant: str) -> None:
        with self._dirty_lock:
            self._dirty.add(tenant)

    # -- routing ---------------------------------------------------------------

    def shard_for(self, principal: Principal) -> HybridIndex:
        return self._shards.get(principal.tenant, self._empty)

    def _shard(self, doc_id: str) -> HybridIndex | None:
        tenant = self._tenant_of.get(doc_id)
        return None if tenant is None else self._shards[tenant]

    # -- HybridIndex surface used by the service -------------------------------

    def add_document(
        self,
        record: DocumentRecord,
        chunks: Sequence[Chunk],
        vectors: Sequence[Sequence[float] | npt.NDArray[np.float32]],
    ) -> None:
        owner = self._tenant_of.get(record.doc_id)
        if owner is not None and owner != record.tenant:
            raise ValueError("document id belongs to another tenant")
        shard = self._shards.get(record.tenant)
        if shard is None:
            shard = HybridIndex(self.vector_dtype)
            shard.embedder_id = self.embedder_id
        shard.add_document(record, chunks, vectors)  # may raise: register only after
        self._shards[record.tenant] = shard
        self._tenant_of[record.doc_id] = record.tenant
        self._mark(record.tenant)

    def remove_document(self, doc_id: str) -> None:
        shard = self._shard(doc_id)
        if shard is None:
            return
        shard.remove_document(doc_id)
        self._mark(self._tenant_of.pop(doc_id))

    def set_acl(self, doc_id: str, acl_groups: frozenset[str]) -> None:
        shard = self._shard(doc_id)
        if shard is None:
            raise KeyError(doc_id)
        shard.set_acl(doc_id, acl_groups)
        self._mark(self._tenant_of[doc_id])

    def record(self, doc_id: str) -> DocumentRecord | None:
        shard = self._shard(doc_id)
        return None if shard is None else shard.record(doc_id)

    def all_chunks(self) -> list[Chunk]:
        return [c for s in self._shards.values() for c in s.all_chunks()]

    def __len__(self) -> int:
        return sum(len(s) for s in self._shards.values())

    @property
    def index_version(self) -> str:
        parts = sorted(f"{t}:{s.index_version}" for t, s in self._shards.items())
        return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]

    def warm(self) -> None:
        for shard in self._shards.values():
            shard.warm()

    # -- persistence -----------------------------------------------------------

    def snapshot(
        self, embedder_id: str = "", full: bool = False
    ) -> Callable[[Path], None]:
        """Capture the dirty shards (all with ``full``); the writer does the I/O.

        A shard stays dirty until a write that saw its latest state succeeds, so a
        failed or coalesced-away save never loses a change.
        """
        with self._dirty_lock:
            todo = set(self._shards) if full else set(self._dirty) & set(self._shards)
        names = {tenant: _dir_name(tenant) for tenant in self._shards}
        jobs = [
            (
                tenant,
                self._shards[tenant]._mutations,
                self._shards[tenant].snapshot(embedder_id),
            )
            for tenant in sorted(todo)
        ]

        def write(directory: Path) -> None:
            directory.mkdir(parents=True, exist_ok=True)
            for tenant, mutations, job in jobs:
                job(directory / names[tenant])
                with self._dirty_lock:
                    if self._shards[tenant]._mutations == mutations:
                        self._dirty.discard(tenant)
            tmp = directory / (MANIFEST + ".tmp")
            tmp.write_text(
                json.dumps({"embedder": embedder_id, "shards": names}),
                encoding="utf-8",
            )
            tmp.replace(directory / MANIFEST)
            fsync_dir(directory)

        return write

    def save(self, directory: Path, embedder_id: str = "") -> None:
        self.snapshot(embedder_id, full=True)(directory)

    @classmethod
    def load(cls, directory: Path, vector_dtype: str = "float32") -> ShardedIndex:
        manifest = json.loads((directory / MANIFEST).read_text(encoding="utf-8"))
        index = cls(vector_dtype)
        index.embedder_id = str(manifest.get("embedder", ""))
        for tenant, name in manifest["shards"].items():
            shard = HybridIndex.load(directory / name, vector_dtype)
            index._shards[tenant] = shard
            for chunk in shard.all_chunks():
                index._tenant_of[chunk.doc_id] = tenant
        return index

    @staticmethod
    def exists(directory: Path) -> bool:
        return (directory / MANIFEST).is_file()
