"""Lưu chỉ mục ngoài khóa ghi: không chặn truy vấn, nhất quán, gộp lần lưu, chỉ lưu shard bẩn."""

import json
import threading
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from docu.pipeline import DocumentRecord, HybridIndex, Persister, Retriever
from docu.service import ServiceState, create_app, load_api_keys
from docu.shards import ShardedIndex
from tests.test_service import KEY_A, Bag, auth, chunk, fake_ingestor

KEY_W = "writer-key-0123456789abcdef"


def _doc(index, doc_id, tenant="t1", text="thu viec", acl=frozenset()):
    index.add_document(
        DocumentRecord(doc_id, tenant, "v1", acl),
        [chunk(doc_id, 0, text)],
        Bag().embed_documents([text]),
    )


def _signature(index, tenant="t1"):
    shard = index._shards[tenant] if isinstance(index, ShardedIndex) else index
    return sorted((c.chunk_id, c.text) for c in shard.all_chunks()), {
        d: sorted(r.acl_groups) for d, r in shard._docs.items()
    }


@pytest.mark.parametrize("sharded", [False, True])
def test_reload_after_many_changes(tmp_path, sharded):
    index = ShardedIndex() if sharded else HybridIndex()
    saver = Persister(index, tmp_path, "e1")
    for i in range(12):
        _doc(index, f"d{i}", text=f"nghi phep {i}")
        saver.prepare()()
        if i % 3 == 2:
            index.remove_document(f"d{i - 1}")
            saver.prepare()()
        if i % 4 == 3:
            index.set_acl(f"d{i}", frozenset({"hr"}))
            saver.prepare()()
    _doc(index, "d0", text="ban moi")  # re-ingest replaces the old rows
    saver.prepare()()
    loaded = (ShardedIndex if sharded else HybridIndex).load(tmp_path)
    assert _signature(loaded) == _signature(index)
    assert len(loaded) == len(index)
    assert loaded.index_version == index.index_version


def test_snapshot_is_consistent_despite_later_mutation(tmp_path):
    """Một bản chụp phản ánh đúng thời điểm chụp, kể cả khi sau đó thêm/xóa/nén."""
    index = HybridIndex()
    index.compact_min_rows = 0
    for i in range(5):
        _doc(index, f"d{i}", text=f"van ban {i}")
    expected = _signature(index)
    write = index.snapshot("e")
    index.remove_document("d1")  # triggers compaction in place of the old buffer
    index.remove_document("d3")
    _doc(index, "late", text="muon")
    write(tmp_path)
    loaded = HybridIndex.load(tmp_path)
    assert _signature(loaded) == expected
    v = Bag().embed_documents(["van ban 4"])[0]
    assert np.allclose(
        np.asarray(loaded._buffer)[: len(loaded)][-1], np.asarray(v) / np.linalg.norm(v)
    )


def test_coalescing_and_failure_retry(tmp_path):
    index = HybridIndex()
    saver = Persister(index, tmp_path, "e")
    writes = []
    real = index.snapshot

    def counting(embedder_id=""):
        job = real(embedder_id)

        def run(directory):
            writes.append(1)
            job(directory)

        return run

    index.snapshot = counting
    flushes = []
    for i in range(5):
        _doc(index, f"d{i}")
        flushes.append(saver.prepare())
    flushes[-1]()  # newest snapshot covers all earlier changes
    for f in flushes[:-1]:
        f()
    assert len(writes) == 1
    assert len(HybridIndex.load(tmp_path)) == 5

    _doc(index, "x")
    saver.prepare()()
    assert len(HybridIndex.load(tmp_path)) == 6


def test_failed_write_raises_and_is_retried(tmp_path):
    index = HybridIndex()
    saver = Persister(index, tmp_path, "e")
    _doc(index, "a")
    flush = saver.prepare()
    real_replace = type(tmp_path).replace
    calls = {"n": 0}

    def flaky(self, target):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("disk full")
        return real_replace(self, target)

    type(tmp_path).replace = flaky
    try:
        with pytest.raises(OSError):
            flush()
    finally:
        type(tmp_path).replace = real_replace
    saver.prepare()()  # next save retries the unsaved change
    assert len(HybridIndex.load(tmp_path)) == 1


def test_sharded_saves_only_dirty_shards(tmp_path):
    index = ShardedIndex()
    saver = Persister(index, tmp_path, "e")
    _doc(index, "a", "t1")
    _doc(index, "b", "t2")
    saver.prepare()()
    written = []
    for tenant, shard in index._shards.items():
        real = shard.snapshot

        def spy(e="", real=real, tenant=tenant):
            job = real(e)

            def run(directory):
                written.append(tenant)
                job(directory)

            return run

        shard.snapshot = spy
    saver.prepare()()
    assert written == []  # nothing changed
    _doc(index, "c", "t2")
    saver.prepare()()
    assert written == ["t2"]
    assert len(ShardedIndex.load(tmp_path)) == 3


def test_search_not_blocked_while_saving(tmp_path):
    index = HybridIndex()
    _doc(index, "pub", text="thu viec toi da 60 ngay")
    emb = Bag()
    started, release = threading.Event(), threading.Event()

    def slow_snapshot(embedder_id=""):
        real = HybridIndex.snapshot(index, embedder_id)

        def run(directory):
            started.set()
            assert release.wait(10)
            real(directory)

        return run

    index.snapshot = slow_snapshot
    saver = Persister(index, tmp_path, "e")
    state = ServiceState(
        index=index,
        retriever=Retriever(index, emb, None),
        api_keys=load_api_keys(
            json.dumps(
                {KEY_A: {"tenant": "t1"}, KEY_W: {"tenant": "t1", "ingest": True}}
            )
        ),
        ingestor=fake_ingestor,
        persist=saver.save_now,
        snapshot=saver.prepare,
    )
    client = TestClient(create_app(state))
    pdf = {"file": ("a.pdf", b"%PDF-1 nghi phep nam", "application/pdf")}
    result = {}
    t = threading.Thread(
        target=lambda: result.update(
            r=client.post(
                "/v1/documents", files=pdf, params={"wait": "true"}, headers=auth(KEY_W)
            )
        )
    )
    t.start()
    assert started.wait(10)  # the slow write is in flight, outside the lock
    t0 = time.perf_counter()
    r = client.post("/v1/search", json={"query": "thu viec"}, headers=auth(KEY_A))
    assert r.status_code == 200 and time.perf_counter() - t0 < 2
    # mutation requests wait for their own save but a search still does not
    assert t.is_alive()
    release.set()
    t.join(10)
    assert result["r"].status_code == 200
    index.snapshot = HybridIndex.snapshot.__get__(index)
    assert len(HybridIndex.load(tmp_path)) == 2


def test_legacy_persist_without_snapshot_runs_under_read_lock(tmp_path):
    index = HybridIndex()
    seen = []
    state = ServiceState(
        index=index,
        retriever=Retriever(index, Bag(), None),
        api_keys=load_api_keys(json.dumps({KEY_W: {"tenant": "t1", "ingest": True}})),
        ingestor=fake_ingestor,
        persist=lambda: seen.append(len(index)),
    )
    client = TestClient(create_app(state))
    pdf = {"file": ("a.pdf", b"%PDF-1 x", "application/pdf")}
    r = client.post(
        "/v1/documents", files=pdf, params={"wait": "true"}, headers=auth(KEY_W)
    )
    assert r.status_code == 200 and seen == [1]
