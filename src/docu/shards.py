"""Tenant-sharded index: one ``HybridIndex`` per tenant behind the same interface.

A query scans only its own tenant's shard, so its cost no longer grows with the other
tenants' documents (measured in ``docs/benchmarks/2026-12-21-scaling.md``, round 20).
Isolation also becomes structural: a tenant's vectors never share a matrix with
another tenant's. ACL groups are still enforced inside each shard (ADR-005).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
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

    def remove_document(self, doc_id: str) -> None:
        shard = self._shard(doc_id)
        if shard is None:
            return
        shard.remove_document(doc_id)
        del self._tenant_of[doc_id]

    def set_acl(self, doc_id: str, acl_groups: frozenset[str]) -> None:
        shard = self._shard(doc_id)
        if shard is None:
            raise KeyError(doc_id)
        shard.set_acl(doc_id, acl_groups)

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

    def save(self, directory: Path, embedder_id: str = "") -> None:
        directory.mkdir(parents=True, exist_ok=True)
        names = {}
        for tenant, shard in self._shards.items():
            names[tenant] = _dir_name(tenant)
            shard.save(directory / names[tenant], embedder_id)
        tmp = directory / (MANIFEST + ".tmp")
        tmp.write_text(
            json.dumps({"embedder": embedder_id, "shards": names}), encoding="utf-8"
        )
        tmp.replace(directory / MANIFEST)
        fsync_dir(directory)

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
