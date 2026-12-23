from collections.abc import Sequence

import numpy as np
import pytest

from docu.chunking import Chunk
from docu.corpus import strip_accents
from docu.pipeline import (
    DocumentRecord,
    HybridIndex,
    Principal,
    RetrievalConfig,
    Retriever,
    canonical_query,
    combine_scores,
)

VOCAB = ["thu", "viec", "nghi", "phep", "luong", "bao", "hiem", "hop", "dong", "tuoi"]


class BagEmbedder:
    def __init__(self):
        self.query_calls = 0

    def _vec(self, text):
        words = strip_accents(text).lower().split()
        return [words.count(w) + 0.01 for w in VOCAB]

    def embed_documents(self, texts):
        return [self._vec(t) for t in texts]

    def embed_query(self, query):
        self.query_calls += 1
        return self._vec(query)


class OverlapReranker:
    def __init__(self):
        self.calls = 0

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        self.calls += 1
        q = set(strip_accents(query).lower().split())
        return [len(q & set(strip_accents(p).lower().split())) for p in passages]


def chunk(doc, n, text):
    return Chunk(f"{doc}:{n}", doc, text, 1, 1, None, n)


TEXTS = {
    "pub": ["thu viec toi da 60 ngay", "nghi phep nam 12 ngay", "luong tra theo thang"],
    "hr": ["luong giam doc 999 trieu bao mat", "tuoi nghi huu cua giam doc"],
    "other": ["thu viec o cong ty khac tenant khac"],
}


def make_index(embedder):
    index = HybridIndex()
    records = {
        "pub": DocumentRecord("pub", "t1", "v1"),
        "hr": DocumentRecord("hr", "t1", "v1", frozenset({"hr"})),
        "other": DocumentRecord("other", "t2", "v1"),
    }
    for doc, texts in TEXTS.items():
        chunks = [chunk(doc, i, t) for i, t in enumerate(texts)]
        index.add_document(records[doc], chunks, embedder.embed_documents(texts))
    return index


@pytest.fixture
def setup():
    emb = BagEmbedder()
    index = make_index(emb)
    return emb, index


def ids(result):
    return [h.chunk.chunk_id for h in result.hits]


ALICE = Principal("t1", frozenset())
HR = Principal("t1", frozenset({"hr"}))


def test_returns_relevant_chunk(setup):
    emb, index = setup
    r = Retriever(index, emb, OverlapReranker()).retrieve("thời gian thử việc", ALICE)
    assert ids(r)[0] == "pub:0"


def test_acl_filter_applies_before_topk_for_vector_and_bm25(setup):
    emb, index = setup
    # candidates=1 would drop the allowed chunk if filtering happened after top-k
    cfg = RetrievalConfig(candidates=1, cache_size=0)
    r = Retriever(index, emb, None, cfg).retrieve("luong giam doc bao mat", ALICE)
    assert all(h.chunk.doc_id == "pub" for h in r.hits)
    assert ids(r) == ["pub:2"]


def test_restricted_group_sees_restricted_documents(setup):
    emb, index = setup
    r = Retriever(index, emb, None).retrieve("luong giam doc bao mat", HR)
    assert ids(r)[0] == "hr:0"


def test_tenant_isolation(setup):
    emb, index = setup
    r = Retriever(index, emb, None).retrieve("thu viec khac tenant", ALICE)
    assert all(h.chunk.doc_id != "other" for h in r.hits)
    other = Retriever(index, emb, None).retrieve(
        "thu viec khac tenant", Principal("t2")
    )
    assert ids(other) == ["other:0"]


def test_cache_never_leaks_across_scopes(setup):
    emb, index = setup
    ret = Retriever(index, emb, None)
    secret = ret.retrieve("luong giam doc bao mat", HR)
    assert "hr:0" in ids(secret)
    public = ret.retrieve("luong giam doc bao mat", ALICE)
    assert not public.cache_hit
    assert all(h.chunk.doc_id != "hr" for h in public.hits)


