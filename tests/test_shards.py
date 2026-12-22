import json

import pytest
from fastapi.testclient import TestClient

from docu.pipeline import DocumentRecord, HybridIndex, Principal, Retriever
from docu.serve import build_state
from docu.service import create_app
from docu.shards import ShardedIndex
from tests.test_pipeline import (
    TEXTS,
    BagEmbedder,
    chunk,
    ids,
    make_index,
)
from tests.test_service import KEY_ADMIN, KEY_T2, Bag, auth, fake_ingestor

RECORDS = {
    "pub": DocumentRecord("pub", "t1", "v1"),
    "hr": DocumentRecord("hr", "t1", "v1", frozenset({"hr"})),
    "other": DocumentRecord("other", "t2", "v1"),
}


def make_sharded(emb):
    index = ShardedIndex()
    for doc, texts in TEXTS.items():
        index.add_document(
            RECORDS[doc],
            [chunk(doc, i, t) for i, t in enumerate(texts)],
            emb.embed_documents(texts),
        )
    return index


QUERIES = [
    "thu viec toi da",
    "luong giam doc bao mat",
    "nghi phep nam",
    "tuoi nghi huu",
]
PRINCIPALS = [
    Principal("t1", frozenset()),
    Principal("t1", frozenset({"hr"})),
    Principal("t2", frozenset()),
    Principal("t3", frozenset()),
]


def test_sharded_results_equal_flat_results():
    emb = BagEmbedder()
    flat = Retriever(make_index(emb), emb, None)
    sharded = Retriever(make_sharded(emb), emb, None)
    for principal in PRINCIPALS:
        for query in QUERIES:
            assert ids(sharded.retrieve(query, principal)) == ids(
                flat.retrieve(query, principal)
            )


def test_unknown_tenant_sees_nothing_and_shards_are_separate():
    emb = BagEmbedder()
    index = make_sharded(emb)
    r = Retriever(index, emb, None).retrieve(
        "thu viec", Principal("nobody", frozenset())
    )
    assert r.hits == []
    assert len(index) == sum(len(t) for t in TEXTS.values())
    assert len(index.shard_for(Principal("t2", frozenset()))) == 1
    assert len(index.shard_for(Principal("t1", frozenset()))) == 5


def test_document_cannot_move_between_tenants_and_failed_add_registers_nothing():
    emb = BagEmbedder()
    index = make_sharded(emb)
    with pytest.raises(ValueError, match="another tenant"):
        index.add_document(
            DocumentRecord("pub", "t2", "v2"), [chunk("pub", 0, "x")], [[1.0] * 10]
        )
    with pytest.raises(ValueError):  # zero vector: the new tenant must not appear
        index.add_document(
            DocumentRecord("z", "t9", "v1"), [chunk("z", 0, "x")], [[0.0] * 10]
        )
    assert index.record("z") is None
    assert index.shard_for(Principal("t9", frozenset())) is not None


def test_remove_set_acl_and_version_follow_the_owning_shard():
    emb = BagEmbedder()
    index = make_sharded(emb)
    before = index.index_version
    index.set_acl("pub", frozenset({"hr"}))
    assert index.index_version != before
    r = Retriever(index, emb, None, None)
    assert ids(r.retrieve("thu viec toi da", Principal("t1", frozenset()))) == []
    index.remove_document("other")
    assert index.record("other") is None
    assert len(index) == 5
    index.remove_document("missing")  # no-op
    with pytest.raises(KeyError):
        index.set_acl("missing", frozenset())


def test_save_and_load_roundtrip(tmp_path):
    emb = BagEmbedder()
    index = make_sharded(emb)
    index.save(tmp_path, "bag-v1")
    loaded = ShardedIndex.load(tmp_path)
    assert loaded.embedder_id == "bag-v1" and len(loaded) == len(index)
    assert loaded.record("hr") == index.record("hr")
    flat, again = Retriever(index, emb, None), Retriever(loaded, emb, None)
    for principal in PRINCIPALS:
        assert ids(again.retrieve("luong giam doc", principal)) == ids(
            flat.retrieve("luong giam doc", principal)
        )
    assert isinstance(HybridIndex(), HybridIndex)


def test_service_with_tenant_sharding(tmp_path):
    env_vars = {
        "DOCU_API_KEYS": json.dumps(
            {
                KEY_ADMIN: {"tenant": "t1", "ingest": True},
                KEY_T2: {"tenant": "t2", "ingest": True},
            }
        ),
        "DOCU_DATA_DIR": str(tmp_path / "data"),
        "DOCU_SHARD_BY_TENANT": "1",
    }
    state = build_state(
        env_vars, Bag(), None, ingestor=fake_ingestor, embedder_id="bag-v1"
    )
    assert isinstance(state.index, ShardedIndex)
    client = TestClient(create_app(state))
    for key, body in (
        (KEY_ADMIN, b"%PDF-1 nghi phep nam"),
        (KEY_T2, b"%PDF-1 luong bao mat"),
    ):
        pdf = {"file": ("a.pdf", body, "application/pdf")}
        assert (
            client.post(
                "/v1/documents", files=pdf, params={"wait": "true"}, headers=auth(key)
            )
        ).status_code == 200
    hits = client.post(
        "/v1/search", json={"query": "nghi phep"}, headers=auth(KEY_ADMIN)
    ).json()
    assert hits["hits"] and all(h["doc_id"] for h in hits["hits"])
    own = {h["doc_id"] for h in hits["hits"]}
    other = client.post(
        "/v1/search", json={"query": "nghi phep"}, headers=auth(KEY_T2)
    ).json()
    assert own.isdisjoint({h["doc_id"] for h in other["hits"]})
    reloaded = build_state(
        env_vars, Bag(), None, ingestor=fake_ingestor, embedder_id="bag-v1"
    )
    assert len(reloaded.index) == 2
    with pytest.raises(SystemExit, match="re-ingest"):  # mode mismatch is refused
        build_state(
            {**env_vars, "DOCU_SHARD_BY_TENANT": "0"},
            Bag(),
            None,
            ingestor=fake_ingestor,
            embedder_id="bag-v1",
        )


def test_warm_reaches_every_shard_and_start_up_warms_the_index(tmp_path):
    emb = BagEmbedder()
    index = make_sharded(emb)
    assert all(s._bm25._main is None for s in index._shards.values())
    index.warm()
    assert all(s._bm25._main is not None for s in index._shards.values())

    env_vars = {
        "DOCU_API_KEYS": json.dumps({"k" * 20: {"tenant": "t1"}}),
        "DOCU_DATA_DIR": str(tmp_path / "data"),
    }
    first = build_state(env_vars, Bag(), None, embedder_id="bag-v1")
    from docu.pipeline import DocumentRecord as Record

    first.index.add_document(
        Record("d", "t1", "v1"), [chunk("d", 0, "nghi phep")], [[1.0] * 7]
    )
    assert first.persist is not None
    first.persist()
    reloaded = build_state(env_vars, Bag(), None, embedder_id="bag-v1")
    assert isinstance(reloaded.index, HybridIndex)
    assert reloaded.index._bm25._main is not None  # built at start-up, not by a query
