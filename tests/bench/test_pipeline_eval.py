from dataclasses import dataclass

from bench.pipeline_eval import PRINCIPAL, evaluate, summarize
from docu.chunking import Chunk
from docu.corpus import strip_accents
from docu.pipeline import DocumentRecord, HybridIndex, RetrievalConfig, Retriever

VOCAB = ["thu", "viec", "nghi", "phep", "luong"]


class Bag:
    def _v(self, t):
        w = strip_accents(t).lower().split()
        return [w.count(x) + 0.01 for x in VOCAB]

    def embed_documents(self, texts):
        return [self._v(t) for t in texts]

    def embed_query(self, q):
        return self._v(q)


@dataclass
class Q:
    id: str
    text: str
    category: str
    gold_pages: list[int]
    gold_spans: list[str]


def test_evaluate_and_summarize():
    texts = ["thu viec toi da 60 ngay", "nghi phep nam 12 ngay", "luong theo thang"]
    chunks = [Chunk(f"d:{i}", "d", t, 1, 1, None, i) for i, t in enumerate(texts)]
    index = HybridIndex()
    emb = Bag()
    index.add_document(
        DocumentRecord("d", PRINCIPAL.tenant, "v1"), chunks, emb.embed_documents(texts)
    )
    qs = [
        Q("a", "thu viec", "fact", [1], ["thu viec toi da 60 ngay"]),
        Q("b", "nghi phep", "fact", [1], ["nghi phep nam 12 ngay"]),
    ]
    rows = evaluate(
        Retriever(index, emb, None, RetrievalConfig(cache_size=0)), qs, 1, 1
    )
    assert [r.hit for r in rows] == [1.0, 1.0]
    s = summarize(rows)
    assert s["n"] == 2 and s["hit_at_5"] == 1.0 and s["rerank_fraction"] == 0.0
    assert s["p95_ms"] >= s["p50_ms"] >= 0