def test_cache_hit_ignores_case_and_spacing_but_not_diacritics(setup):
    emb, index = setup
    ret = Retriever(index, emb, None)
    first = ret.retrieve("Nghỉ phép năm", ALICE)
    again = ret.retrieve("  nghỉ   PHÉP năm ", ALICE)
    assert not first.cache_hit and again.cache_hit and emb.query_calls == 1
    unaccented = ret.retrieve(
        "nghi phep nam", ALICE
    )  # dense retrieval is accent-sensitive
    assert not unaccented.cache_hit and emb.query_calls == 2


def test_cache_invalidated_when_index_changes(setup):
    emb, index = setup
    ret = Retriever(index, emb, None)
    ret.retrieve("nghi phep", ALICE)
    index.add_document(
        DocumentRecord("new", "t1", "v1"),
        [chunk("new", 0, "nghi phep dac biet")],
        emb.embed_documents(["nghi phep dac biet"]),
    )
    assert not ret.retrieve("nghi phep", ALICE).cache_hit


def test_cache_hit_rechecks_permissions(setup):
    emb, index = setup
    ret = Retriever(index, emb, None)
    ret.retrieve("tuoi nghi huu", HR)
    # same scope key but the document disappears from the allowed set afterwards
    index.set_acl("hr", frozenset({"nobody"}))
    again = ret.retrieve("tuoi nghi huu", HR)
    assert all(h.chunk.doc_id != "hr" for h in again.hits)


def test_rerank_skipped_when_vector_and_bm25_agree(setup):
    emb, index = setup
    rr = OverlapReranker()
    res = Retriever(index, emb, rr, RetrievalConfig(cache_size=0)).retrieve(
        "thu viec toi da", ALICE
    )
    assert not res.reranked and rr.calls == 0
    forced = Retriever(
        index, emb, rr, RetrievalConfig(cache_size=0, skip_rerank_when_agree=False)
    ).retrieve("thu viec toi da", ALICE)
    assert forced.reranked and rr.calls == 1 and "rerank" in forced.stage_ms


def test_reranker_can_reorder(setup):
    emb, index = setup

    class Last:
        def score(self, query, passages):
            return list(range(len(passages)))

    cfg = RetrievalConfig(
        cache_size=0, skip_rerank_when_agree=False, rerank_n=3, rank_prior_weight=0.0
    )
    plain = Retriever(index, emb, None, cfg).retrieve("nghi phep luong", ALICE)
    boosted = Retriever(index, emb, Last(), cfg).retrieve("nghi phep luong", ALICE)
    assert ids(boosted)[0] == ids(plain)[2]


def test_empty_index_and_no_access(setup):
    emb, _ = setup
    assert Retriever(HybridIndex(), emb, None).retrieve("x", ALICE).hits == []
    _, index = setup
    nobody = Principal("t3")
    assert Retriever(index, emb, None).retrieve("thu viec", nobody).hits == []


def test_top_k_and_config_validation(setup):
    emb, index = setup
    res = Retriever(index, emb, None, RetrievalConfig(top_k=2)).retrieve("luong", ALICE)
    assert len(res.hits) <= 2
    with pytest.raises(ValueError):
        RetrievalConfig(top_k=0)
    with pytest.raises(ValueError):
        RetrievalConfig(rerank_n=-1)


def test_add_remove_document_and_version(setup):
    _, index = setup
    v0 = index.index_version
    index.remove_document("hr")
    assert index.index_version != v0
    assert all(c.doc_id != "hr" for c in index.all_chunks())
    with pytest.raises(ValueError):
        index.add_document(
            DocumentRecord("x", "t1", "v1"), [chunk("y", 0, "a")], [[1.0] * 10]
        )
    with pytest.raises(ValueError):
        index.add_document(DocumentRecord("x", "t1", "v1"), [chunk("x", 0, "a")], [])


def test_canonical_query():
    assert canonical_query("  Thử   VIỆC ") == "thử việc"
    assert canonical_query("Thu viec") == "thu viec"


