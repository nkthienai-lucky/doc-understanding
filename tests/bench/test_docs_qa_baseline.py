"""Harness logic without models: fake embedder and reranker, this repo's copies
of docs-qa's chunk/BM25/metrics code standing in for the installed docsqa."""

from __future__ import annotations

import math

import pytest

from bench.docs_qa_baseline import (
    InMemoryStore,
    StageTimer,
    TimedEmbedder,
    TimedReranker,
    percentile,
    render_markdown,
    run_questions,
    span_coverage,
    summarize,
)
from docu.bm25 import BM25Index
from docu.chunking import Chunk
from docu.eval.dataset import Question
from docu.eval.metrics import retrieval_metrics
from docu.types import Hit

VOCAB = ["lao", "dong", "luong", "nghi", "phep", "hop", "dong2", "bao", "hiem"]


class BagEmbedder:
    """Deterministic bag-of-words vectors over a tiny vocabulary."""

    def _vec(self, text: str) -> list[float]:
        words = text.lower().split()
        return [float(words.count(w)) + 0.01 for w in VOCAB]

    def embed_query(self, q: str) -> list[float]:
        return self._vec(q)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]


class ReverseReranker:
    def rerank(self, query: str, hits: list[Hit], top_k: int) -> list[Hit]:
        return [Hit(chunk=h.chunk, score=1.0) for h in hits[:top_k]]


def _chunk(i: int, doc: str, text: str, page: int) -> Chunk:
    return Chunk(
        chunk_id=f"{doc}:{i}",
        doc_id=doc,
        text=text,
        page_start=page,
        page_end=page,
        section=None,
        ordinal=i,
    )


@pytest.fixture()
def store() -> InMemoryStore:
    s = InMemoryStore(lambda chunk, score: Hit(chunk=chunk, score=score))
    chunks_a = [
        _chunk(0, "a", "luong nghi phep", 1),
        _chunk(1, "a", "hop dong2 lao dong", 2),
    ]
    chunks_b = [_chunk(0, "b", "bao hiem lao", 7)]
    emb = BagEmbedder()
    s.add_document(
        "a", "a.pdf", chunks_a, emb.embed_documents([c.text for c in chunks_a])
    )
    s.add_document(
        "b", "b.pdf", chunks_b, emb.embed_documents([c.text for c in chunks_b])
    )
    return s


def test_store_exact_search_ranks_and_filters(store: InMemoryStore) -> None:
    q = BagEmbedder().embed_query("bao hiem")
    hits = store.search_vector(q, 2)
    assert hits[0].chunk.chunk_id == "b:0"
    assert hits[0].score >= hits[1].score
    filtered = store.search_vector(q, 5, doc_ids=["a"])
    assert {h.chunk.doc_id for h in filtered} == {"a"}
    assert len(store.all_chunks(["b"])) == 1
    assert [d.doc_id for d in store.list_documents()] == ["a", "b"]


def test_store_rejects_duplicates_and_length_mismatch(store: InMemoryStore) -> None:
    with pytest.raises(ValueError):
        store.add_document("a", "again.pdf", [], [])
    with pytest.raises(ValueError):
        store.add_document("c", "c.pdf", [_chunk(0, "c", "x", 1)], [])


def test_bm25_builds_from_store(store: InMemoryStore) -> None:
    index = BM25Index.from_store(store)
    assert index.search("bảo hiểm", 1)[0][0] == "b:0"
    # unchanged fingerprint -> no rebuild, same object
    assert index.refresh_from_store(store) is index


class _VectorRetriever:
    def __init__(self, store, embedder, top_k):
        self.store, self.embedder, self.top_k = store, embedder, top_k

    def retrieve(self, query, doc_ids=None):
        return self.store.search_vector(
            self.embedder.embed_query(query), self.top_k, doc_ids
        )


class _RerankRetriever:
    def __init__(self, base, reranker):
        self.base, self.reranker = base, reranker

    def retrieve(self, query, doc_ids=None):
        return self.reranker.rerank(query, self.base.retrieve(query, doc_ids), 5)


def _questions() -> list[Question]:
    def q(i, text, span, split="dev", cat="fact"):
        return Question(
            id=f"q{i}",
            text=text,
            ground_truth="x",
            category=cat,
            gold_pages=[1],
            gold_spans=[span] if span else [],
            author_date="2026-12-20",
            split=split,
        )

    return [
        q(1, "bao hiem", "bao hiem"),
        q(2, "luong nghi phep", "nghi phep"),
        q(3, "hop dong2", "dong2"),
        q(4, "bao hiem", "bao hiem", split="held_out"),
    ]


