"""Operational helpers for the service: per-key rate limit and Prometheus metrics."""

from __future__ import annotations

import contextlib
import itertools
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Iterator
from concurrent.futures import Future
from dataclasses import dataclass, field
from typing import Any

LATENCY_BUCKETS_MS = (25, 50, 100, 200, 300, 500, 1000, 2000, 5000)


class RateLimiter:
    """Token bucket per key. ``rate`` tokens/second, up to ``burst`` stored.

    ``rate <= 0`` disables limiting. State is per process (the service runs one
    worker); for several replicas limit at the ingress as well.
    """

    def __init__(
        self,
        rate: float,
        burst: int,
        clock: Callable[[], float] = time.monotonic,
        max_keys: int = 10_000,
    ) -> None:
        self.rate = rate
        self.burst = max(burst, 1)
        self._clock = clock
        self._max_keys = max_keys
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> tuple[bool, float]:
        """Return ``(allowed, retry_after_seconds)``."""
        if self.rate <= 0:
            return True, 0.0
        now = self._clock()
        with self._lock:
            tokens, last = self._buckets.get(key, (float(self.burst), now))
            tokens = min(float(self.burst), tokens + (now - last) * self.rate)
            if tokens >= 1.0:
                self._buckets[key] = (tokens - 1.0, now)
                if len(self._buckets) > self._max_keys:
                    self._buckets.pop(next(iter(self._buckets)))
                return True, 0.0
            self._buckets[key] = (tokens, now)
            return False, (1.0 - tokens) / self.rate


@dataclass
class Metrics:
    """Counters and one latency histogram; never stores request content."""

    requests: dict[tuple[str, int], int] = field(
        default_factory=lambda: defaultdict(int)
    )
    latency_counts: list[int] = field(
        default_factory=lambda: [0] * (len(LATENCY_BUCKETS_MS) + 1)
    )
    latency_sum_ms: float = 0.0
    cache_hits: int = 0
    reranked: int = 0
    rerank_skipped: int = 0
    rate_limited: int = 0
    answer_cache_hits: int = 0
    answer_cache_misses: int = 0
    generation: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def observe_request(self, route: str, status: int) -> None:
        with self._lock:
            self.requests[(route, status)] += 1

    def observe_search(self, ms: float, cache_hit: bool, reranked: bool) -> None:
        with self._lock:
            index = next(
                (i for i, b in enumerate(LATENCY_BUCKETS_MS) if ms <= b),
                len(LATENCY_BUCKETS_MS),
            )
            self.latency_counts[index] += 1
            self.latency_sum_ms += ms
            if cache_hit:
                self.cache_hits += 1
            elif reranked:
                self.reranked += 1
            else:
                self.rerank_skipped += 1

    def observe_answer_cache(self, hit: bool) -> None:
        with self._lock:
            if hit:
                self.answer_cache_hits += 1
            else:
                self.answer_cache_misses += 1

    def observe_generation(self, outcome: str) -> None:
        with self._lock:
            self.generation[outcome] += 1

    def observe_rate_limited(self) -> None:
        with self._lock:
            self.rate_limited += 1

    def render(self, chunks: int) -> str:
        with self._lock:
            lines = [
                "# TYPE docu_http_requests_total counter",
                *(
                    f'docu_http_requests_total{{route="{r}",status="{s}"}} {n}'
                    for (r, s), n in sorted(self.requests.items())
                ),
                "# TYPE docu_search_latency_ms histogram",
            ]
            cumulative = 0
            for bound, count in zip(
                LATENCY_BUCKETS_MS, self.latency_counts, strict=False
            ):
                cumulative += count
                lines.append(
                    f'docu_search_latency_ms_bucket{{le="{bound}"}} {cumulative}'
                )
            total = sum(self.latency_counts)
            lines += [
                f'docu_search_latency_ms_bucket{{le="+Inf"}} {total}',
                f"docu_search_latency_ms_sum {self.latency_sum_ms:.1f}",
                f"docu_search_latency_ms_count {total}",
                "# TYPE docu_search_cache_hits_total counter",
                f"docu_search_cache_hits_total {self.cache_hits}",
                "# TYPE docu_search_reranked_total counter",
                f"docu_search_reranked_total {self.reranked}",
                "# TYPE docu_search_rerank_skipped_total counter",
                f"docu_search_rerank_skipped_total {self.rerank_skipped}",
                "# TYPE docu_answer_cache_total counter",
                f'docu_answer_cache_total{{result="hit"}} {self.answer_cache_hits}',
                f'docu_answer_cache_total{{result="miss"}} {self.answer_cache_misses}',
                "# TYPE docu_generation_failures_total counter",
                *(
                    f'docu_generation_failures_total{{reason="{name}"}} {count}'
                    for name, count in sorted(self.generation.items())
                ),
                "# TYPE docu_rate_limited_total counter",
                f"docu_rate_limited_total {self.rate_limited}",
                "# TYPE docu_index_chunks gauge",
                f"docu_index_chunks {chunks}",
            ]
        return "\n".join(lines) + "\n"


class RWLock:
    """Many concurrent readers or one writer; waiting writers block new readers.

    Searches only read the index, so they run in parallel; ingestion, deletion and
    ACL changes take the write side. Not reentrant: do not nest ``read``/``write``.
    """

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._readers = 0
        self._writer = False
        self._waiting_writers = 0

    @contextlib.contextmanager
    def read(self) -> Iterator[None]:
        with self._cond:
            while self._writer or self._waiting_writers:
                self._cond.wait()
            self._readers += 1
        try:
            yield
        finally:
            with self._cond:
                self._readers -= 1
                if not self._readers:
                    self._cond.notify_all()

    @contextlib.contextmanager
    def write(self) -> Iterator[None]:
        with self._cond:
            self._waiting_writers += 1
            while self._writer or self._readers:
                self._cond.wait()
            self._waiting_writers -= 1
            self._writer = True
        try:
            yield
        finally:
            with self._cond:
                self._writer = False
                self._cond.notify_all()


class InferenceThread:
    """One long-lived worker with two priorities: queries first, ingest after.

    ``submit`` (queries) always runs before ``submit_background`` (embedding for
    document ingest), so a query waits at most for the batch already running, not for
    the batches queued before it. Same ``submit(...).result()`` shape as
    ``ThreadPoolExecutor(1)``, which it replaces in the service.
    """

    def __init__(self, initializer: Callable[[], None] | None = None) -> None:
        import queue

        self._queue: queue.PriorityQueue[
            tuple[int, int, Future[Any], Callable[[], Any]]
        ] = queue.PriorityQueue()
        self._seq = itertools.count()
        self._initializer = initializer
        self._thread = threading.Thread(
            target=self._loop, name="inference", daemon=True
        )
        self._thread.start()

    def _loop(self) -> None:
        if self._initializer is not None:
            self._initializer()
        while True:
            _, _, future, work = self._queue.get()
            if not future.set_running_or_notify_cancel():
                continue
            try:
                future.set_result(work())
            except BaseException as error:  # noqa: BLE001 - delivered via the future
                future.set_exception(error)

    def _put(self, priority: int, work: Callable[[], Any]) -> Future[Any]:
        future: Future[Any] = Future()
        self._queue.put((priority, next(self._seq), future, work))
        return future

    def submit(self, work: Callable[[], Any]) -> Future[Any]:
        return self._put(0, work)

    def submit_background(self, work: Callable[[], Any]) -> Future[Any]:
        return self._put(1, work)
