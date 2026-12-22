import random

import numpy as np
import pytest
from rank_bm25 import BM25Okapi

from docu.bm25 import tokenize_vi
from docu.chunking import Chunk
from docu.sparse import SparseBM25

WORDS = [
    "thử",
    "việc",
    "hợp",
    "đồng",
    "lao",
    "động",
    "lương",
    "nghỉ",
    "phép",
    "năm",
    "bảo",
    "hiểm",
    "xã",
    "hội",
    "người",
    "sử",
    "dụng",
    "thời",
    "gian",
    "tối",
    "đa",
    "ngày",
    "tháng",
    "công",
    "việc",
    "điều",
    "khoản",
    "quyền",
    "nghĩa",
    "vụ",
]


def make_chunks(n: int, seed: int = 0, prefix: str = "c") -> list[Chunk]:
    rng = random.Random(seed)
    chunks = []
    for i in range(n):
        words = [rng.choice(WORDS) for _ in range(rng.randint(3, 40))]
        if i % 2 == 0:
            words.append("của")  # appears in half the corpus
        chunks.append(Chunk(f"{prefix}{i}", "d", " ".join(words), 1, 1, None, i))
    return chunks


def build(chunks):
    index = SparseBM25()
    index.add_block("d", chunks)
    return index


QUERIES = [
    "thử việc tối đa",
    "Thu viec toi da bao nhieu ngay",  # no diacritics
    "nghỉ phép nghỉ phép nghỉ phép",  # repeated tokens count repeatedly
    "của",
    "từ không tồn tại xyzzy",
    "",
]


@pytest.mark.parametrize("query", QUERIES)
def test_scores_match_rank_bm25(query):
    chunks = make_chunks(60)
    reference = BM25Okapi([tokenize_vi(c.text) for c in chunks])
    expected = reference.get_scores(tokenize_vi(query))
    got = build(chunks).scores(query)
    assert np.allclose(got, expected, atol=1e-5), got - expected


def test_scores_match_across_blocks_and_after_removal():
    a, b, c = make_chunks(20, 1, "a"), make_chunks(25, 2, "b"), make_chunks(15, 3, "c")
    index = SparseBM25()
    for key, chunks in (("a", a), ("b", b), ("c", c)):
        index.add_block(key, chunks)
    index.remove_block("b")
    kept = a + c
    reference = BM25Okapi([tokenize_vi(x.text) for x in kept])
    for query in QUERIES:
        assert np.allclose(
            index.scores(query), reference.get_scores(tokenize_vi(query)), atol=1e-5
        )
    assert len(index) == len(kept)


def test_search_orders_by_score_then_row_and_skips_zero_scores():
    chunks = make_chunks(60)
    index = build(chunks)
    hits = index.search("thử việc tối đa", 10)
    scores = [s for _, s in hits]
    assert scores == sorted(scores, reverse=True) and all(s > 0 for s in scores)
    dense = index.scores("thử việc tối đa")
    expected = sorted(range(len(dense)), key=lambda r: (-dense[r], r))[:10]
    assert [r for r, _ in hits] == [r for r in expected if dense[r] > 0]
    assert index.search("xyzzy", 5) == [] and index.search("thử việc", 0) == []


def test_row_mask_restricts_candidates():
    chunks = make_chunks(60)
    index = build(chunks)
    mask = np.zeros(60, dtype=bool)
    mask[10:20] = True
    hits = index.search("thử việc tối đa", 50, mask)
    assert hits and all(10 <= row < 20 for row, _ in hits)
    assert index.search("thử việc", 5, np.zeros(60, dtype=bool)) == []


def test_ties_are_deterministic():
    same = [Chunk(f"c{i}", "d", "thử việc tối đa", 1, 1, None, i) for i in range(30)]
    other = [
        Chunk(f"o{i}", "d", "nghỉ phép năm bảo hiểm", 1, 1, None, 100 + i)
        for i in range(200)
    ]
    index = build(same + other)
    rows = [r for r, _ in index.search("thử việc", 5)]
    assert rows == [0, 1, 2, 3, 4]


def test_empty_and_duplicate_blocks():
    index = SparseBM25()
    assert index.search("x", 5) == [] and len(index) == 0
    index.add_block("a", make_chunks(3))
    with pytest.raises(ValueError):
        index.add_block("a", make_chunks(3))
    index.remove_block("missing")  # no error
    index.remove_block("a")
    assert index.search("thử việc", 5) == []


def test_segmented_index_equals_single_index_through_adds_removals_and_compactions():
    index = SparseBM25(compact_min_rows=10, compact_ratio=0.2)
    live: dict[str, list[Chunk]] = {}
    compactions = set()
    rng = random.Random(7)
    for step in range(14):
        key = f"doc{step}"
        live[key] = make_chunks(rng.randint(3, 12), seed=step, prefix=f"{key}-")
        index.add_block(key, live[key])
        if step in (4, 9):  # remove an old block (in main) and a recent one (in tail)
            for victim in (f"doc{step - 4}", f"doc{step}"):
                index.remove_block(victim)
                live.pop(victim)
        kept = [c for chunks in live.values() for c in chunks]
        reference = BM25Okapi([tokenize_vi(c.text) for c in kept])
        for query in ("thử việc tối đa", "của", "nghỉ phép năm"):
            assert np.allclose(
                index.scores(query), reference.get_scores(tokenize_vi(query)), atol=1e-5
            ), (step, query)
        compactions.add(len(index._main.keys) if index._main else 0)
        assert len(index) == len(kept)
    assert len(compactions) > 2  # main grew: compaction really happened
    assert index._tail is None or index._tail.n_rows < 40


def test_warm_builds_the_segments_so_the_first_query_builds_nothing(monkeypatch):
    from docu.chunking import Chunk
    from docu.sparse import SparseBM25

    index = SparseBM25()
    index.add_block(
        "d#1",
        [Chunk(f"c{i}", "d", f"thử việc điều {i}", 1, 1, None, i) for i in range(3)],
    )
    assert index._main is None  # nothing built yet: blocks only
    index.warm()
    assert index._main is not None and index._stats is not None
    built: list[int] = []
    original = index._segment
    monkeypatch.setattr(
        index, "_segment", lambda keys: built.append(1) or original(keys)
    )
    assert index.search("điều 1", 2)  # first query after warm-up (a rare term)
    assert built == []  # no (re)build on the query path
    SparseBM25().warm()  # an empty index warms without error
