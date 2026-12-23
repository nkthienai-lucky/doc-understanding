"""HTTP service around :mod:`docu.pipeline` (optional extra ``service``).

* Auth: ``Authorization: Bearer <key>``; keys come from ``DOCU_API_KEYS`` (JSON
  ``{"<key>": {"tenant": "t", "groups": ["g"], "ingest": false}}``). The tenant
  and groups of the key, never anything in the request body, decide what a
  caller may read (ADR-005).
* ``/v1/answer`` calls the LLM only through the OpenAI-compatible gateway
  (ADR-004) and only when ``PRIVACY_MODE=gateway`` and ``LLM_GATEWAY_URL`` are
  set; otherwise it answers 503. Query text is never logged.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Annotated, Any, NoReturn, TypeVar

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from .answer_cache import AnswerCache, CachedAnswer, SingleFlight
from .chunking import Chunk
from .corpus import fingerprint_bytes
from .generation import ABSTAIN, build_messages, parse_answer
from .jobs import JobRunner, QueueFullError, ShuttingDownError
from .ops import InferenceThread, Metrics, RateLimiter, RWLock
from .pipeline import DocumentRecord, HybridIndex, Principal, Retriever
from .shards import ShardedIndex
from .synth import Generator

SEARCH_RESULTS = (
    5  # hits shown by /v1/search (the retriever may fetch more for /v1/answer)
)
MAX_LLM_TIMEOUT_S = 120.0  # the HTTP transport rejects anything longer
log = logging.getLogger("docu.service")

MAX_QUERY_CHARS = 1000
DEFAULT_MAX_UPLOAD_BYTES = 50 * 1024 * 1024

Ingestor = Callable[[bytes, str, str], tuple[list[Chunk], list[list[float]]]]
"""``(pdf_bytes, filename, doc_id) -> (chunks, vectors)``."""


@dataclass(frozen=True)
class ApiKey:
    tenant: str
    groups: frozenset[str] = frozenset()
    ingest: bool = False

    @property
    def principal(self) -> Principal:
        return Principal(self.tenant, self.groups)


MIN_KEY_CHARS = 24
LEGACY_MIN_KEY_CHARS = 16


def load_api_keys(raw: str | None, allow_short: bool = False) -> dict[str, ApiKey]:
    """Parse ``DOCU_API_KEYS``; keys are stored only as SHA-256 digests.

    Keys need ``MIN_KEY_CHARS``; ``allow_short`` (``DOCU_ALLOW_SHORT_KEYS=1``) keeps
    running keys of 16-23 characters, with a warning, until they are rotated.
    """
    if not raw:
        return {}
    keys: dict[str, ApiKey] = {}
    for key, spec in json.loads(raw).items():
        if len(key) < (LEGACY_MIN_KEY_CHARS if allow_short else MIN_KEY_CHARS):
            raise ValueError(
                f"API keys must be at least {MIN_KEY_CHARS} characters "
                f"(DOCU_ALLOW_SHORT_KEYS=1 keeps {LEGACY_MIN_KEY_CHARS}-"
                f"{MIN_KEY_CHARS - 1} for rotation)"
            )
        if len(key) < MIN_KEY_CHARS:
            log.warning(
                "API key for tenant %s is shorter than %d characters "
                "(DOCU_ALLOW_SHORT_KEYS=1): rotate it",
                spec["tenant"],
                MIN_KEY_CHARS,
            )
        keys[hashlib.sha256(key.encode()).hexdigest()] = ApiKey(
            tenant=str(spec["tenant"]),
            groups=frozenset(map(str, spec.get("groups", []))),
            ingest=bool(spec.get("ingest", False)),
        )
    return keys


T = TypeVar("T")


@dataclass
class ServiceState:
    index: HybridIndex | ShardedIndex
    retriever: Retriever
    api_keys: dict[str, ApiKey]
    generator: Generator | None = None
    ingestor: Ingestor | None = None
    max_upload_bytes: int = DEFAULT_MAX_UPLOAD_BYTES
    persist: Callable[[], None] | None = None
    # Two-phase save: called under the write lock, returns the slow writer to run after
    # the lock is released (see ``Persister``). Without it ``persist`` runs under the
    # shared read lock: still consistent, and searches are not blocked.
    snapshot: Callable[[], Callable[[], None]] | None = None
    rw: RWLock = field(default_factory=RWLock)
    # One long-lived inference thread: torch ran ~1.5-2x slower in short-lived
    # pool threads (each pays its own OpenMP warm-up), see docs/benchmarks.
    executor: ThreadPoolExecutor | InferenceThread | None = None
    limiter: RateLimiter = field(default_factory=lambda: RateLimiter(0.0, 1))
    # Wrong-key attempts (401) per client address; valid keys never touch it.
    auth_fail_limiter: RateLimiter = field(default_factory=lambda: RateLimiter(1.0, 10))
    trust_proxy: bool = False  # read X-Forwarded-For only behind a proxy that sets it
    metrics: Metrics = field(default_factory=Metrics)
    metrics_token: str = ""
    answer_contexts: int = 5
    answer_cache: AnswerCache = field(default_factory=lambda: AnswerCache(0))
    single_flight: SingleFlight = field(default_factory=SingleFlight)
    # Bounds concurrent LLM calls so a slow gateway cannot exhaust the worker pool
    # (and with it /healthz and /v1/search); a full gate answers 503 at once.
    llm_slots: threading.BoundedSemaphore = field(
        default_factory=lambda: threading.BoundedSemaphore(8)
    )
    llm_wait_s: float = 60.0
    jobs: JobRunner = field(default_factory=JobRunner)
    wait_timeout_s: float = 300.0  # ?wait=true: how long a request waits for its job
    shutdown_wait_s: float = 25.0  # grace for running jobs on SIGTERM

    def run(self, work: Callable[[], T]) -> T:
        if self.executor is None:
            return work()
        return self.executor.submit(work).result()


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=MAX_QUERY_CHARS)


class HitOut(BaseModel):
    chunk_id: str
    doc_id: str
    page_start: int
    page_end: int
    section: str | None
    score: float
    text: str


class SearchResponse(BaseModel):
    hits: list[HitOut]
    cache_hit: bool
    reranked: bool
    stage_ms: dict[str, float]
    index_version: str


class AnswerResponse(BaseModel):
    answer: str
    abstained: bool
    citations: list[HitOut]


def doc_id_for(tenant: str, data: bytes) -> str:
    """Content hash namespaced by tenant: two tenants uploading the same file must
    never share (or overwrite) one document record."""
    return fingerprint_bytes(tenant.encode() + b"\x00" + data)[:16]


class JobOut(BaseModel):
    job_id: str
    doc_id: str
    status: str
    chunks: int | None = None
    error: str | None = None
    index_version: str | None = None


class AclBody(BaseModel):
    acl_groups: list[Annotated[str, Field(max_length=128)]] = Field(max_length=100)
    # An empty ACL makes the document readable by the whole tenant. It must be asked
    # for explicitly so that a typo (``[" "]``) cannot widen access by accident.
    tenant_wide: bool = False


MAX_ACL_GROUPS = 100  # same bounds as ``AclBody``
MAX_GROUP_CHARS = 128


def parse_groups(items: list[str], tenant_wide: bool) -> frozenset[str]:
    if len(items) > MAX_ACL_GROUPS or any(len(g) > MAX_GROUP_CHARS for g in items):
        raise HTTPException(422, "too many groups or group name too long")
    if any(not g.strip() or "," in g for g in items):
        raise HTTPException(422, "blank or comma-containing group name")
    groups = frozenset(g.strip() for g in items)
    if not groups and not tenant_wide:
        raise HTTPException(
            422, "empty acl_groups makes the document tenant-wide: set tenant_wide"
        )
    if groups and tenant_wide:
        raise HTTPException(422, "tenant_wide excludes acl_groups")
    return groups


class DocumentOut(BaseModel):
    doc_id: str
    chunks: int
    index_version: str


def _hit_out(hit: Any, rank: int) -> HitOut:
    chunk = hit.chunk
    return HitOut(
        chunk_id=chunk.chunk_id,
        doc_id=chunk.doc_id,
        page_start=chunk.page_start,
        page_end=chunk.page_end,
        section=chunk.section,
        score=float(hit.score),
        text=chunk.text,
    )


def get_caller(request: Request) -> ApiKey:
    state: ServiceState = request.app.state.docu
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        _reject(request, state, "missing bearer token")
    digest = hashlib.sha256(token.encode()).hexdigest()
    for known, key in state.api_keys.items():
        if hmac.compare_digest(known, digest):
            allowed, retry = state.limiter.allow(known)
            if not allowed:
                state.metrics.observe_rate_limited()
                raise HTTPException(
                    429,
                    "rate limit exceeded",
                    headers={"Retry-After": str(max(1, round(retry)))},
                )
            return key
    _reject(request, state, "invalid API key")


def _client_address(request: Request, trust_proxy: bool) -> str:
    if trust_proxy:
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        if forwarded:
            return forwarded[:64]
    return request.client.host if request.client else "unknown"


def _reject(request: Request, state: ServiceState, detail: str) -> NoReturn:
    """401, or 429 once this client has failed too often (key guessing)."""
    allowed, retry = state.auth_fail_limiter.allow(
        _client_address(request, state.trust_proxy)
    )
    if not allowed:
        state.metrics.observe_rate_limited()
        raise HTTPException(
            429,
            "too many failed authentication attempts",
            headers={"Retry-After": str(max(1, round(retry)))},
        )
    raise HTTPException(401, detail)


Caller = Annotated[ApiKey, Depends(get_caller)]


def create_app(state: ServiceState) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await run_in_threadpool(state.jobs.shutdown, state.shutdown_wait_s)

    app = FastAPI(
        title="doc-understanding", docs_url=None, redoc_url=None, lifespan=lifespan
    )
    app.state.docu = state
    state.retriever.read_lock = state.rw.read

    @app.middleware("http")
    async def limit_body(request: Request, call_next: Callable[..., Any]) -> Any:
        # Starlette parses a body before authentication runs, so an anonymous caller
        # could make the service spool a huge upload. Refuse by declared length first
        # (a chunked body without Content-Length is the reverse proxy's job to bound).
        is_upload = request.url.path == "/v1/documents" and request.method == "POST"
        limit = state.max_upload_bytes + 1_000_000 if is_upload else 1_000_000
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > limit:
            state.metrics.observe_request("body-too-large", 413)
            return JSONResponse({"detail": "request body too large"}, status_code=413)
        return await call_next(request)

    @app.middleware("http")
    async def count_requests(request: Request, call_next: Callable[..., Any]) -> Any:
        response = await call_next(request)
        route = request.scope.get("route")
        path = getattr(route, "path", "unmatched")  # template, never the raw URL
        state.metrics.observe_request(f"{request.method} {path}", response.status_code)
        return response

    @app.get("/metrics", response_class=PlainTextResponse)
    def metrics(request: Request) -> str:
        if not state.metrics_token:
            raise HTTPException(404, "not found")
        header = request.headers.get("authorization", "")
        supplied = header[7:] if header.lower().startswith("bearer ") else ""
        if not hmac.compare_digest(supplied.encode(), state.metrics_token.encode()):
            raise HTTPException(401, "invalid token")
        with state.rw.read():
            return state.metrics.render(len(state.index))

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:  # async: never queues behind a busy pool
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz() -> JSONResponse:
        with state.rw.read():
            chunks = len(state.index)
            body = {
                "status": "ready" if chunks else "empty",
                "chunks": chunks,
                "index_version": state.index.index_version,
                "generation": state.generator is not None,
            }
        return JSONResponse(body, status_code=200 if chunks else 503)

    @app.post("/v1/search", response_model=SearchResponse)
    def search(body: SearchRequest, who: Caller) -> SearchResponse:
        start = time.perf_counter()

        result = state.retriever.retrieve(body.query, who.principal, run=state.run)
        with state.rw.read():
            version = state.index.index_version
        elapsed_ms = (time.perf_counter() - start) * 1000
        state.metrics.observe_search(elapsed_ms, result.cache_hit, result.reranked)
        log.info(
            "search tenant=%s hits=%d cache=%s ms=%.0f",
            who.tenant,
            len(result.hits),
            result.cache_hit,
            elapsed_ms,
        )
        return SearchResponse(
            hits=[
                _hit_out(h, i) for i, h in enumerate(result.hits[:SEARCH_RESULTS], 1)
            ],
            cache_hit=result.cache_hit,
            reranked=result.reranked,
            stage_ms={k: round(v, 1) for k, v in result.stage_ms.items()},
            index_version=version,
        )

    def answer_key(query: str, principal: Principal, model: str) -> tuple[str, ...]:
        with (
            state.rw.read()
        ):  # index_version walks the documents: never outside the lock
            base = state.retriever.cache_key(query, principal)
        return (*base, model, str(state.answer_contexts))

    def lookup_answer(
        key: tuple[str, ...], principal: Principal, count: bool = True
    ) -> CachedAnswer | None:
        if not state.answer_cache.size:  # disabled: no lookup, no hit/miss counters
            return None
        cached = state.answer_cache.get(
            key, lambda ids: set(ids) <= state.retriever.readable_doc_ids(principal)
        )
        if count:
            state.metrics.observe_answer_cache(cached is not None)
        return cached

    def cached_response(cached: CachedAnswer) -> AnswerResponse:
        return AnswerResponse(
            answer=cached.answer,
            abstained=False,
            citations=[c for c in cached.citations if isinstance(c, HitOut)],
        )

    def remember(key: tuple[str, ...], text: str, citations: list[HitOut]) -> None:
        state.answer_cache.put(
            key,
            CachedAnswer(
                text, False, tuple(citations), frozenset(c.doc_id for c in citations)
            ),
        )

    @app.post("/v1/answer", response_model=AnswerResponse)
    def answer(body: SearchRequest, who: Caller) -> AnswerResponse:
        generator = state.generator
        if generator is None:
            raise HTTPException(503, "generation is disabled (PRIVACY_MODE/gateway)")
        principal = who.principal
        key = answer_key(body.query, principal, str(getattr(generator, "model", "")))
        cached = lookup_answer(key, principal)
        if cached is not None:
            return cached_response(cached)

        # Identical questions arriving together share one LLM call: followers wait for
        # the leader, then read the cache; if it stored nothing they ask on their own.
        leader, flight = state.single_flight.begin(key)
        try:
            if not leader:
                flight.wait(state.llm_wait_s)
                cached = lookup_answer(key, principal, count=False)
                if cached is not None:
                    return cached_response(cached)
            result = state.retriever.retrieve(body.query, principal, run=state.run)
            hits = result.hits[: state.answer_contexts]
            if not hits:
                return AnswerResponse(answer=ABSTAIN, abstained=True, citations=[])
            if not state.llm_slots.acquire(blocking=False):
                state.metrics.observe_generation("rejected")
                raise HTTPException(
                    503, "too many concurrent generations", headers={"Retry-After": "1"}
                )
            try:
                raw = generator.generate(build_messages(body.query, hits))
            except Exception as error:  # noqa: BLE001 - never leak provider detail
                state.metrics.observe_generation("error")
                log.warning("generation failed: %s", type(error).__name__)
                raise HTTPException(502, "generation provider failed") from None
            finally:
                state.llm_slots.release()
            parsed = parse_answer(raw, len(hits))
            if parsed.abstained or parsed.invalid_cited or not parsed.cited:
                return AnswerResponse(answer=ABSTAIN, abstained=True, citations=[])
            citations = [_hit_out(hits[i - 1], i) for i in parsed.cited]
            remember(key, parsed.text, citations)
            return AnswerResponse(
                answer=parsed.text, abstained=False, citations=citations
            )
        finally:
            if leader:
                state.single_flight.end(key, flight)

    def sse(event: str, data: dict[str, Any]) -> str:
        return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

    sse_headers = {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}

    @app.post("/v1/answer/stream")
    def answer_stream(body: SearchRequest, who: Caller) -> StreamingResponse:
        """Two-beat answer: ``sources`` as soon as retrieval ends, then ``token``
        deltas, then ``done`` with the validated answer and citations. A repeated
        question is replayed from the answer cache (``sources`` then ``done``)."""
        generator = state.generator
        if generator is None or not hasattr(generator, "stream"):
            raise HTTPException(503, "generation is disabled (PRIVACY_MODE/gateway)")
        principal = who.principal
        # Same key and entry format as /v1/answer, so the two endpoints share entries.
        key = answer_key(body.query, principal, str(getattr(generator, "model", "")))
        cached = lookup_answer(key, principal)
        if cached is not None:
            cited = [c for c in cached.citations if isinstance(c, HitOut)]

            def replay() -> Iterator[str]:
                yield sse(
                    "sources",
                    {"hits": [c.model_dump() for c in cited], "stage_ms": {}},
                )
                yield sse(
                    "done",
                    {
                        "answer": cached.answer,
                        "abstained": False,
                        "citations": [c.model_dump() for c in cited],
                    },
                )

            return StreamingResponse(
                replay(), media_type="text/event-stream", headers=sse_headers
            )

        result = state.retriever.retrieve(body.query, principal, run=state.run)
        hits = result.hits[: state.answer_contexts]

        def events() -> Iterator[str]:
            yield sse(
                "sources",
                {
                    "hits": [
                        _hit_out(h, i).model_dump() for i, h in enumerate(hits, 1)
                    ],
                    "stage_ms": {k: round(v, 1) for k, v in result.stage_ms.items()},
                },
            )
            if not hits:
                yield sse(
                    "done", {"answer": ABSTAIN, "abstained": True, "citations": []}
                )
                return
            if not state.llm_slots.acquire(blocking=False):
                state.metrics.observe_generation("rejected")
                yield sse("error", {"detail": "too many concurrent generations"})
                return
            parts: list[str] = []
            try:
                for delta in generator.stream(build_messages(body.query, hits)):
                    parts.append(delta)
                    yield sse("token", {"text": delta})
            except Exception as error:  # noqa: BLE001 - never leak provider detail
                state.metrics.observe_generation("error")
                log.warning("generation stream failed: %s", type(error).__name__)
                yield sse("error", {"detail": "generation provider failed"})
                return
            finally:
                state.llm_slots.release()
            parsed = parse_answer("".join(parts), len(hits))
            if parsed.abstained or parsed.invalid_cited or not parsed.cited:
                yield sse(
                    "done", {"answer": ABSTAIN, "abstained": True, "citations": []}
                )
                return
            citations = [_hit_out(hits[i - 1], i) for i in parsed.cited]
            remember(key, parsed.text, citations)
            yield sse(
                "done",
                {
                    "answer": parsed.text,
                    "abstained": False,
                    "citations": [c.model_dump() for c in citations],
                },
            )

        return StreamingResponse(
            events(), media_type="text/event-stream", headers=sse_headers
        )

    @app.post("/v1/documents", response_model=None)
    def add_document(
        who: Caller,
        file: Annotated[UploadFile, File()],
        acl_groups: Annotated[str, Form()] = "",
        wait: bool = False,
    ) -> Any:
        if not who.ingest:
            raise HTTPException(403, "this key may not ingest documents")
        if state.ingestor is None:
            raise HTTPException(503, "ingestion is not configured")
        data = file.file.read(state.max_upload_bytes + 1)
        if len(data) > state.max_upload_bytes:
            raise HTTPException(413, "file too large")
        if not data.startswith(b"%PDF-"):
            raise HTTPException(422, "only PDF files are accepted")
        doc_id = doc_id_for(who.tenant, data)
        filename = file.filename or "document.pdf"
        # No acl_groups field at all is the documented default (whole tenant); a value
        # that parses to no group (",", " ") is a mistake, not a request.
        groups = (
            parse_groups(acl_groups.split(","), False)
            if acl_groups.strip()
            else frozenset()
        )
        ingestor = state.ingestor

        def work() -> int:
            chunks, vectors = ingestor(data, filename, doc_id)
            record = DocumentRecord(doc_id, who.tenant, "v1", groups)
            with state.rw.write():
                state.index.add_document(record, chunks, vectors)
                flush = _begin_persist()
            flush()
            return len(chunks)

        try:
            job = state.jobs.submit(
                who.tenant,
                doc_id,
                work,
                variant=",".join(sorted(groups)),
                size=len(data),
            )
        except QueueFullError:
            raise HTTPException(
                429, "ingestion queue is full", headers={"Retry-After": "30"}
            ) from None
        except ShuttingDownError:
            raise HTTPException(
                503, "service is shutting down", headers={"Retry-After": "30"}
            ) from None
        if wait and state.jobs.wait_for(job, state.wait_timeout_s):
            # same queue and limits as an async upload; the request only waits for it
            if job.status == "done":
                with state.rw.read():
                    version = state.index.index_version
                return DocumentOut(
                    doc_id=doc_id, chunks=job.chunks or 0, index_version=version
                )
            if job.status == "interrupted":
                raise HTTPException(503, job.error or "ingestion interrupted")
            raise HTTPException(500, "ingestion failed")
        return JSONResponse(_job_out(job).model_dump(), status_code=202)

    def _begin_persist() -> Callable[[], None]:
        """Call under the write lock; run the returned callable after releasing it."""
        if state.snapshot is not None:
            return state.snapshot()
        persist = state.persist
        if persist is None:
            return lambda: None

        def legacy() -> None:
            with state.rw.read():
                persist()

        return legacy

    def _job_out(job: Any) -> JobOut:
        version = None
        if job.status == "done":
            with state.rw.read():
                version = state.index.index_version
        return JobOut(
            job_id=job.job_id,
            doc_id=job.doc_id,
            status=job.status,
            chunks=job.chunks,
            error=job.error,
            index_version=version,
        )

    @app.get("/v1/jobs/{job_id}", response_model=JobOut)
    def get_job(job_id: str, who: Caller) -> JobOut:
        job = state.jobs.get(job_id, who.tenant)
        if job is None:
            raise HTTPException(404, "unknown job")
        return _job_out(job)

    @app.put("/v1/documents/{doc_id}/acl", response_model=DocumentOut)
    def update_acl(doc_id: str, body: AclBody, who: Caller) -> DocumentOut:
        if not who.ingest:
            raise HTTPException(403, "this key may not change document access")
        with state.rw.write():
            record = state.index.record(doc_id)
            if record is None or record.tenant != who.tenant:
                raise HTTPException(404, "unknown document")
            groups = parse_groups(body.acl_groups, body.tenant_wide)
            state.index.set_acl(doc_id, groups)
            flush = _begin_persist()
            chunks = sum(1 for c in state.index.all_chunks() if c.doc_id == doc_id)
            out = DocumentOut(
                doc_id=doc_id, chunks=chunks, index_version=state.index.index_version
            )
        flush()  # slow disk write outside the lock; the response waits for it
        return out

    @app.delete("/v1/documents/{doc_id}", status_code=204)
    def delete_document(doc_id: str, who: Caller) -> None:
        if not who.ingest:
            raise HTTPException(403, "this key may not delete documents")
        with state.rw.write():
            record = state.index.record(doc_id)
            if record is None or record.tenant != who.tenant:
                raise HTTPException(404, "unknown document")
            state.index.remove_document(doc_id)
            flush = _begin_persist()
        flush()

    return app


def settings_from_env(env: dict[str, str] | None = None) -> dict[str, Any]:
    """Read service settings; generation stays off unless explicitly enabled."""
    e = env if env is not None else dict(os.environ)
    gateway = e.get("PRIVACY_MODE", "strict") == "gateway" and bool(
        e.get("LLM_GATEWAY_URL")
    )
    try:
        llm_timeout = float(e.get("DOCU_LLM_TIMEOUT", "60"))
        llm_concurrency = int(e.get("DOCU_LLM_CONCURRENCY", "8"))
    except ValueError as error:
        raise SystemExit(f"invalid numeric setting: {error}") from None
    if not 0 < llm_timeout <= MAX_LLM_TIMEOUT_S:
        # provider_http refuses larger values, which would fail every generation
        raise SystemExit(
            f"DOCU_LLM_TIMEOUT must be in (0, {MAX_LLM_TIMEOUT_S}] seconds"
        )
    if llm_concurrency < 1:
        raise SystemExit("DOCU_LLM_CONCURRENCY must be at least 1")
    return {
        "llm_concurrency": llm_concurrency,
        "api_keys": load_api_keys(
            e.get("DOCU_API_KEYS"), e.get("DOCU_ALLOW_SHORT_KEYS") == "1"
        ),
        "auth_fail_rps": float(e.get("DOCU_AUTH_FAIL_RPS", "1")),
        "auth_fail_burst": int(e.get("DOCU_AUTH_FAIL_BURST", "10")),
        "trust_proxy": e.get("DOCU_TRUST_PROXY") == "1",
        "ingest_queue_per_tenant": int(e.get("DOCU_INGEST_QUEUE_PER_TENANT", "2")),
        "gateway_enabled": gateway,
        "gateway_url": e.get("LLM_GATEWAY_URL", ""),
        "gateway_key": e.get("LLM_GATEWAY_KEY", ""),
        "llm_model": e.get("LLM_MODEL", ""),
        "cache_size": int(e.get("DOCU_CACHE_SIZE", "1024")),
        "rate_limit_rps": float(e.get("DOCU_RATE_LIMIT_RPS", "10")),
        "rate_limit_burst": int(e.get("DOCU_RATE_LIMIT_BURST", "20")),
        "metrics_token": e.get("DOCU_METRICS_TOKEN", ""),
        "llm_timeout": llm_timeout,
        "answer_contexts": int(e.get("DOCU_ANSWER_CONTEXTS", "5")),
        "wait_timeout_s": float(e.get("DOCU_WAIT_TIMEOUT_S", "300")),
        "shutdown_wait_s": float(e.get("DOCU_SHUTDOWN_WAIT_S", "25")),
        "queue_bytes": int(e.get("DOCU_INGEST_QUEUE_BYTES", str(150 * 1024 * 1024))),
    }


__all__ = [
    "ApiKey",
    "Ingestor",
    "ServiceState",
    "create_app",
    "load_api_keys",
    "settings_from_env",
]