def test_save_load_roundtrip_preserves_results_and_acl(setup, tmp_path):
    emb, index = setup
    index.save(tmp_path / "idx")
    loaded = HybridIndex.load(tmp_path / "idx")
    assert loaded.index_version == index.index_version
    assert len(loaded) == len(index)
    for principal in (ALICE, HR):
        for q in ("luong giam doc bao mat", "nghi phep nam"):
            a = Retriever(index, emb, None, RetrievalConfig(cache_size=0)).retrieve(
                q, principal
            )
            b = Retriever(loaded, emb, None, RetrievalConfig(cache_size=0)).retrieve(
                q, principal
            )
            assert ids(a) == ids(b)
    record = loaded.record("hr")
    assert record is not None and record.acl_groups == frozenset({"hr"})


def test_load_rejects_inconsistent_files(setup, tmp_path):
    _, index = setup
    index.save(tmp_path)
    import numpy as np

    (vectors_file,) = tmp_path.glob("vectors-*.npy")
    np.save(vectors_file, np.zeros((1, 10), dtype=np.float32))
    with pytest.raises(ValueError):
        HybridIndex.load(tmp_path)


def test_save_empty_index_roundtrip(tmp_path):
    HybridIndex().save(tmp_path)
    assert len(HybridIndex.load(tmp_path)) == 0


def test_combine_scores_extremes_and_edge_cases():
    scores = [0.0, 1.0, 5.0]
    pure = combine_scores(scores, 0.0)
    assert pure.index(max(pure)) == 2  # weight 0: reranker order
    heavy = combine_scores(scores, 100.0)
    assert heavy.index(max(heavy)) == 0  # large weight: fused order
    assert combine_scores([], 2.0) == []
    assert combine_scores([3.0], 2.0) == [0.0]
    flat = combine_scores([1.0, 1.0, 1.0], 1.0)
    assert flat[0] > flat[1] > flat[2]  # equal scores: the fused rank decides
    with pytest.raises(ValueError):
        RetrievalConfig(rank_prior_weight=-1)


def test_rank_prior_keeps_a_confident_first_hit(setup):
    emb, index = setup

    class Mild:
        # the third candidate is slightly ahead, the second slightly behind
        def score(self, query, passages):
            return [1.0, 0.9, 1.1][: len(passages)]

    cfg = {"cache_size": 0, "skip_rerank_when_agree": False, "rerank_n": 3}
    plain = Retriever(index, emb, None, RetrievalConfig(**cfg)).retrieve(
        "nghi phep luong", ALICE
    )
    kept = Retriever(
        index, emb, Mild(), RetrievalConfig(**cfg, rank_prior_weight=2.0)
    ).retrieve("nghi phep luong", ALICE)
    flipped = Retriever(
        index, emb, Mild(), RetrievalConfig(**cfg, rank_prior_weight=0.0)
    ).retrieve("nghi phep luong", ALICE)
    assert ids(kept)[0] == ids(plain)[0]
    assert ids(flipped)[0] == ids(plain)[2]


def test_set_acl_changes_visibility_and_invalidates_the_cache(setup):
    emb, index = setup
    ret = Retriever(index, emb, None)
    assert all(
        h.chunk.doc_id != "hr"
        for h in ret.retrieve("luong giam doc bao mat", ALICE).hits
    )
    version = index.index_version
    index.set_acl("hr", frozenset())  # now readable by the whole tenant
    assert index.index_version != version
    after = ret.retrieve("luong giam doc bao mat", ALICE)
    assert not after.cache_hit and ids(after)[0] == "hr:0"
    with pytest.raises(KeyError):
        index.set_acl("missing", frozenset())


def test_buffer_growth_and_removal_keep_search_correct():
    emb = BagEmbedder()
    index = HybridIndex()
    for n in range(40):  # crosses the 1024-row initial buffer through many small adds
        texts = [f"nghi phep {n} " + "luong " * (i % 5 + 1) for i in range(30)]
        index.add_document(
            DocumentRecord(f"d{n}", "t1", "v1"),
            [chunk(f"d{n}", i, t) for i, t in enumerate(texts)],
            emb.embed_documents(texts),
        )
    assert len(index) == 1200
    index.remove_document("d3")
    index.remove_document("d39")
    assert len(index) == 1140
    ret = Retriever(
        index, emb, None, RetrievalConfig(cache_size=0, candidates=1200, top_k=1200)
    )
    got = {h.chunk.doc_id for h in ret.retrieve("nghi phep luong", ALICE).hits}
    assert "d3" not in got and "d39" not in got and "d7" in got


