import pytest

from docu.answer_cache import AnswerCache, CachedAnswer


def entry(doc="d1"):
    return CachedAnswer("trả lời", False, (), frozenset({doc}))


def test_lru_eviction_and_hit_counters():
    cache = AnswerCache(2)
    allow = lambda ids: True
    cache.put(("a",), entry())
    cache.put(("b",), entry())
    assert cache.get(("a",), allow) is not None  # refreshes "a"
    cache.put(("c",), entry())  # evicts "b"
    assert cache.get(("b",), allow) is None
    assert cache.get(("c",), allow) is not None
    assert (cache.hits, cache.misses) == (2, 1)


def test_hit_is_refused_when_a_cited_document_is_no_longer_readable():
    cache = AnswerCache(4)
    cache.put(("k",), entry("secret"))
    assert cache.get(("k",), lambda ids: "secret" not in ids) is None
    assert cache.get(("k",), lambda ids: True) is not None


def test_size_zero_disables_and_negative_is_rejected():
    cache = AnswerCache(0)
    cache.put(("k",), entry())
    assert cache.get(("k",), lambda ids: True) is None
    with pytest.raises(ValueError):
        AnswerCache(-1)
