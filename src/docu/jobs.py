"""Single-worker background job queue for document ingestion.

Uploads take minutes (layout analysis + embedding), longer than most proxies wait,
so the API accepts the file, answers 202 and lets the client poll. One worker
runs jobs one at a time (CPU bound; ingestion embeds through the inference
thread anyway). Queue and history are bounded; failures expose a code, never the
exception text (it can contain document content).
"""

from __future__ import annotations

import queue
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field


class QueueFullError(Exception):
    """Too many jobs waiting."""


@dataclass
class Job:
    job_id: str
    tenant: str
    doc_id: str
    variant: str = ""  # what distinguishes two uploads of the same bytes (the ACL)
    status: str = "queued"  # queued | running | done | failed
    chunks: int | None = None
    error: str | None = None
    created: float = field(default_factory=time.time)
    finished: float | None = None


class JobRunner:
    def __init__(
        self,
        max_queue: int = 4,
        max_history: int = 200,
        inline: bool = False,
        per_tenant: int = 2,
    ) -> None:
        self._per_tenant = max(per_tenant, 1)  # queued + running jobs of one tenant
        self._queue: queue.Queue[tuple[Job, Callable[[], int]]] = queue.Queue(max_queue)
        self._jobs: OrderedDict[str, Job] = OrderedDict()
        self._max_history = max_history
        self._inline = inline  # tests: run in the caller, no thread
        self._lock = threading.Lock()
        self._worker: threading.Thread | None = None

    def _ensure_worker(self) -> None:
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(
                target=self._loop, name="ingest", daemon=True
            )
            self._worker.start()

    def submit(
        self, tenant: str, doc_id: str, work: Callable[[], int], variant: str = ""
    ) -> Job:
        """Queue ``work`` (returns the chunk count). Reuses an unfinished job for the same document."""
        with self._lock:
            for job in self._jobs.values():
                if (
                    job.tenant == tenant
                    and job.doc_id == doc_id
                    and job.variant == variant
                    and job.status in ("queued", "running")
                ):
                    return job
            if not self._inline and (
                sum(
                    j.tenant == tenant and j.status in ("queued", "running")
                    for j in self._jobs.values()
                )
                >= self._per_tenant
            ):
                raise QueueFullError  # this tenant's share; others keep theirs
            job = Job(uuid.uuid4().hex, tenant, doc_id, variant)
            if self._inline:
                self._remember(job)
            else:
                try:
                    self._queue.put_nowait((job, work))
                except queue.Full:
                    raise QueueFullError from None
                self._remember(job)
        if self._inline:
            self._run(job, work)
        else:
            self._ensure_worker()
        return job

    def _remember(self, job: Job) -> None:
        self._jobs[job.job_id] = job
        while len(self._jobs) > self._max_history:
            oldest = next(iter(self._jobs))
            if self._jobs[oldest].status in ("queued", "running"):
                break
            self._jobs.popitem(last=False)

    def get(self, job_id: str, tenant: str) -> Job | None:
        with self._lock:
            job = self._jobs.get(job_id)
        return job if job is not None and job.tenant == tenant else None

    def _run(self, job: Job, work: Callable[[], int]) -> None:
        job.status = "running"
        try:
            job.chunks = work()
            job.status = "done"
        except Exception:  # noqa: BLE001 - never keep exception text
            job.status = "failed"
            job.error = "ingest_failed"
        job.finished = time.time()

    def _loop(self) -> None:
        while True:
            job, work = self._queue.get()
            self._run(job, work)
            self._queue.task_done()

    def wait_idle(self, timeout: float = 10.0) -> bool:
        """Block until the queue drains (tests, graceful shutdown)."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self._lock:
                busy = any(
                    j.status in ("queued", "running") for j in self._jobs.values()
                )
            if not busy:
                return True
            time.sleep(0.01)
        return False
