"""Closed-loop HTTP load/quality probe for the running service (stdlib only).

Sends the questions of a ``dev``/smoke file to ``/v1/search`` with N concurrent
clients and reports latency percentiles, error count, throughput and quality
(a question is a hit when some returned chunk contains a gold span, the same
containment rule as the offline metrics). Output stays outside the repository.
"""

from __future__ import annotations

import argparse
import json
import statistics
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bench.docs_qa_baseline import percentile


def first_hit_rank(texts: Sequence[str], gold_spans: Sequence[str]) -> int | None:
    """1-based rank of the first returned text containing any gold span."""
    wanted = [s.casefold() for s in gold_spans if s]
    for rank, text in enumerate(texts, start=1):
        folded = text.casefold()
        if any(span in folded for span in wanted):
            return rank
    return None


@dataclass
class Stats:
    latencies_ms: list[float] = field(default_factory=list)
    errors: int = 0
    ranks: list[int | None] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)


def search(url: str, key: str, query: str, timeout: float) -> list[str]:
    request = urllib.request.Request(
        f"{url}/v1/search",
        data=json.dumps({"query": query}).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body: dict[str, Any] = json.loads(response.read())
    return [hit["text"] for hit in body["hits"]]


def run(
    url: str,
    key: str,
    questions: Sequence[dict[str, Any]],
    concurrency: int,
    rounds: int,
    timeout: float = 60.0,
) -> tuple[Stats, float]:
    stats = Stats()
    queue = [q for _ in range(rounds) for q in questions]
    cursor = [0]

    def worker() -> None:
        while True:
            with stats.lock:
                if cursor[0] >= len(queue):
                    return
                item = queue[cursor[0]]
                cursor[0] += 1
            start = time.perf_counter()
            try:
                texts = search(url, key, item["text"], timeout)
            except (urllib.error.URLError, TimeoutError, OSError, ValueError):
                with stats.lock:
                    stats.errors += 1
                continue
            elapsed = (time.perf_counter() - start) * 1000
            rank = first_hit_rank(texts, item["gold_spans"])
            with stats.lock:
                stats.latencies_ms.append(elapsed)
                stats.ranks.append(rank)

    started = time.perf_counter()
    threads = [threading.Thread(target=worker) for _ in range(concurrency)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return stats, time.perf_counter() - started


def report(stats: Stats, wall_s: float, concurrency: int) -> dict[str, float]:
    ok = len(stats.latencies_ms)
    hits = [r for r in stats.ranks if r is not None]
    return {
        "concurrency": float(concurrency),
        "requests": float(ok + stats.errors),
        "errors": float(stats.errors),
        "qps": ok / wall_s if wall_s else 0.0,
        "p50_ms": statistics.median(stats.latencies_ms) if ok else float("nan"),
        "p95_ms": percentile(stats.latencies_ms, 95),
        "hit_at_5": len(hits) / len(stats.ranks) if stats.ranks else float("nan"),
        "mrr_at_5": (
            sum(1 / r for r in hits) / len(stats.ranks) if stats.ranks else float("nan")
        ),
    }


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - needs a server
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--key", required=True)
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--concurrency", type=int, nargs="+", default=[1, 2, 4])
    parser.add_argument("--rounds", type=int, default=1)
    args = parser.parse_args(argv)
    repo_root = Path(__file__).resolve().parents[1]
    if args.out.resolve().is_relative_to(repo_root):
        parser.error("--out must be outside the repository")
    questions = [
        q
        for q in map(
            json.loads, args.questions.read_text(encoding="utf-8").splitlines()
        )
        if q.get("gold_spans") and q.get("split") == "dev"
    ]
    results = []
    for concurrency in args.concurrency:
        stats, wall = run(args.url, args.key, questions, concurrency, args.rounds)
        row = report(stats, wall, concurrency)
        results.append(row)
        print(
            f"conc={concurrency}: {row['qps']:.1f} QPS p50={row['p50_ms']:.0f} "
            f"p95={row['p95_ms']:.0f} ms errors={int(row['errors'])} "
            f"Hit@5={row['hit_at_5']:.3f} MRR@5={row['mrr_at_5']:.3f}",
            flush=True,
        )
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "service_load.json").write_text(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
