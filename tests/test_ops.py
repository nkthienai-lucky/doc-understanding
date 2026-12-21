from docu.ops import Metrics, RateLimiter


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def test_rate_limiter_burst_then_refill():
    clock = Clock()
    limiter = RateLimiter(rate=2.0, burst=3, clock=clock)
    assert [limiter.allow("k")[0] for _ in range(3)] == [True, True, True]
    allowed, retry = limiter.allow("k")
    assert not allowed and 0 < retry <= 0.5
    clock.now += 0.5  # one token back
    assert limiter.allow("k")[0] and not limiter.allow("k")[0]
    clock.now += 100  # never exceeds the burst
    assert [limiter.allow("k")[0] for _ in range(4)] == [True, True, True, False]


def test_rate_limiter_is_per_key_and_can_be_disabled():
    clock = Clock()
    limiter = RateLimiter(rate=1.0, burst=1, clock=clock)
    assert limiter.allow("a")[0] and not limiter.allow("a")[0]
    assert limiter.allow("b")[0]
    off = RateLimiter(rate=0.0, burst=1, clock=clock)
    assert all(off.allow("a")[0] for _ in range(100))


def test_rate_limiter_bounds_memory():
    limiter = RateLimiter(rate=1.0, burst=1, clock=Clock(), max_keys=5)
    for i in range(50):
        limiter.allow(f"key{i}")
    assert len(limiter._buckets) <= 6


def test_metrics_render():
    m = Metrics()
    m.observe_request("POST /v1/search", 200)
    m.observe_request("POST /v1/search", 200)
    m.observe_request("POST /v1/search", 401)
    m.observe_search(30, cache_hit=False, reranked=True)
    m.observe_search(700, cache_hit=False, reranked=False)
    m.observe_search(9000, cache_hit=True, reranked=False)
    m.observe_rate_limited()
    text = m.render(chunks=223)
    assert 'docu_http_requests_total{route="POST /v1/search",status="200"} 2' in text
    assert 'docu_search_latency_ms_bucket{le="50"} 1' in text
    assert 'docu_search_latency_ms_bucket{le="1000"} 2' in text
    assert 'docu_search_latency_ms_bucket{le="+Inf"} 3' in text
    assert "docu_search_cache_hits_total 1" in text
    assert "docu_search_reranked_total 1" in text
    assert "docu_search_rerank_skipped_total 1" in text
    assert "docu_rate_limited_total 1" in text
    assert "docu_index_chunks 223" in text