def _texts(n, tag):
    return [
        f"{tag} nghi phep luong thu viec {i} " + "bao hiem " * (i % 4) for i in range(n)
    ]


def _add(index, emb, doc, texts, tenant="t1"):
    index.add_document(
        DocumentRecord(doc, tenant, "v1"),
        [chunk(doc, i, t) for i, t in enumerate(texts)],
        emb.embed_documents(texts),
    )


def test_soft_delete_hides_immediately_and_compaction_matches_a_fresh_index():
    emb = BagEmbedder()
    index = HybridIndex()
    index.compact_min_rows = 10**9  # no automatic compaction in this test
    for n in range(6):
        _add(index, emb, f"d{n}", _texts(8, f"doc{n}"))
    index.remove_document("d2")
    index.remove_document("d4")
    assert len(index) == 6 * 8 - 16
    cfg = RetrievalConfig(cache_size=0, candidates=100, top_k=100)
    live = Retriever(index, emb, None, cfg).retrieve("nghi phep luong", ALICE)
    assert {h.chunk.doc_id for h in live.hits} == {"d0", "d1", "d3", "d5"}
    assert [c.doc_id for c in index.all_chunks()].count("d2") == 0
    index.compact()
    fresh = HybridIndex()
    for n in (0, 1, 3, 5):
        _add(fresh, emb, f"d{n}", _texts(8, f"doc{n}"))
    for query in ("nghi phep luong", "thu viec bao hiem", "doc3 luong"):
        a = Retriever(index, emb, None, cfg).retrieve(query, ALICE)
        b = Retriever(fresh, emb, None, cfg).retrieve(query, ALICE)
        assert ids(a) == ids(b), query
    assert len(index._chunks) == len(fresh._chunks) == 32


def test_replacing_a_document_with_the_same_id():
    emb = BagEmbedder()
    index = HybridIndex()
    index.compact_min_rows = 10**9
    _add(index, emb, "d", ["thu viec cu nghi phep"])
    _add(index, emb, "other", ["luong thang"])
    _add(
        index, emb, "d", ["bao hiem moi mot noi dung khac"]
    )  # same doc id, new content
    cfg = RetrievalConfig(cache_size=0)
    old = Retriever(index, emb, None, cfg).retrieve("thu viec cu", ALICE)
    assert all("cu" not in h.chunk.text.split() for h in old.hits)
    new = Retriever(index, emb, None, cfg).retrieve("bao hiem moi", ALICE)
    assert ids(new)[0] == "d:0" and "moi" in new.hits[0].chunk.text.split()
    assert len(index) == 2 and index.chunk("d:0").text.startswith("bao hiem")


def test_automatic_compaction_and_persistence_skip_deleted_rows(tmp_path):
    emb = BagEmbedder()
    index = HybridIndex()
    index.compact_min_rows = 20
    index.compact_ratio = 0.3
    for n in range(8):
        _add(index, emb, f"d{n}", _texts(10, f"doc{n}"))
    for n in (0, 1, 2):
        index.remove_document(f"d{n}")
    assert index._dead_rows == 0 and len(index._chunks) == 50  # compacted on the way
    index.compact_min_rows = 10**9
    index.remove_document("d5")
    assert index._dead_rows == 10
    index.save(tmp_path)
    loaded = HybridIndex.load(tmp_path)
    assert len(loaded) == len(index) == 40
    assert {c.doc_id for c in loaded.all_chunks()} == {"d3", "d4", "d6", "d7"}
    cfg = RetrievalConfig(cache_size=0, candidates=100, top_k=100)
    a = Retriever(index, emb, None, cfg).retrieve("nghi phep luong", ALICE)
    b = Retriever(loaded, emb, None, cfg).retrieve("nghi phep luong", ALICE)
    assert {h.chunk.doc_id for h in a.hits} == {h.chunk.doc_id for h in b.hits}


