import pytest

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


def test_rwlock_allows_parallel_readers_and_exclusive_writers():
    import threading
    import time

    from docu.ops import RWLock

    lock = RWLock()
    inside = 0
    peak = 0
    guard = threading.Lock()

    def reader() -> None:
        nonlocal inside, peak
        with lock.read():
            with guard:
                inside += 1
                peak = max(peak, inside)
            time.sleep(0.05)
            with guard:
                inside -= 1

    threads = [threading.Thread(target=reader) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak == 4  # readers overlapped

    log: list[str] = []

    def writer() -> None:
        with lock.write():
            log.append("w-in")
            time.sleep(0.05)
            log.append("w-out")

    def late_reader() -> None:
        with lock.read():
            log.append("r")

    w = threading.Thread(target=writer)
    w.start()
    time.sleep(0.01)
    r = threading.Thread(target=late_reader)
    r.start()
    w.join()
    r.join()
    assert log == ["w-in", "w-out", "r"]  # the reader waited for the writer


def test_a_waiting_writer_is_not_starved_by_new_readers():
    import threading
    import time

    from docu.ops import RWLock

    lock = RWLock()
    order: list[str] = []
    gate = threading.Event()

    def first_reader() -> None:
        with lock.read():
            gate.wait(2)

    def writer() -> None:
        with lock.write():
            order.append("writer")

    def second_reader() -> None:
        with lock.read():
            order.append("reader2")

    a = threading.Thread(target=first_reader)
    a.start()
    time.sleep(0.05)
    w = threading.Thread(target=writer)
    w.start()
    time.sleep(0.05)
    b = threading.Thread(target=second_reader)
    b.start()
    time.sleep(0.05)
    gate.set()
    for t in (a, w, b):
        t.join()
    assert order == ["writer", "reader2"]


def test_inference_thread_runs_queries_before_queued_background_work():
    import threading
    from functools import partial

    from docu.ops import InferenceThread

    worker = InferenceThread()
    gate = threading.Event()
    order: list[str] = []

    started = threading.Event()

    def first_job() -> None:
        started.set()
        gate.wait(5)
        order.append("running")

    def record(label: str) -> str:
        order.append(label)
        return label

    first = worker.submit_background(first_job)
    assert started.wait(5)  # the first job is running, the rest queue behind it
    background = [worker.submit_background(partial(record, f"bg{i}")) for i in range(3)]
    query = worker.submit(lambda: record("query"))
    gate.set()
    assert query.result(timeout=5) == "query"
    first.result(timeout=5)
    for future in background:
        future.result(timeout=5)
    assert order[:2] == ["running", "query"]  # the query did not wait for bg0..bg2
    assert order[2:] == ["bg0", "bg1", "bg2"]


def test_inference_thread_delivers_errors_and_runs_initializer_in_its_thread():
    import threading

    from docu.ops import InferenceThread

    seen: list[int] = []
    worker = InferenceThread(initializer=lambda: seen.append(threading.get_ident()))

    def boom() -> None:
        raise ValueError("x")

    with pytest.raises(ValueError, match="x"):
        worker.submit(boom).result(timeout=5)
    assert worker.submit(threading.get_ident).result(timeout=5) == seen[0]
