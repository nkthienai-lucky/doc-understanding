"""Closed-loop load probe for ``POST /v1/answer`` with a fixed-latency fake generator.

The answer cache (``DOCU_ANSWER_CACHE_SIZE``) only pays off when questions repeat, so the
probe sweeps a configurable repeat ratio and reports QPS, p50/p95 and the cache hit
rate read from ``/metrics`` (``docu_answer_cache_total``). With ``--url`` it targets a
running service (which must expose ``/metrics``); without it, it starts a small
synthetic service in-process (uvicorn on a loopback port, a handful of fake chunks, a
generator that only sleeps ``--delay-ms``), so no model, network or provider is used.
Run: ``PYTHONPATH=src:. python3 -m bench.answer_load --out DIR``.
Output stays outside the repository.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Self

from bench.docs_qa_baseline import percentile
from bench.service_load import Stats

SYNTH_KEY = "bench-answer-key-0123456789"
SYNTH_METRICS_TOKEN = "bench-metrics-" + "0123456789"
_VOCAB = ["thu", "viec", "nghi", "phep", "luong", "bao", "mat"]
_COUNTER = re.compile(
    r'^docu_answer_cache_total\{result="(hit|miss)"\} (\d+)$', re.MULTILINE
)


def build_queries(requests: int, repeat_ratio: float, seed: int = 0) -> list[str]:
    """``requests`` questions of which ``round(requests * ratio)`` repeat an earlier one.

    The first question is always new and repeats only pick questions already sent, so
    the best possible hit rate equals the ratio (before eviction and in-flight races).
    """
    if requests < 1:
        raise ValueError("requests must be positive")
    if not 0.0 <= repeat_ratio <= 1.0:
        raise ValueError("repeat_ratio must be within [0, 1]")
    rng = random.Random(seed)
    unique = max(1, requests - round(requests * repeat_ratio))
    new_positions = (
        {0, *rng.sample(range(1, requests), unique - 1)} if requests > 1 else {0}
    )
    queries: list[str] = []
    seen: list[str] = []
    for position in range(requests):
        if position in new_positions:
            query = f"thu viec nghi phep cau hoi so {len(seen)}"
            seen.append(query)
        else:
            query = rng.choice(seen)
        queries.append(query)
    return queries


def parse_cache_counters(metrics_text: str) -> tuple[int, int]:
    """``(hits, misses)`` from the Prometheus text of ``/metrics``."""
    counts = {kind: int(value) for kind, value in _COUNTER.findall(metrics_text)}
    return counts.get("hit", 0), counts.get("miss", 0)


def fetch_cache_counters(
    url: str, token: str, timeout: float = 10.0
) -> tuple[int, int]:
    request = urllib.request.Request(
        f"{url}/metrics", headers={"Authorization": f"Bearer {token}"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return parse_cache_counters(response.read().decode())


def answer(url: str, key: str, query: str, timeout: float) -> dict[str, Any]:
    request = urllib.request.Request(
        f"{url}/v1/answer",
        data=json.dumps({"query": query}).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body: dict[str, Any] = json.loads(response.read())
    return body


def run(
    url: str,
    key: str,
    queries: Sequence[str],
    concurrency: int,
    timeout: float = 60.0,
) -> tuple[Stats, float]:
    stats = Stats()
    cursor = [0]

    def worker() -> None:
        while True:
            with stats.lock:
                if cursor[0] >= len(queries):
                    return
                query = queries[cursor[0]]
                cursor[0] += 1
            start = time.perf_counter()
            try:
                answer(url, key, query, timeout)
            except (urllib.error.URLError, TimeoutError, OSError, ValueError):
                with stats.lock:
                    stats.errors += 1
                continue
            elapsed = (time.perf_counter() - start) * 1000
            with stats.lock:
                stats.latencies_ms.append(elapsed)

    started = time.perf_counter()
    threads = [threading.Thread(target=worker) for _ in range(concurrency)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return stats, time.perf_counter() - started


def report(
    stats: Stats,
    wall_s: float,
    concurrency: int,
    repeat_ratio: float,
    hits: int,
    misses: int,
) -> dict[str, float]:
    ok = len(stats.latencies_ms)
    lookups = hits + misses
    return {
        "concurrency": float(concurrency),
        "repeat_ratio": repeat_ratio,
        "requests": float(ok + stats.errors),
        "errors": float(stats.errors),
        "qps": ok / wall_s if wall_s else 0.0,
        "p50_ms": percentile(stats.latencies_ms, 50),
        "p95_ms": percentile(stats.latencies_ms, 95),
        "cache_hits": float(hits),
        "cache_misses": float(misses),
        "cache_hit_rate": hits / lookups if lookups else float("nan"),
    }


class FixedDelayGenerator:
    """Fake generator: sleeps ``delay_s`` and answers with a valid citation."""

    model = "fake-fixed-delay"

    def __init__(self, delay_s: float) -> None:
        self.delay_s = delay_s

    def generate(self, messages: object) -> str:
        time.sleep(self.delay_s)
        return "Thử việc tối đa 60 ngày [1]."


class _Bag:
    def _v(self, text: str) -> list[float]:
        words = text.lower().split()
        return [words.count(w) + 0.01 for w in _VOCAB]

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._v(t) for t in texts]

    def embed_query(self, query: str) -> list[float]:
        return self._v(query)


def build_synthetic_state(delay_ms: float, cache_size: int) -> Any:
    """A tiny in-memory service: three fake chunks, fake embedder, fixed-delay generator."""
    from docu.answer_cache import AnswerCache
    from docu.chunking import Chunk
    from docu.pipeline import DocumentRecord, HybridIndex, Retriever
    from docu.service import ServiceState, load_api_keys

    embedder = _Bag()
    index = HybridIndex()
    record = DocumentRecord("doc", "bench", "v1")
    texts = ["thu viec toi da 60 ngay", "nghi phep nam 12 ngay", "luong bao mat"]
    chunks = [
        Chunk(f"doc:{i}", "doc", t, i + 1, i + 1, "Muc", i) for i, t in enumerate(texts)
    ]
    index.add_document(record, chunks, embedder.embed_documents(texts))
    return ServiceState(
        index=index,
        retriever=Retriever(index, embedder, None),
        api_keys=load_api_keys(json.dumps({SYNTH_KEY: {"tenant": "bench"}})),
        generator=FixedDelayGenerator(delay_ms / 1000),
        metrics_token=SYNTH_METRICS_TOKEN,
        answer_cache=AnswerCache(cache_size),
    )


class SyntheticServer:
    """Context manager running the synthetic service on a loopback port (uvicorn thread)."""

    def __init__(self, delay_ms: float, cache_size: int) -> None:
        import uvicorn

        from docu.service import create_app

        self.state = build_synthetic_state(delay_ms, cache_size)
        config = uvicorn.Config(
            create_app(self.state), host="127.0.0.1", port=0, log_level="warning"
        )
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)

    def __enter__(self) -> Self:
        self._thread.start()
        deadline = time.monotonic() + 10
        while not self._server.started:
            if time.monotonic() > deadline:
                raise RuntimeError("synthetic server did not start")
            time.sleep(0.01)
        port = self._server.servers[0].sockets[0].getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        return self

    def __exit__(self, *exc: object) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=10)


def measure(
    url: str,
    key: str,
    metrics_token: str,
    queries: Sequence[str],
    concurrency: int,
    repeat_ratio: float,
) -> dict[str, float]:
    """One sweep point: the hit rate is the delta of the counters around the run."""
    hits0, misses0 = fetch_cache_counters(url, metrics_token)
    stats, wall = run(url, key, queries, concurrency)
    hits1, misses1 = fetch_cache_counters(url, metrics_token)
    return report(
        stats, wall, concurrency, repeat_ratio, hits1 - hits0, misses1 - misses0
    )


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - needs a server
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--url", help="running service; omit to use the synthetic one")
    parser.add_argument("--key", default=SYNTH_KEY)
    parser.add_argument("--metrics-token", default=SYNTH_METRICS_TOKEN)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--repeat-ratios", type=float, nargs="+", default=[0.0, 0.5, 0.9]
    )
    parser.add_argument("--concurrency", type=int, nargs="+", default=[4, 16])
    parser.add_argument("--requests", type=int, default=200)
    parser.add_argument("--delay-ms", type=float, default=300.0)
    parser.add_argument("--cache-size", type=int, default=1024)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)
    repo_root = Path(__file__).resolve().parents[1]
    if args.out.resolve().is_relative_to(repo_root):
        parser.error("--out must be outside the repository")
    results: list[dict[str, float]] = []
    for concurrency in args.concurrency:
        for ratio in args.repeat_ratios:
            queries = build_queries(args.requests, ratio, args.seed)
            if args.url:
                row = measure(
                    args.url, args.key, args.metrics_token, queries, concurrency, ratio
                )
            else:  # fresh server per point: an empty cache, comparable rows
                with SyntheticServer(args.delay_ms, args.cache_size) as server:
                    row = measure(
                        server.url,
                        SYNTH_KEY,
                        SYNTH_METRICS_TOKEN,
                        queries,
                        concurrency,
                        ratio,
                    )
            results.append(row)
            print(
                f"conc={concurrency} repeat={ratio:.0%}: {row['qps']:.1f} QPS "
                f"p50={row['p50_ms']:.0f} p95={row['p95_ms']:.0f} ms "
                f"errors={int(row['errors'])} cache_hit={row['cache_hit_rate']:.1%}",
                flush=True,
            )
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "answer_load.json").write_text(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