def test_run_questions_scores_and_times_stages(store: InMemoryStore) -> None:
    timer = StageTimer()
    emb = TimedEmbedder(BagEmbedder(), timer)
    rr = TimedReranker(ReverseReranker(), timer)
    retrievers = {
        "v1": _VectorRetriever(store, emb, 5),
        "v2a": _RerankRetriever(_VectorRetriever(store, emb, 50), rr),
    }
    rows = run_questions(
        _questions(),
        retrievers,
        timer,
        retrieval_metrics,
        ["v1", "v2a"],
        repeats=2,
        warmup=1,
    )
    assert len(rows) == 8
    v1 = [r for r in rows if r.config == "v1"]
    assert all(r.hit_at_5 for r in v1)
    assert set(v1[0].stages_ms) == {"embed_query", "other"}
    v2a = [r for r in rows if r.config == "v2a"]
    assert "rerank" in v2a[0].stages_ms
    for r in rows:
        assert r.total_ms >= 0
        assert sum(r.stages_ms.values()) == pytest.approx(r.total_ms, abs=0.01)

    summary = summarize(rows)  # dev only
    assert summary["v1"]["n_questions"] == 3
    assert summary["v1"]["hit_at_5"] == 1.0
    md = render_markdown(
        summary,
        {
            "machine": {"cpu": "test", "logical_cpus": 1, "torch_threads": None},
            "corpus": {"documents": 2, "pages": 3, "chunks": 3},
            "docs_qa_commit": "abc",
        },
    )
    assert "| v1 |" in md and "| v2a |" in md


def test_out_of_scope_excluded_from_accuracy(store: InMemoryStore) -> None:
    timer = StageTimer()
    retrievers = {"v1": _VectorRetriever(store, TimedEmbedder(BagEmbedder(), timer), 5)}
    qs = _questions()[:1] + [
        Question(
            id="oos",
            text="thoi tiet",
            ground_truth="x",
            category="out_of_scope",
            gold_pages=[99],
            gold_spans=[],
            author_date="2026-12-20",
            split="dev",
        )
    ]
    rows = run_questions(qs, retrievers, timer, retrieval_metrics, ["v1"], warmup=0)
    s = summarize(rows)["v1"]
    assert s["n_questions"] == 2 and s["n_scored"] == 1 and s["hit_at_5"] == 1.0


def test_percentile_nearest_rank() -> None:
    assert percentile([5.0, 1.0, 3.0, 2.0, 4.0], 50) == 3.0
    assert percentile(list(range(1, 101)), 95) == 95
    assert math.isnan(percentile([], 50))


def test_repeats_must_be_positive(store: InMemoryStore) -> None:
    with pytest.raises(ValueError):
        run_questions([], {}, StageTimer(), retrieval_metrics, [], repeats=0)


def test_timed_bm25_proxies_and_times(store: InMemoryStore) -> None:
    from bench.docs_qa_baseline import TimedBM25, machine_info

    timer = StageTimer()
    index = TimedBM25(BM25Index.from_store(store), timer)
    assert index.search_filtered("bảo hiểm", 1, None)[0][0] == "b:0"
    assert len(index.chunks) == 3  # attribute access goes to the real index
    assert index.refresh_from_store(store) is not None
    assert "bm25" in timer.current
    info = machine_info(4)
    assert info["torch_threads"] == 4 and isinstance(info["cpu"], str) and info["cpu"]


def _q(qid: str, spans: list[str]) -> Question:
    return Question(
        id=qid,
        text="q",
        ground_truth="a",
        category="fact",
        gold_pages=[1],
        gold_spans=spans,
        author_date="2026-12-21",
        split="dev",
    )


def test_span_coverage_counts_spans_in_chunks() -> None:
    total, covered, missed = span_coverage(
        [_q("a", ["Nghỉ Phép"]), _q("b", ["không có", "lương"]), _q("c", [""])],
        ["Quy định nghỉ phép năm", "tiền lương tháng"],
    )
    assert (total, covered, missed) == (3, 2, ["b"])


def test_span_coverage_full_when_all_present() -> None:
    assert span_coverage([_q("a", ["abc"])], ["xxABCxx"]) == (1, 1, [])
