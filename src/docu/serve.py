"""Process entry point: ``python -m docu.serve`` (extras ``service``, ``models``, ``parse``).

Environment (see ``docu.service``): ``DOCU_API_KEYS`` (required), ``DOCU_DATA_DIR``
(index directory, default ``./data``), ``PORT`` (default 8080), ``PRIVACY_MODE``,
``LLM_GATEWAY_URL``, ``LLM_GATEWAY_KEY``, ``LLM_MODEL``. One worker only: the
models live in this process and the index is guarded by a single lock.
"""

from __future__ import annotations

import logging
import os
import tempfile
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Any, TypeVar
from urllib.parse import urlsplit

from . import _env  # noqa: F401  (must run before numpy is imported)
from .adapter import QueryAdapter
from .answer_cache import AnswerCache
from .chunking import Chunk, chunk_blocks
from .cpu import usable_cpus
from .generation import OpenAICompatibleGenerator
from .jobs import JobRunner
from .ops import InferenceThread, RateLimiter
from .pipeline import (
    Embedder,
    HybridIndex,
    Persister,
    Reranker,
    RetrievalConfig,
    Retriever,
    remove_stale_tmp,
)
from .service import (
    SEARCH_RESULTS,
    Ingestor,
    ServiceState,
    create_app,
    settings_from_env,
)
from .shards import ShardedIndex

CHUNK_SIZE = 512
CHUNK_OVERLAP = 64
EMBED_BATCH = (
    2  # ~0.2 s per 512-word chunk at any batch size, so small batches are free
)

T = TypeVar("T")


def make_ingestor(
    embedder: Embedder,
    run: Callable[[Callable[[], Any]], Any] | None = None,
    batch: int = EMBED_BATCH,
) -> Ingestor:
    """Parse, chunk and embed an uploaded PDF.

    Embedding goes through ``run`` in small batches (the inference executor), so
    queries queued meanwhile are served between batches instead of waiting for the
    whole document.
    """

    def direct(work: Callable[[], Any]) -> Any:
        return work()

    submit: Callable[[Callable[[], Any]], Any] = run or direct

    def ingest(
        data: bytes, filename: str, doc_id: str
    ) -> tuple[list[Chunk], list[list[float]]]:
        from .parse import parse_pdf

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "upload.pdf"
            path.write_bytes(data)
            blocks = parse_pdf(path, max_pages=1000, timeout_s=3600)
        chunks = chunk_blocks(
            blocks,
            doc_id=doc_id,
            size=CHUNK_SIZE,
            overlap=CHUNK_OVERLAP,
            count_tokens=lambda text: len(text.split()),
        )
        vectors: list[list[float]] = []
        for start in range(0, len(chunks), batch):
            texts = [c.text for c in chunks[start : start + batch]]
            vectors.extend(submit(partial(embedder.embed_documents, texts)))
        return chunks, vectors

    return ingest


def _background(executor: Any) -> Callable[[Callable[[], Any]], Any]:
    """Low-priority submit when the executor has one (ingest yields to queries)."""
    return getattr(executor, "submit_background", executor.submit)  # type: ignore[no-any-return]


def check_gateway_transport(url: str, env: dict[str, str]) -> None:
    """The gateway receives the bearer key and permission-filtered excerpts: use TLS.

    Plain ``http`` is only accepted for loopback hosts (a local model server) or with
    ``DOCU_ALLOW_INSECURE_GATEWAY=1`` (e.g. a mesh that already encrypts the hop).
    """
    parsed = urlsplit(url)
    if parsed.scheme == "https":
        return
    if parsed.hostname in {"localhost", "127.0.0.1", "::1"}:
        return
    if env.get("DOCU_ALLOW_INSECURE_GATEWAY") == "1":
        return
    raise SystemExit(
        "LLM_GATEWAY_URL must use https (set DOCU_ALLOW_INSECURE_GATEWAY=1 to allow "
        "plain http on a trusted network)"
    )


