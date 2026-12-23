"""Single-worker background job queue for document ingestion.

Uploads take minutes (layout analysis + embedding), longer than most proxies wait,
so the API accepts the file, answers 202 and lets the client poll. One worker
runs jobs one at a time (CPU bound; ingestion embeds through the inference
thread anyway). Queue and history are bounded; failures expose a code, never the
exception text (it can contain document content).

Job metadata (never document bytes) is persisted atomically to a small JSON file so
a restart can still answer ``/v1/jobs/{id}``; jobs that were queued or running when
the process died come back as ``interrupted`` (the client must resubmit). The queue
holds the PDF bytes in memory, so their total is capped as well.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .pipeline import fsync_dir

log = logging.getLogger(__name__)

INTERRUPTED_MESSAGE = "interrupted before completion; resubmit the document"


class QueueFullError(Exception):
    """Too many jobs waiting (or too many queued bytes)."""


class ShuttingDownError(Exception):
    """The runner no longer accepts jobs."""


@dataclass
class Job:
    job_id: str
    tenant: str
    doc_id: str
    variant: str = ""  # what distinguishes two uploads of the same bytes (the ACL)
    status: str = "queued"  # queued | running | done | failed | interrupted
    chunks: int | None = None
    error: str | None = None
    created: float = field(default_factory=time.time)
    finished: float | None = None
    size: int = field(default=0, repr=False)  # bytes held by the queued work
    event: threading.Event = field(
        default_factory=threading.Event, repr=False, compare=False
    )

    def to_json(self) -> dict[str, object]:
        return {
            "job_id": self.job_id,
            "tenant": self.tenant,
            "doc_id": self.doc_id,
            "variant": self.variant,
            "status": self.status,
            "chunks": self.chunks,
            "error": self.error,
            "created": self.created,
            "finished": self.finished,
        }


class JobRunner:
    def __init__(
        self,
        max_queue: int = 4,
        max_history: int = 200,
        inline: bool = False,
        per_tenant: int = 2,
        state_path: Path | None = None,
        max_queue_bytes: int = 150 * 1024 * 1024,
    ) -> None:
        self._per_tenant = max(per_tenant, 1)  # queued + running jobs of one tenant
        self._queue: queue.Queue[tuple[Job, Callable[[], int]]] = queue.Queue(max_queue)
        self._jobs: OrderedDict[str, Job] = OrderedDict()
        self._max_history = max_history
        self._inline = inline  # tests: run in the caller, no thread
        self._lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self._state_path = state_path
        self._max_queue_bytes = max_queue_bytes
        self._queued_bytes = 0
        self._closing = False
        if state_path is not None:
            self._load()

    def _load(self) -> None:
        assert self._state_path is not None
        try:
            rows = json.loads(self._state_path.read_text("utf-8"))["jobs"]
            loaded = [Job(**{**r, "size": 0}) for r in rows]
        except FileNotFoundError:
            return
        except (OSError, ValueError, KeyError, TypeError):
            log.warning("job state file unreadable; starting with no job history")
            return
        changed = False
        for job in loaded[-self._max_history :]:
            if job.status in ("queued", "running"):
                job.status, job.error = "interrupted", INTERRUPTED_MESSAGE
                job.finished = time.time()
                changed = True
            job.event.set()
            self._jobs[job.job_id] = job
        if changed:
            self._save()

    def _save(self) -> None:
        """Atomically write job metadata (no document content). Caller need not hold the lock."""
        if self._state_path is None:
            return
        with self._lock:
            payload = json.dumps({"jobs": [j.to_json() for j in self._jobs.values()]})
            # unique name: another process sharing the directory must not interleave
            tmp = self._state_path.with_suffix(
                f".{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
            )
            try:
                self._state_path.parent.mkdir(parents=True, exist_ok=True)
                with open(tmp, "w", encoding="utf-8") as handle:
                    handle.write(payload)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp, self._state_path)
                fsync_dir(self._state_path.parent)
            except OSError:
                tmp.unlink(missing_ok=True)
                log.warning("could not persist job state", exc_info=True)

    def _ensure_worker(self) -> None:
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(
                target=self._loop, name="ingest", daemon=True
            )
            self._worker.start()

    def submit(
        self,
        tenant: str,
        doc_id: str,
        work: Callable[[], int],
        variant: str = "",
        size: int = 0,
    ) -> Job:
        """Queue ``work`` (returns the chunk count). Reuses an unfinished job for the same document.

        ``size`` is the number of bytes ``work`` keeps alive while queued."""
        with self._lock:
            if self._closing:
                raise ShuttingDownError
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
            job = Job(uuid.uuid4().hex, tenant, doc_id, variant, size=size)
            if self._inline:
                self._remember(job)
            else:
                if self._queued_bytes + size > self._max_queue_bytes:
                    raise QueueFullError
                try:
                    self._queue.put_nowait((job, work))
                except queue.Full:
                    raise QueueFullError from None
                self._queued_bytes += size
                self._remember(job)
        self._save()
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
        with self._lock:
            if job.status == "interrupted":  # shutdown got there first
                self._release(job)
                return
            job.status = "running"
            self._release(job)  # bytes now belong to the running work, not the queue
        self._save()
        try:
            chunks = work()
            outcome: tuple[str, int | None, str | None] = ("done", chunks, None)
        except Exception:  # noqa: BLE001 - never keep exception text
            outcome = ("failed", None, "ingest_failed")
        with self._lock:
            if job.status == "running":  # not already marked interrupted
                job.status, job.chunks, job.error = outcome
            job.finished = time.time()
        self._save()
        job.event.set()

    def _release(self, job: Job) -> None:
        self._queued_bytes -= job.size
        job.size = 0

    def _loop(self) -> None:
        while True:
            job, work = self._queue.get()
            self._run(job, work)
            del work  # drop the closure (and its PDF bytes) before blocking again
            self._queue.task_done()

    def wait_for(self, job: Job, timeout: float) -> bool:
        """Block until ``job`` finishes (any final status); False on timeout."""
        return job.event.wait(timeout)

    def shutdown(self, wait_s: float) -> None:
        """Stop accepting jobs, give running work ``wait_s`` seconds, mark the rest ``interrupted``."""
        with self._lock:
            self._closing = True
        self.wait_idle(wait_s)
        with self._lock:
            for job in self._jobs.values():
                if job.status in ("queued", "running"):
                    job.status, job.error = "interrupted", INTERRUPTED_MESSAGE
                    job.finished = time.time()
                    job.event.set()
        self._save()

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