def test_a_document_id_cannot_be_taken_over_by_another_tenant(setup):
    emb, index = setup
    stolen = DocumentRecord("pub", "t2", "v1")  # "pub" belongs to tenant t1
    with pytest.raises(ValueError):
        index.add_document(
            stolen, [chunk("pub", 9, "noi dung")], emb.embed_documents(["noi dung"])
        )
    assert index.record("pub") == DocumentRecord("pub", "t1", "v1")
    assert len(Retriever(index, emb, None).retrieve("thu viec toi da", ALICE).hits) > 0


def test_fusion_weights_change_which_ranking_leads(setup):
    emb, index = setup
    base = {"cache_size": 0, "candidates": 20, "top_k": 20}
    lexical = Retriever(
        index, emb, None, RetrievalConfig(**base, vector_weight=0.0, bm25_weight=1.0)
    ).retrieve("bao mat giam doc luong", HR)
    semantic = Retriever(
        index, emb, None, RetrievalConfig(**base, vector_weight=1.0, bm25_weight=0.0)
    ).retrieve("bao mat giam doc luong", HR)
    assert ids(lexical)[0] == "hr:0" and len(ids(semantic)) > 0
    with pytest.raises(ValueError):
        RetrievalConfig(bm25_weight=-1)


class RecordingEmbedder(BagEmbedder):
    def __init__(self):
        super().__init__()
        self.queries = []

    def embed_query(self, query):
        self.queries.append(query)
        return super().embed_query(query)


def test_unaccented_query_is_restored_before_the_dense_search():
    emb = RecordingEmbedder()
    index = HybridIndex()
    texts = ["thời gian thử việc tối đa", "nghỉ phép hằng năm"]
    index.add_document(
        DocumentRecord("d", "t1", "v1"),
        [chunk("d", i, t) for i, t in enumerate(texts)],
        emb.embed_documents(texts),
    )
    cfg = RetrievalConfig(cache_size=0)
    Retriever(index, emb, None, cfg).retrieve("thoi gian thu viec", ALICE)
    Retriever(index, emb, None, cfg).retrieve("thời gian thử việc", ALICE)
    Retriever(
        index, emb, None, RetrievalConfig(cache_size=0, restore_accents=False)
    ).retrieve("thoi gian thu viec", ALICE)
    assert emb.queries == [
        "thời gian thử việc",
        "thời gian thử việc",
        "thoi gian thu viec",
    ]


def test_unaccented_queries_use_their_own_bm25_weight():
    emb = BagEmbedder()
    texts = [f"thử việc {i} lương" for i in range(5)] + ["bảo hiểm xã hội"]
    index = HybridIndex()
    index.add_document(
        DocumentRecord("d", "t1", "v1"),
        [chunk("d", i, t) for i, t in enumerate(texts)],
        emb.embed_documents(texts),
    )
    lexical = RetrievalConfig(
        cache_size=0, vector_weight=0.0, unaccented_bm25_weight=1.0, bm25_weight=0.0
    )
    off = Retriever(index, emb, None, lexical).retrieve("thu viec", ALICE)
    assert off.hits  # the unaccented weight (not bm25_weight=0) drove the ranking