def build_state(
    env: dict[str, str],
    embedder: Embedder,
    reranker: Reranker | None,
    ingestor: Ingestor | None = None,
    executor: ThreadPoolExecutor | InferenceThread | None = None,
    embedder_id: str = "",
    vector_matmul: Callable[..., Any] | None = None,
) -> ServiceState:
    settings = settings_from_env(env)
    if not settings["api_keys"]:
        raise SystemExit("DOCU_API_KEYS is required")
    data_dir = Path(env.get("DOCU_DATA_DIR", "data"))
    remove_stale_tmp(data_dir)  # half-written files of a crashed save (can be GBs)
    sharded = env.get("DOCU_SHARD_BY_TENANT", "") == "1"
    has_flat = (data_dir / "meta.json").exists()
    has_shards = ShardedIndex.exists(data_dir)
    if (sharded and has_flat) or (not sharded and has_shards):
        raise SystemExit(
            "the data directory holds a "
            + ("single" if has_flat else "tenant-sharded")
            + " index but DOCU_SHARD_BY_TENANT is "
            + ("on" if sharded else "off")
            + ": re-ingest or change the setting"
        )
    index: HybridIndex | ShardedIndex
    dtype = env.get("DOCU_VECTOR_DTYPE", "float32")
    if dtype not in {"float32", "float16"}:
        raise SystemExit("DOCU_VECTOR_DTYPE must be float32 or float16")
    if sharded:
        index = (
            ShardedIndex.load(data_dir, dtype) if has_shards else ShardedIndex(dtype)
        )
    else:
        index = HybridIndex.load(data_dir, dtype) if has_flat else HybridIndex(dtype)
    if len(index) and index.embedder_id != embedder_id:
        # Same dimension, different model: searches would silently be wrong.
        raise SystemExit(
            f"index was built with embedder {index.embedder_id or '<unknown>'!r} but the "
            f"service uses {embedder_id!r}: re-ingest the documents or set DOCU_EMBED_MODEL"
        )
    index.embedder_id = embedder_id
    index.warm()  # build BM25 at start-up, not at the first user's query
    persister = Persister(index, data_dir, embedder_id)
    generator: Any = None
    if settings["gateway_enabled"]:
        if not settings["gateway_key"] or not settings["llm_model"]:
            raise SystemExit(
                "LLM_GATEWAY_KEY and LLM_MODEL are required with the gateway"
            )
        check_gateway_transport(settings["gateway_url"], env)
        generator = OpenAICompatibleGenerator(
            settings["gateway_url"],
            settings["llm_model"],
            settings["gateway_key"],
            timeout=settings["llm_timeout"],
        )
    return ServiceState(
        index=index,
        retriever=Retriever(
            index,
            embedder,
            reranker,
            RetrievalConfig(
                cache_size=settings["cache_size"],
                # the retriever returns at most top_k hits: it must reach the number of
                # contexts given to the LLM (DOCU_ANSWER_CONTEXTS), /v1/search still shows 5
                top_k=max(SEARCH_RESULTS, settings["answer_contexts"]),
                rerank_n=int(env.get("DOCU_RERANK_N", "6")),
                skip_rerank_when_agree=env.get("DOCU_RERANK_ALWAYS", "") != "1",
                rank_prior_weight=float(env.get("DOCU_RERANK_PRIOR", "4.0")),
            ),
            vector_matmul=vector_matmul,
            query_transform=load_query_adapter(env, embedder),
        ),
        api_keys=settings["api_keys"],
        generator=generator,
        ingestor=ingestor
        if ingestor is not None
        else make_ingestor(
            embedder,
            (lambda work: _background(executor)(work).result()) if executor else None,
            batch=max(1, int(env.get("DOCU_EMBED_BATCH", str(EMBED_BATCH)))),
        ),
        persist=persister.save_now,
        snapshot=persister.prepare,
        executor=executor,
        limiter=RateLimiter(settings["rate_limit_rps"], settings["rate_limit_burst"]),
        auth_fail_limiter=RateLimiter(
            settings["auth_fail_rps"], settings["auth_fail_burst"]
        ),
        trust_proxy=settings["trust_proxy"],
        metrics_token=settings["metrics_token"],
        answer_contexts=max(1, settings["answer_contexts"]),
        answer_cache=AnswerCache(max(0, int(env.get("DOCU_ANSWER_CACHE_SIZE", "256")))),
        llm_slots=threading.BoundedSemaphore(settings["llm_concurrency"]),
        llm_wait_s=settings["llm_timeout"],
        jobs=JobRunner(
            per_tenant=settings["ingest_queue_per_tenant"],
            state_path=data_dir / "jobs.json",
            max_queue_bytes=settings["queue_bytes"],
        ),
        wait_timeout_s=settings["wait_timeout_s"],
        shutdown_wait_s=settings["shutdown_wait_s"],
    )