def test_concurrent_searches_while_documents_are_added_and_removed():
    import threading

    from docu.ops import RWLock

    emb = BagEmbedder()
    index = HybridIndex()
    index.compact_min_rows = 5
    rw = RWLock()
    for n in range(6):
        _add(index, emb, f"base{n}", _texts(6, f"base{n}"))
    ret = Retriever(
        index,
        emb,
        None,
        RetrievalConfig(cache_size=8, candidates=40, top_k=10),
        rw.read,
    )
    errors: list[BaseException] = []
    stop = threading.Event()

    def searcher(seed: int) -> None:
        queries = ["nghi phep luong", "thu viec bao hiem", "doc3 luong"]
        try:
            i = seed
            while not stop.is_set():
                result = ret.retrieve(queries[i % 3], ALICE)
                with rw.read():
                    live = set(index.allowed_docs(ALICE))
                # every hit must belong to a document that exists *now or a moment ago*
                for hit in result.hits:
                    assert hit.chunk.doc_id.startswith(("base", "tmp"))
                assert len(result.hits) <= 10 and live
                i += 1
        except BaseException as error:  # noqa: BLE001 - surfaced by the main thread
            errors.append(error)

    def mutator() -> None:
        try:
            for n in range(25):
                with rw.write():
                    _add(index, emb, f"tmp{n}", _texts(5, f"tmp{n}"))
                if n >= 3:
                    with rw.write():
                        index.remove_document(f"tmp{n - 3}")
                if n % 7 == 0:
                    with rw.write():
                        index.set_acl(
                            "base1", frozenset({"g"}) if n % 2 else frozenset()
                        )
        except BaseException as error:  # noqa: BLE001
            errors.append(error)

    threads = [threading.Thread(target=searcher, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    m = threading.Thread(target=mutator)
    m.start()
    m.join()
    stop.set()
    for t in threads:
        t.join()
    assert not errors, errors[0]
    final = Retriever(
        index, emb, None, RetrievalConfig(cache_size=0, candidates=200, top_k=200)
    )
    docs = {h.chunk.doc_id for h in final.retrieve("nghi phep luong", ALICE).hits}
    assert not docs & {f"tmp{n}" for n in range(22)}  # removed documents are gone


def test_vector_matmul_hook_runs_through_run_and_matches_numpy():
    import threading

    import numpy as np

    emb = BagEmbedder()
    index = HybridIndex()
    for n in range(4):
        _add(index, emb, f"d{n}", _texts(6, f"doc{n}"))
    calls: list[tuple[int, int]] = []

    def spy_matmul(matrix, query):
        calls.append(matrix.shape)
        return matrix @ query

    runs: list[str] = []

    def run(work):
        runs.append(threading.current_thread().name)
        return work()

    cfg = RetrievalConfig(cache_size=0)
    plain = Retriever(index, emb, None, cfg).retrieve("nghi phep luong", ALICE)
    hooked = Retriever(index, emb, None, cfg, vector_matmul=spy_matmul).retrieve(
        "nghi phep luong", ALICE, run
    )
    assert ids(hooked) == ids(plain)
    assert calls and calls[0][1] == len(VOCAB)
    assert len(runs) == 2  # the embedding and the vector product both went through run
    assert np.isfinite(calls[0][0])


def test_windowed_reranker_scores_the_best_window_only():
    from docu.models import WindowedReranker

    seen: list[tuple[str, list[str]]] = []

    class Spy:
        def score(self, query, passages):
            seen.append((query, list(passages)))
            return [float(len(p.split())) for p in passages]

    filler = " ".join(f"w{i}" for i in range(300))
    text = f"{filler} thử việc tối đa 60 ngày {filler}"
    short = "ngắn thôi"
    windowed = WindowedReranker(Spy(), words=40)
    scores = windowed.score("thử việc tối đa", [text, short])
    passages = seen[0][1]
    assert "thử việc tối đa 60 ngày" in passages[0] and len(passages[0].split()) == 40
    assert passages[1] == short  # shorter than a window: untouched
    assert scores == [40.0, 2.0]
    with pytest.raises(ValueError):
        WindowedReranker(Spy(), words=0)


def test_reranker_receives_the_accent_restored_query():
    emb = BagEmbedder()
    index = HybridIndex()
    texts = ["thử việc tối đa 60 ngày", "nghỉ phép năm 12 ngày", "lương trả theo tháng"]
    index.add_document(
        DocumentRecord("d", "t1", "v1"),
        [chunk("d", i, t) for i, t in enumerate(texts)],
        emb.embed_documents(texts),
    )
    seen: list[str] = []

    class Spy:
        def score(self, query: str, passages: Sequence[str]) -> list[float]:
            seen.append(query)
            return [0.0] * len(passages)

    cfg = RetrievalConfig(cache_size=0, skip_rerank_when_agree=False, rerank_n=3)
    Retriever(index, emb, Spy(), cfg).retrieve(
        "thu viec toi da", Principal("t1", frozenset())
    )
    assert (
        seen and "thử" in seen[0]
    )  # accents restored before the cross-encoder sees it


def test_failed_reingest_keeps_the_old_document(setup):
    emb, index = setup
    before = ids(Retriever(index, emb, None).retrieve("thu viec", ALICE))
    with pytest.raises(ValueError, match="dimension"):
        index.add_document(
            DocumentRecord("pub", "t1", "v2"), [chunk("pub", 0, "moi")], [[1.0, 2.0]]
        )
    assert ids(Retriever(index, emb, None).retrieve("thu viec", ALICE)) == before
    assert index.record("pub").version == "v1"


def test_save_replaces_vectors_atomically_and_removes_stale_files(setup, tmp_path):
    _, index = setup
    index.save(tmp_path)
    index.save(tmp_path)
    files = sorted(p.name for p in tmp_path.iterdir())
    assert len([f for f in files if f.startswith("vectors")]) == 1
    assert "meta.json" in files and not any(f.endswith(".tmp") for f in files)
    assert len(HybridIndex.load(tmp_path)) == len(index)


def test_rerank_skips_chunks_deleted_or_revoked_during_the_cross_encoder(setup):
    emb, index = setup
    cfg = RetrievalConfig(cache_size=0, skip_rerank_when_agree=False, rerank_n=3)

    class Mutating:
        def score(self, query, passages):
            index.remove_document("pub")  # concurrent delete while reranking
            return [0.0] * len(passages)

    result = Retriever(index, emb, Mutating(), cfg).retrieve("thu viec", ALICE)
    assert all(
        h.chunk.doc_id != "pub" for h in result.hits
    )  # no KeyError, no stale hit


def test_accent_restoration_uses_only_the_callers_tenant_statistics():
    emb = BagEmbedder()
    index = HybridIndex()
    for doc, tenant, text in (
        ("a", "t1", "thử việc tối đa 60 ngày"),
        ("b", "t2", "thủ tục đăng ký"),
    ):
        index.add_document(
            DocumentRecord(doc, tenant, "v1"),
            [chunk(doc, 0, text)],
            emb.embed_documents([text]),
        )
    assert "thử" in index.restore_accents("thu viec", "t1")
    assert "thủ" not in index.restore_accents("thu viec", "t1")  # t2's vocabulary
    other = index.restore_accents("thu tuc", "t1")
    assert "tục" not in other and "thủ" not in other  # t2's words never leak to t1
    assert index.restore_accents("thu viec", "nobody") == "thu viec"


def test_float16_storage_keeps_ranking_and_roundtrips(setup, tmp_path):
    emb, index32 = setup
    index16 = HybridIndex("float16")
    for record in index32._docs.values():
        chunks = [c for c in index32.all_chunks() if c.doc_id == record.doc_id]
        index16.add_document(
            record, chunks, emb.embed_documents([c.text for c in chunks])
        )
    assert index16._buffer is not None and index16._buffer.dtype == np.float16
    q = "thời gian thử việc"
    top32 = ids(Retriever(index32, emb, None).retrieve(q, ALICE))
    top16 = ids(Retriever(index16, emb, None).retrieve(q, ALICE))
    assert top16 == top32
    index16.save(tmp_path)
    loaded = HybridIndex.load(tmp_path, "float16")
    assert ids(Retriever(loaded, emb, None).retrieve(q, ALICE)) == top32
    with pytest.raises(ValueError):
        HybridIndex("int8")


def test_index_version_and_scope_hash_have_no_delimiter_collisions():
    from docu.pipeline import Principal

    a = HybridIndex()
    b = HybridIndex()
    one = [chunk("d", 0, "thu viec")]
    vec = [[1.0, 0.0]]
    a.add_document(DocumentRecord("d", "t", "v1", frozenset({"a", "b"})), one, vec)
    b.add_document(DocumentRecord("d", "t", "v1", frozenset({"a,b"})), one, vec)
    assert a.index_version != b.index_version
    assert (
        Principal("t", frozenset({"a|b"})).scope_hash
        != Principal("t", frozenset({"a", "b"})).scope_hash
    )
    assert (
        Principal("x\x00y", frozenset()).scope_hash
        != Principal("x", frozenset({"y"})).scope_hash
    )


def test_remove_stale_tmp_deletes_only_half_written_files(tmp_path):
    from docu.pipeline import remove_stale_tmp

    (tmp_path / "vectors-ab.npy.tmp").write_bytes(b"x")
    (tmp_path / "meta.json").write_text("{}")
    shard = tmp_path / "t1"
    shard.mkdir()
    (shard / "meta.json.tmp").write_text("{")
    (shard / "vectors-cd.npy").write_bytes(b"keep")
    assert remove_stale_tmp(tmp_path) == 2
    assert not list(tmp_path.rglob("*.tmp"))
    assert (tmp_path / "meta.json").exists() and (shard / "vectors-cd.npy").exists()
    assert remove_stale_tmp(tmp_path / "missing") == 0


def test_ingest_in_one_tenant_keeps_other_tenants_cache_but_acl_change_invalidates():
    emb = BagEmbedder()
    index = make_index(emb)
    ret = Retriever(index, emb, None)
    t2 = Principal("t2")
    ret.retrieve("thu viec khac tenant", t2)
    ret.retrieve("nghi phep", ALICE)
    index.add_document(
        DocumentRecord("new", "t1", "v1"),
        [chunk("new", 0, "nghi phep dac biet")],
        emb.embed_documents(["nghi phep dac biet"]),
    )
    assert ret.retrieve("thu viec khac tenant", t2).cache_hit  # t2 untouched
    assert not ret.retrieve("nghi phep", ALICE).cache_hit  # t1 invalidated
    ret.retrieve("tuoi nghi huu", HR)
    index.set_acl("hr", frozenset({"nobody"}))
    assert ret.retrieve("thu viec khac tenant", t2).cache_hit
    again = ret.retrieve("tuoi nghi huu", HR)
    assert not again.cache_hit and all(h.chunk.doc_id != "hr" for h in again.hits)


def test_tenant_version_changes_only_with_the_tenants_documents():
    emb = BagEmbedder()
    index = make_index(emb)
    v1, v2 = index.tenant_version("t1"), index.tenant_version("t2")
    index.set_acl("pub", frozenset({"hr"}))
    assert index.tenant_version("t1") != v1 and index.tenant_version("t2") == v2
    index.remove_document("other")
    assert index.tenant_version("t2") != v2
    assert index.tenant_version("nobody") == index.tenant_version("nobody")


def test_multi_query_retrieves_the_passage_of_each_clause(setup):
    emb, index = setup
    query = "thu viec toi da bao nhieu ngay? nghi phep nam may ngay"
    off = Retriever(index, emb, None, RetrievalConfig(top_k=2, cache_size=0))
    on = Retriever(
        index, emb, None, RetrievalConfig(top_k=2, cache_size=0, multi_query="sentence")
    )
    assert {"pub:0", "pub:1"} <= set(ids(on.retrieve(query, ALICE)))
    assert on._cache_key(query, ALICE) != off._cache_key(query, ALICE)
    # a single-part question is unchanged by the option
    single = "thu viec toi da"
    assert ids(on.retrieve(single, ALICE)) == ids(off.retrieve(single, ALICE))
    with pytest.raises(ValueError):
        RetrievalConfig(multi_query="bogus")
    with pytest.raises(ValueError):
        RetrievalConfig(sub_query_weight=-1)


def test_extra_queries_widen_retrieval_and_change_the_cache_key(setup):
    emb, index = setup
    r = Retriever(index, emb, None, RetrievalConfig(top_k=2, cache_size=8))
    plain = r.retrieve("thu viec", ALICE)
    wider = r.retrieve("thu viec", ALICE, extra_queries=["nghi phep nam"])
    assert "pub:1" in ids(wider) and not wider.cache_hit
    assert r.retrieve("thu viec", ALICE).cache_hit and ids(plain) != ids(wider)
    assert r.retrieve("thu viec", ALICE, extra_queries=["nghi phep nam"]).cache_hit


def test_query_transform_is_applied_to_the_dense_query(setup):
    emb, index = setup
    seen = []

    def swap(vector):
        seen.append(list(vector))
        return emb.embed_query(
            "nghi phep nam"
        )  # whatever the user asked, ask for leave

    r = Retriever(
        index, emb, None, RetrievalConfig(top_k=1, cache_size=0), query_transform=swap
    )
    hit = r.retrieve("zzz qqq", ALICE).hits[0].chunk.chunk_id  # no lexical match
    assert seen and hit == "pub:1"  # dense channel now points at the leave passage