def load_query_adapter(
    env: dict[str, str] | os._Environ[str], embedder: Embedder
) -> QueryAdapter | None:
    """``DOCU_QUERY_ADAPTER=path/to/adapter.npy`` (see ``bench.adapter_train``): a map
    trained for the corpus and the embedder in use; refuse a mismatched file rather
    than silently degrade retrieval."""
    path = env.get("DOCU_QUERY_ADAPTER", "")
    if not path:
        return None
    adapter = QueryAdapter.load(Path(path))
    probe = embedder.embed_query("kiểm tra")
    if len(probe) != adapter.dim:
        raise SystemExit(
            f"DOCU_QUERY_ADAPTER is {adapter.dim}-dim but the embedder returns "
            f"{len(probe)}-dim vectors: it was trained for another embedder"
        )
    return adapter


def make_reranker(
    env: dict[str, str] | os._Environ[str],
) -> Reranker | None:  # pragma: no cover - loads a model
    if env.get("DOCU_RERANK") != "1":
        return None
    from .models import RERANK_MODEL, CrossEncoderReranker, WindowedReranker

    reranker: Reranker = CrossEncoderReranker(
        env.get("DOCU_RERANK_MODEL") or RERANK_MODEL
    )
    window = int(env.get("DOCU_RERANK_WINDOW", "0"))
    return WindowedReranker(reranker, window) if window > 0 else reranker


def main() -> None:  # pragma: no cover - loads models and starts a server
    import uvicorn

    from .models import (
        EMBED_MODEL,
        SentenceEmbedder,
        torch_matmul,
    )

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    import torch

    threads = int(os.environ.get("DOCU_TORCH_THREADS", str(usable_cpus())))

    def init_thread() -> None:
        torch.set_num_threads(threads)  # per-thread setting: do it where inference runs

    executor = InferenceThread(initializer=init_thread)

    model_name = os.environ.get("DOCU_EMBED_MODEL", EMBED_MODEL)

    def build() -> ServiceState:
        embedder = SentenceEmbedder(model_name)
        return build_state(
            dict(os.environ),
            embedder,
            # Opt-in: with the dense model the cross-encoder measured no gain
            # (docs/benchmarks, round 16) and costs ~150 ms per query.
            make_reranker(os.environ),
            executor=executor,
            embedder_id=model_name,
            # The vector product runs on the inference thread with PyTorch: NumPy's
            # BLAS threads would fight the embedder for cores (round 18).
            vector_matmul=torch_matmul,
        )

    # Load and warm the models in the inference thread itself.
    state = executor.submit(build).result()
    uvicorn.run(
        create_app(state),
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8080")),
        workers=1,
        log_level="info",
        # open ?wait=true requests must not hold up the lifespan shutdown (job drain)
        timeout_graceful_shutdown=5,
        access_log=False,  # access logs would carry nothing sensitive, but keep it quiet
    )


if __name__ == "__main__":  # pragma: no cover
    main()
