import json
import time

import pytest
from fastapi.testclient import TestClient

from docu.answer_cache import AnswerCache
from docu.chunking import Chunk
from docu.corpus import strip_accents
from docu.generation import ABSTAIN
from docu.jobs import JobRunner
from docu.pipeline import DocumentRecord, HybridIndex, Principal, Retriever
from docu.service import (
    ServiceState,
    create_app,
    load_api_keys,
    settings_from_env,
)

VOCAB = ["thu", "viec", "nghi", "phep", "luong", "bao", "mat"]
KEY_A = "alice-key-0123456789abcdef"
KEY_HR = "hr-key-0123456789abcdefgh"
KEY_ADMIN = "admin-key-0123456789abcdef"
KEY_T2 = "other-tenant-key-0123456789"


class Bag:
    def _v(self, text):
        words = strip_accents(text).lower().split()
        return [words.count(w) + 0.01 for w in VOCAB]

    def embed_documents(self, texts):
        return [self._v(t) for t in texts]

    def embed_query(self, query):
        return self._v(query)


class FakeGen:
    def __init__(self, reply="Thử việc tối đa 60 ngày [1]."):
        self.reply = reply
        self.calls = 0

    def stream(self, messages):
        self.calls += 1
        if isinstance(self.reply, Exception):
            raise self.reply
        for word in self.reply.split(" "):
            yield word + " "

    def generate(self, messages):
        self.calls += 1
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def chunk(doc, n, text):
    return Chunk(f"{doc}:{n}", doc, text, n + 1, n + 1, "Mục", n)


def fake_ingestor(data, name, doc_id):
    text = data.decode("latin-1", "ignore")[5:].strip() or "noi dung"
    return [chunk(doc_id, 0, text)], Bag().embed_documents([text])


@pytest.fixture
def env():
    emb = Bag()
    index = HybridIndex()
    docs = {
        "pub": (DocumentRecord("pub", "t1", "v1"), ["thu viec toi da 60 ngay"]),
        "hr": (
            DocumentRecord("hr", "t1", "v1", frozenset({"hr"})),
            ["luong giam doc bao mat"],
        ),
        "o": (DocumentRecord("o", "t2", "v1"), ["thu viec cua tenant khac"]),
    }
    for rec, texts in docs.values():
        index.add_document(
            rec,
            [chunk(rec.doc_id, i, t) for i, t in enumerate(texts)],
            emb.embed_documents(texts),
        )
    keys = load_api_keys(
        json.dumps(
            {
                KEY_A: {"tenant": "t1"},
                KEY_HR: {"tenant": "t1", "groups": ["hr"]},
                KEY_ADMIN: {"tenant": "t1", "ingest": True},
                KEY_T2: {"tenant": "t2", "ingest": True},
            }
        )
    )
    state = ServiceState(
        index=index,
        retriever=Retriever(index, emb, None),
        api_keys=keys,
        generator=FakeGen(),
        ingestor=fake_ingestor,
        max_upload_bytes=200,
    )
    return state, TestClient(create_app(state))


def auth(key):
    return {"Authorization": f"Bearer {key}"}


def test_health_and_ready(env):
    _, client = env
    assert client.get("/healthz").json() == {"status": "ok"}
    ready = client.get("/readyz").json()
    assert ready["status"] == "ready" and ready["chunks"] == 3 and ready["generation"]


@pytest.mark.parametrize(
    "headers", [{}, {"Authorization": "Basic abc"}, auth("x" * 20)]
)
def test_auth_required(env, headers):
    _, client = env
    assert (
        client.post(
            "/v1/search", json={"query": "thu viec"}, headers=headers
        ).status_code
        == 401
    )


def test_search_scoped_to_caller(env):
    _, client = env
    r = client.post(
        "/v1/search", json={"query": "luong giam doc bao mat"}, headers=auth(KEY_A)
    )
    assert r.status_code == 200
    docs = {h["doc_id"] for h in r.json()["hits"]}
    assert docs == {"pub"}
    r = client.post(
        "/v1/search", json={"query": "luong giam doc bao mat"}, headers=auth(KEY_HR)
    )
    assert r.json()["hits"][0]["doc_id"] == "hr"
    r = client.post("/v1/search", json={"query": "thu viec"}, headers=auth(KEY_T2))
    assert {h["doc_id"] for h in r.json()["hits"]} == {"o"}


def test_body_cannot_widen_scope(env):
    _, client = env
    r = client.post(
        "/v1/search",
        json={"query": "luong bao mat", "tenant": "t1", "groups": ["hr"]},
        headers=auth(KEY_A),
    )
    assert all(h["doc_id"] != "hr" for h in r.json()["hits"])


@pytest.mark.parametrize("query", ["", "x" * 1001])
def test_query_validation(env, query):
    _, client = env
    r = client.post("/v1/search", json={"query": query}, headers=auth(KEY_A))
    assert r.status_code == 422


def test_answer_with_citation(env):
    _, client = env
    r = client.post(
        "/v1/answer", json={"query": "thu viec toi da"}, headers=auth(KEY_A)
    )
    body = r.json()
    assert r.status_code == 200 and not body["abstained"]
    assert body["citations"][0]["doc_id"] == "pub"


@pytest.mark.parametrize("reply", [ABSTAIN, "Có [7].", "Không trích dẫn gì cả"])
def test_answer_abstains_on_bad_output(env, reply):
    state, client = env
    state.generator = FakeGen(reply)
    r = client.post("/v1/answer", json={"query": "thu viec"}, headers=auth(KEY_A))
    assert r.json() == {"answer": ABSTAIN, "abstained": True, "citations": []}


def test_answer_without_hits_skips_llm(env):
    state, client = env
    state.index.remove_document("pub")
    r = client.post("/v1/answer", json={"query": "thu viec"}, headers=auth(KEY_A))
    assert r.json()["abstained"] and state.generator.calls == 0


def test_answer_disabled_and_provider_error(env):
    state, client = env
    state.generator = FakeGen(RuntimeError("secret-token-xyz"))
    r = client.post("/v1/answer", json={"query": "thu viec"}, headers=auth(KEY_A))
    assert r.status_code == 502 and "secret" not in r.text
    state.generator = None
    r = client.post("/v1/answer", json={"query": "thu viec"}, headers=auth(KEY_A))
    assert r.status_code == 503


def test_ingest_permissions_and_validation(env):
    _, client = env
    pdf = {"file": ("a.pdf", b"%PDF-1 nghi phep nam", "application/pdf")}
    assert (
        client.post("/v1/documents", files=pdf, headers=auth(KEY_A)).status_code == 403
    )
    bad = {"file": ("a.txt", b"hello", "text/plain")}
    assert (
        client.post("/v1/documents", files=bad, headers=auth(KEY_ADMIN)).status_code
        == 422
    )
    big = {"file": ("a.pdf", b"%PDF-" + b"x" * 300, "application/pdf")}
    assert (
        client.post("/v1/documents", files=big, headers=auth(KEY_ADMIN)).status_code
        == 413
    )


def test_ingest_search_and_delete(env):
    _, client = env
    pdf = {"file": ("a.pdf", b"%PDF-1 nghi phep dac biet", "application/pdf")}
    r = client.post(
        "/v1/documents",
        files=pdf,
        data={"acl_groups": "hr"},
        params={"wait": "true"},
        headers=auth(KEY_ADMIN),
    )
    assert r.status_code == 200
    doc_id = r.json()["doc_id"]
    # restricted to group hr: Alice must not see it, the HR key must
    a = client.post(
        "/v1/search", json={"query": "nghi phep dac biet"}, headers=auth(KEY_A)
    )
    assert all(h["doc_id"] != doc_id for h in a.json()["hits"])
    h = client.post(
        "/v1/search", json={"query": "nghi phep dac biet"}, headers=auth(KEY_HR)
    )
    assert h.json()["hits"][0]["doc_id"] == doc_id
    assert (
        client.delete(f"/v1/documents/{doc_id}", headers=auth(KEY_T2)).status_code
        == 404
    )
    assert (
        client.delete(f"/v1/documents/{doc_id}", headers=auth(KEY_A)).status_code == 403
    )
    assert (
        client.delete(f"/v1/documents/{doc_id}", headers=auth(KEY_ADMIN)).status_code
        == 204
    )
    h = client.post(
        "/v1/search", json={"query": "nghi phep dac biet"}, headers=auth(KEY_HR)
    )
    assert all(x["doc_id"] != doc_id for x in h.json()["hits"])


def test_load_api_keys_and_settings():
    assert load_api_keys(None) == {}
    with pytest.raises(ValueError):
        load_api_keys(json.dumps({"short": {"tenant": "t"}}))
    s = settings_from_env({"LLM_GATEWAY_URL": "https://gw", "DOCU_API_KEYS": ""})
    assert not s["gateway_enabled"]  # PRIVACY_MODE defaults to strict
    s = settings_from_env({"PRIVACY_MODE": "gateway", "LLM_GATEWAY_URL": "https://gw"})
    assert s["gateway_enabled"]
    s = settings_from_env({"PRIVACY_MODE": "gateway"})
    assert not s["gateway_enabled"]


def test_build_state_defaults_to_no_generation_and_persists(tmp_path):
    from docu.serve import build_state

    env_vars = {
        "DOCU_API_KEYS": json.dumps({KEY_ADMIN: {"tenant": "t1", "ingest": True}}),
        "DOCU_DATA_DIR": str(tmp_path / "data"),
        "LLM_GATEWAY_URL": "https://gateway.invalid",
    }
    state = build_state(
        env_vars, Bag(), None, ingestor=fake_ingestor, embedder_id="bag-v1"
    )
    assert state.generator is None  # PRIVACY_MODE defaults to strict
    client = TestClient(create_app(state))
    pdf = {"file": ("a.pdf", b"%PDF-1 nghi phep nam", "application/pdf")}
    assert (
        client.post(
            "/v1/documents", files=pdf, params={"wait": "true"}, headers=auth(KEY_ADMIN)
        ).status_code
        == 200
    )
    reloaded = build_state(
        env_vars, Bag(), None, ingestor=fake_ingestor, embedder_id="bag-v1"
    )
    assert len(reloaded.index) == len(state.index) == 1
    with pytest.raises(SystemExit, match="re-ingest"):  # a different model
        build_state(env_vars, Bag(), None, ingestor=fake_ingestor, embedder_id="other")
    with pytest.raises(SystemExit, match="re-ingest"):  # a legacy index without an id
        build_state(env_vars, Bag(), None, ingestor=fake_ingestor)
    with pytest.raises(SystemExit):
        build_state({"DOCU_DATA_DIR": str(tmp_path)}, Bag(), None)
    with pytest.raises(SystemExit):
        build_state(
            {**env_vars, "PRIVACY_MODE": "gateway"}, Bag(), None, ingestor=fake_ingestor
        )


def test_inference_runs_in_dedicated_thread(env):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    state, _ = env
    names: list[str] = []

    class Spy(Bag):
        def embed_query(self, query):
            names.append(threading.current_thread().name)
            return super().embed_query(query)

    state.retriever.embedder = Spy()
    state.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="infer")
    client = TestClient(create_app(state))
    for _ in range(3):
        r = client.post(
            "/v1/search", json={"query": f"thu viec {_}"}, headers=auth(KEY_A)
        )
        assert r.status_code == 200
    assert names and set(names) == {names[0]} and names[0].startswith("infer")


def test_cache_size_setting():
    assert settings_from_env({})["cache_size"] == 1024
    assert settings_from_env({"DOCU_CACHE_SIZE": "0"})["cache_size"] == 0


def test_ingest_embeds_in_batches_through_the_executor(monkeypatch, tmp_path):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    import docu.parse
    from docu.chunking import Block
    from docu.serve import EMBED_BATCH, make_ingestor

    blocks = [Block(f"muc {i} " + "tu " * 600, i + 1, f"Muc {i}") for i in range(20)]
    monkeypatch.setattr(docu.parse, "parse_pdf", lambda *a, **k: blocks)
    calls: list[tuple[str, int]] = []

    class Spy:
        def embed_documents(self, texts):
            calls.append((threading.current_thread().name, len(texts)))
            return [[1.0, 0.0] for _ in texts]

        def embed_query(self, q):
            return [1.0, 0.0]

    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="infer")
    ingest = make_ingestor(Spy(), lambda work: executor.submit(work).result())
    chunks, vectors = ingest(b"%PDF-1", "a.pdf", "doc")
    assert len(chunks) == len(vectors) > EMBED_BATCH
    assert len(calls) > 1 and all(n <= EMBED_BATCH for _, n in calls)
    assert {name for name, _ in calls} == {calls[0][0]} and calls[0][0].startswith(
        "infer"
    )
    assert sum(n for _, n in calls) == len(chunks)


def test_rate_limit_returns_429_with_retry_after(env):
    from docu.ops import RateLimiter

    state, client = env
    state.limiter = RateLimiter(rate=0.5, burst=2)
    codes = [
        client.post("/v1/search", json={"query": "thu viec"}, headers=auth(KEY_A))
        for _ in range(3)
    ]
    assert [r.status_code for r in codes] == [200, 200, 429]
    assert int(codes[2].headers["Retry-After"]) >= 1
    # another key has its own bucket
    assert (
        client.post(
            "/v1/search", json={"query": "thu viec"}, headers=auth(KEY_HR)
        ).status_code
        == 200
    )
    assert state.metrics.rate_limited == 1


def test_metrics_endpoint_is_off_by_default_and_token_protected(env):
    state, client = env
    assert client.get("/metrics").status_code == 404
    token = "m" * 24
    state.metrics_token = token
    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers=auth("wrong")).status_code == 401
    needle = "bi-mat-luong-giam-doc-xyz"
    client.post("/v1/search", json={"query": needle}, headers=auth(KEY_A))
    client.get("/v1/documents/abc123-raw-id")  # unmatched route: no cardinality blowup
    r = client.get("/metrics", headers=auth(token))
    assert r.status_code == 200
    assert needle not in r.text and "abc123" not in r.text
    assert 'route="POST /v1/search",status="200"' in r.text
    assert "docu_index_chunks 3" in r.text


def test_rate_limit_settings():
    s = settings_from_env({})
    assert s["rate_limit_rps"] == 10.0 and s["rate_limit_burst"] == 20
    assert s["metrics_token"] == "" and s["llm_timeout"] == 60.0
    s = settings_from_env({"DOCU_RATE_LIMIT_RPS": "0", "DOCU_METRICS_TOKEN": "t"})
    assert s["rate_limit_rps"] == 0.0 and s["metrics_token"] == "t"


def parse_sse(text):
    events = []
    for block in text.strip().split("\n\n"):
        name = data = None
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
        events.append((name, data))
    return events


def test_answer_stream_two_beats(env):
    _, client = env
    r = client.post(
        "/v1/answer/stream", json={"query": "thu viec toi da"}, headers=auth(KEY_A)
    )
    assert r.status_code == 200 and r.headers["content-type"].startswith(
        "text/event-stream"
    )
    assert r.headers["cache-control"] == "no-store"
    events = parse_sse(r.text)
    names = [n for n, _ in events]
    assert names[0] == "sources" and names[-1] == "done" and "token" in names
    assert events[0][1]["hits"][0]["doc_id"] == "pub"
    done = events[-1][1]
    assert not done["abstained"] and done["citations"][0]["doc_id"] == "pub"
    streamed = "".join(d["text"] for n, d in events if n == "token")
    assert streamed.strip() == done["answer"]


def test_answer_stream_abstains_error_and_disabled(env):
    state, client = env
    state.generator = FakeGen("Không trích dẫn gì")
    done = parse_sse(
        client.post(
            "/v1/answer/stream", json={"query": "thu viec"}, headers=auth(KEY_A)
        ).text
    )[-1]
    assert done[0] == "done" and done[1]["abstained"] and done[1]["answer"] == ABSTAIN
    state.generator = FakeGen(RuntimeError("secret-provider-detail"))
    r = client.post(
        "/v1/answer/stream", json={"query": "thu viec"}, headers=auth(KEY_A)
    )
    assert "secret-provider-detail" not in r.text
    assert parse_sse(r.text)[-1][0] == "error"
    state.generator = None
    assert (
        client.post(
            "/v1/answer/stream", json={"query": "x"}, headers=auth(KEY_A)
        ).status_code
        == 503
    )
    assert (
        client.post("/v1/answer/stream", json={"query": "x"}, headers={}).status_code
        == 401
    )


def test_answer_stream_without_hits_skips_llm(env):
    state, client = env
    state.index.remove_document("pub")
    events = parse_sse(
        client.post(
            "/v1/answer/stream", json={"query": "thu viec"}, headers=auth(KEY_A)
        ).text
    )
    assert [n for n, _ in events] == ["sources", "done"] and events[1][1]["abstained"]
    assert state.generator.calls == 0


def test_answer_contexts_limits_prompt_size(env):
    state, client = env
    seen = []

    class Spy(FakeGen):
        def generate(self, messages):
            seen.append(messages[1]["content"].count("<context id="))
            return super().generate(messages)

    state.generator = Spy()
    state.answer_contexts = 1
    r = client.post(
        "/v1/answer", json={"query": "nghi phep thu viec luong"}, headers=auth(KEY_HR)
    )
    assert r.status_code == 200 and seen == [1]
    state.answer_contexts = 5
    client.post(
        "/v1/answer", json={"query": "nghi phep thu viec luong"}, headers=auth(KEY_HR)
    )
    assert seen[1] == 2  # the HR key can read two chunks
    assert settings_from_env({"DOCU_ANSWER_CONTEXTS": "3"})["answer_contexts"] == 3


def test_update_acl_endpoint(env):
    _, client = env
    q = {"query": "luong giam doc bao mat"}
    assert all(
        h["doc_id"] != "hr"
        for h in client.post("/v1/search", json=q, headers=auth(KEY_A)).json()["hits"]
    )
    assert (
        client.put(
            "/v1/documents/hr/acl", json={"acl_groups": []}, headers=auth(KEY_A)
        ).status_code
        == 403
    )
    assert (
        client.put(
            "/v1/documents/o/acl", json={"acl_groups": []}, headers=auth(KEY_ADMIN)
        ).status_code
        == 404
    )
    assert (
        client.put(
            "/v1/documents/nope/acl", json={"acl_groups": []}, headers=auth(KEY_ADMIN)
        ).status_code
        == 404
    )
    # a blank group name is a typo, not "everyone": refused, access unchanged
    r = client.put(
        "/v1/documents/hr/acl", json={"acl_groups": [" ", ""]}, headers=auth(KEY_ADMIN)
    )
    assert r.status_code == 422
    r = client.put(
        "/v1/documents/hr/acl", json={"acl_groups": []}, headers=auth(KEY_ADMIN)
    )
    assert r.status_code == 422  # tenant-wide must be asked for explicitly
    assert all(
        h["doc_id"] != "hr"
        for h in client.post("/v1/search", json=q, headers=auth(KEY_A)).json()["hits"]
    )
    r = client.put(
        "/v1/documents/hr/acl",
        json={"acl_groups": [], "tenant_wide": True},
        headers=auth(KEY_ADMIN),
    )
    assert r.status_code == 200 and r.json()["chunks"] == 1
    assert (
        client.post("/v1/search", json=q, headers=auth(KEY_A)).json()["hits"][0][
            "doc_id"
        ]
        == "hr"
    )
    client.put(
        "/v1/documents/hr/acl", json={"acl_groups": ["hr"]}, headers=auth(KEY_ADMIN)
    )
    assert all(
        h["doc_id"] != "hr"
        for h in client.post("/v1/search", json=q, headers=auth(KEY_A)).json()["hits"]
    )


def _pdf(text="nghi phep dac biet"):
    return {"file": ("a.pdf", ("%PDF-1 " + text).encode(), "application/pdf")}


def test_async_ingest_returns_202_and_a_pollable_job(env):
    state, client = env
    r = client.post("/v1/documents", files=_pdf(), headers=auth(KEY_ADMIN))
    assert r.status_code == 202
    body = r.json()
    assert body["status"] in ("queued", "running", "done") and body["doc_id"]
    assert state.jobs.wait_idle()
    job = client.get(f"/v1/jobs/{body['job_id']}", headers=auth(KEY_ADMIN)).json()
    assert job["status"] == "done" and job["chunks"] == 1 and job["index_version"]
    hits = client.post(
        "/v1/search", json={"query": "nghi phep dac biet"}, headers=auth(KEY_A)
    )
    assert hits.json()["hits"][0]["doc_id"] == body["doc_id"]


def test_job_is_visible_only_to_its_tenant(env):
    state, client = env
    job_id = client.post("/v1/documents", files=_pdf(), headers=auth(KEY_ADMIN)).json()[
        "job_id"
    ]
    assert state.jobs.wait_idle()
    assert client.get(f"/v1/jobs/{job_id}", headers=auth(KEY_T2)).status_code == 404
    assert client.get(f"/v1/jobs/{job_id}", headers={}).status_code == 401
    assert client.get("/v1/jobs/nope", headers=auth(KEY_ADMIN)).status_code == 404


def test_failed_job_reports_a_code_not_the_exception(env):
    state, client = env

    def broken(data, name, doc_id):
        raise RuntimeError("contents of the secret document leaked here")

    state.ingestor = broken
    job_id = client.post("/v1/documents", files=_pdf(), headers=auth(KEY_ADMIN)).json()[
        "job_id"
    ]
    assert state.jobs.wait_idle()
    job = client.get(f"/v1/jobs/{job_id}", headers=auth(KEY_ADMIN))
    assert job.json()["status"] == "failed" and job.json()["error"] == "ingest_failed"
    assert "secret" not in job.text


def test_full_queue_returns_429_and_duplicates_share_a_job(env):
    import threading

    state, client = env
    gate = threading.Event()

    def slow(data, name, doc_id):
        gate.wait(5)
        return fake_ingestor(data, name, doc_id)

    state.ingestor = slow
    state.jobs = JobRunner(max_queue=1)
    first = client.post("/v1/documents", files=_pdf("uno"), headers=auth(KEY_ADMIN))
    again = client.post("/v1/documents", files=_pdf("uno"), headers=auth(KEY_ADMIN))
    assert first.status_code == again.status_code == 202
    assert first.json()["job_id"] == again.json()["job_id"]  # same document, one job
    # the worker is busy with "uno"; fill the single queue slot, then overflow it
    import time

    time.sleep(0.2)
    assert (
        client.post(
            "/v1/documents", files=_pdf("dos"), headers=auth(KEY_ADMIN)
        ).status_code
        == 202
    )
    full = client.post("/v1/documents", files=_pdf("tres"), headers=auth(KEY_ADMIN))
    assert full.status_code == 429 and full.headers["Retry-After"]
    gate.set()
    assert state.jobs.wait_idle()


def test_same_file_in_two_tenants_never_collides(env):
    _, client = env
    wait = {"wait": "true"}
    a = client.post(
        "/v1/documents",
        files=_pdf("noi dung chung"),
        params=wait,
        headers=auth(KEY_ADMIN),
    )
    b = client.post(
        "/v1/documents", files=_pdf("noi dung chung"), params=wait, headers=auth(KEY_T2)
    )
    assert (
        a.status_code == b.status_code == 200
        and a.json()["doc_id"] != b.json()["doc_id"]
    )
    query = {"query": "noi dung chung"}
    own_a = client.post("/v1/search", json=query, headers=auth(KEY_A)).json()["hits"]
    own_b = client.post("/v1/search", json=query, headers=auth(KEY_T2)).json()["hits"]
    assert a.json()["doc_id"] in {h["doc_id"] for h in own_a}
    assert b.json()["doc_id"] in {h["doc_id"] for h in own_b}
    assert b.json()["doc_id"] not in {h["doc_id"] for h in own_a}
    # deleting one tenant's copy leaves the other's intact
    assert (
        client.delete(
            f"/v1/documents/{a.json()['doc_id']}", headers=auth(KEY_ADMIN)
        ).status_code
        == 204
    )
    after = client.post("/v1/search", json=query, headers=auth(KEY_T2)).json()["hits"]
    assert b.json()["doc_id"] in {h["doc_id"] for h in after}


def test_rerank_settings_reach_the_retrieval_config(tmp_path):
    from docu.serve import build_state

    env_vars = {
        "DOCU_API_KEYS": json.dumps({KEY_ADMIN: {"tenant": "t1"}}),
        "DOCU_DATA_DIR": str(tmp_path / "data"),
        "DOCU_RERANK_N": "10",
        "DOCU_RERANK_ALWAYS": "1",
        "DOCU_RERANK_PRIOR": "2",
    }
    cfg = build_state(env_vars, Bag(), None, embedder_id="bag").retriever.config
    assert (cfg.rerank_n, cfg.skip_rerank_when_agree, cfg.rank_prior_weight) == (
        10,
        False,
        2.0,
    )
    default = build_state(
        {k: v for k, v in env_vars.items() if "RERANK" not in k},
        Bag(),
        None,
        embedder_id="bag",
    ).retriever.config
    assert (default.rerank_n, default.skip_rerank_when_agree) == (6, True)


def test_embed_batch_is_configurable(monkeypatch):
    import docu.parse
    from docu.chunking import Block
    from docu.serve import make_ingestor

    blocks = [Block(f"muc {i} " + "tu " * 600, i + 1, f"Muc {i}") for i in range(12)]
    monkeypatch.setattr(docu.parse, "parse_pdf", lambda *a, **k: blocks)
    sizes: list[int] = []

    class Spy:
        def embed_documents(self, texts):
            sizes.append(len(texts))
            return [[1.0, 0.0] for _ in texts]

        def embed_query(self, q):
            return [1.0, 0.0]

    make_ingestor(Spy(), batch=5)(b"%PDF-1", "a.pdf", "doc")
    assert max(sizes) == 5 and len(sizes) > 1


def test_metrics_with_non_ascii_authorization_is_401_not_500(tmp_path):
    from docu.serve import build_state

    env_vars = {
        "DOCU_API_KEYS": json.dumps({KEY_ADMIN: {"tenant": "t1"}}),
        "DOCU_DATA_DIR": str(tmp_path / "data"),
        "DOCU_METRICS_TOKEN": "m" * 24,
    }
    state = build_state(env_vars, Bag(), None, embedder_id="bag")
    client = TestClient(create_app(state))
    response = client.get(
        "/metrics", headers={"Authorization": "Bearer é".encode("latin-1")}
    )
    assert response.status_code == 401


def test_gateway_requires_https_except_loopback_or_explicit_override(tmp_path):
    from docu.serve import check_gateway_transport

    check_gateway_transport("https://gateway.internal/v1", {})
    check_gateway_transport("http://127.0.0.1:11434", {})
    check_gateway_transport("http://localhost:8000/v1", {})
    with pytest.raises(SystemExit, match="https"):
        check_gateway_transport("http://gateway.internal/v1", {})
    check_gateway_transport(
        "http://gateway.internal/v1", {"DOCU_ALLOW_INSECURE_GATEWAY": "1"}
    )
    base = {
        "DOCU_API_KEYS": json.dumps({KEY_ADMIN: {"tenant": "t1"}}),
        "DOCU_DATA_DIR": str(tmp_path / "data"),
        "PRIVACY_MODE": "gateway",
        "LLM_GATEWAY_URL": "http://gateway.internal/v1",
        "LLM_GATEWAY_KEY": "g" * 24,
        "LLM_MODEL": "chat",
    }
    from docu.serve import build_state

    with pytest.raises(SystemExit, match="https"):
        build_state(base, Bag(), None, embedder_id="bag")
    build_state(
        {**base, "LLM_GATEWAY_URL": "https://gateway.internal/v1"},
        Bag(),
        None,
        embedder_id="bag",
    )


def test_wait_upload_reads_the_version_under_the_read_lock(env):
    state, client = env
    taken: list[str] = []
    real_read, real_write = state.rw.read, state.rw.write

    import contextlib

    @contextlib.contextmanager
    def spy(name, real):
        taken.append(name)
        with real():
            yield

    state.rw.read = lambda: spy("read", real_read)
    state.rw.write = lambda: spy("write", real_write)
    pdf = {"file": ("a.pdf", b"%PDF-1 nghi phep nam", "application/pdf")}
    response = client.post(
        "/v1/documents", files=pdf, params={"wait": "true"}, headers=auth(KEY_ADMIN)
    )
    assert response.status_code == 200
    assert taken.count("write") == 1  # only the add_document itself


def test_answer_cache_reuses_answer_and_counts_metrics(env):
    state, client = env
    state.answer_cache = AnswerCache(8)
    ask = {"query": "thu viec toi da"}
    first = client.post("/v1/answer", json=ask, headers=auth(KEY_A)).json()
    second = client.post("/v1/answer", json=ask, headers=auth(KEY_A)).json()
    assert first == second and not second["abstained"]
    assert state.generator.calls == 1  # the second answer came from the cache
    assert (state.metrics.answer_cache_hits, state.metrics.answer_cache_misses) == (
        1,
        1,
    )
    assert 'docu_answer_cache_total{result="hit"} 1' in state.metrics.render(3)


def test_answer_cache_never_crosses_permission_scopes(env):
    state, client = env
    state.answer_cache = AnswerCache(8)
    ask = {"query": "luong giam doc bao mat"}
    hr = client.post("/v1/answer", json=ask, headers=auth(KEY_HR)).json()
    assert not hr["abstained"] and hr["citations"][0]["doc_id"] == "hr"
    plain = client.post("/v1/answer", json=ask, headers=auth(KEY_A)).json()
    assert all(c["doc_id"] != "hr" for c in plain["citations"])
    assert state.generator.calls == 2  # not served from the HR caller's entry


def test_answer_cache_is_invalidated_by_document_changes_and_acl(env):
    state, client = env
    state.answer_cache = AnswerCache(8)
    ask = {"query": "thu viec toi da"}
    assert not client.post("/v1/answer", json=ask, headers=auth(KEY_A)).json()[
        "abstained"
    ]
    state.index.remove_document("pub")  # the cited document disappears
    after = client.post("/v1/answer", json=ask, headers=auth(KEY_A)).json()
    assert after["abstained"] and after["citations"] == []


def test_answer_cache_does_not_store_failures_or_abstentions(env):
    state, client = env
    state.answer_cache = AnswerCache(8)
    state.generator = FakeGen(ABSTAIN)
    ask = {"query": "thu viec"}
    client.post("/v1/answer", json=ask, headers=auth(KEY_A))
    client.post("/v1/answer", json=ask, headers=auth(KEY_A))
    assert state.generator.calls == 2
    state.generator = FakeGen(RuntimeError("down"))
    assert client.post("/v1/answer", json=ask, headers=auth(KEY_A)).status_code == 502
    state.generator = FakeGen()
    assert not client.post("/v1/answer", json=ask, headers=auth(KEY_A)).json()[
        "abstained"
    ]


def test_answer_stream_cache_replays_without_llm_and_shares_with_answer(env):
    state, client = env
    state.answer_cache = AnswerCache(8)
    ask = {"query": "thu viec toi da"}
    first = parse_sse(
        client.post("/v1/answer/stream", json=ask, headers=auth(KEY_A)).text
    )
    assert state.generator.calls == 1
    second = parse_sse(
        client.post("/v1/answer/stream", json=ask, headers=auth(KEY_A)).text
    )
    assert state.generator.calls == 1  # replayed, no second LLM call
    assert [n for n, _ in second] == ["sources", "done"]
    assert second[1][1] == first[-1][1]
    assert second[0][1]["hits"] == first[-1][1]["citations"]
    assert (state.metrics.answer_cache_hits, state.metrics.answer_cache_misses) == (
        1,
        1,
    )
    # the plain endpoint reuses the streamed entry
    plain = client.post("/v1/answer", json=ask, headers=auth(KEY_A)).json()
    assert state.generator.calls == 1 and plain["answer"] == first[-1][1]["answer"]


def test_answer_stream_cache_never_crosses_permission_scopes(env):
    state, client = env
    state.answer_cache = AnswerCache(8)
    ask = {"query": "luong giam doc bao mat"}
    hr = parse_sse(
        client.post("/v1/answer/stream", json=ask, headers=auth(KEY_HR)).text
    )
    assert hr[-1][1]["citations"][0]["doc_id"] == "hr"
    plain = parse_sse(
        client.post("/v1/answer/stream", json=ask, headers=auth(KEY_A)).text
    )
    assert state.generator.calls == 2
    assert all(c["doc_id"] != "hr" for c in plain[-1][1]["citations"])


def test_answer_stream_cache_is_invalidated_when_document_removed(env):
    state, client = env
    state.answer_cache = AnswerCache(8)
    ask = {"query": "thu viec toi da"}
    client.post("/v1/answer/stream", json=ask, headers=auth(KEY_A))
    state.index.remove_document("pub")
    after = parse_sse(
        client.post("/v1/answer/stream", json=ask, headers=auth(KEY_A)).text
    )
    assert after[-1][1]["abstained"] and after[-1][1]["citations"] == []


def test_answer_stream_cache_does_not_store_abstentions_or_errors(env):
    state, client = env
    state.answer_cache = AnswerCache(8)
    ask = {"query": "thu viec"}
    state.generator = FakeGen(ABSTAIN)
    for _ in range(2):
        client.post("/v1/answer/stream", json=ask, headers=auth(KEY_A))
    assert state.generator.calls == 2
    state.generator = FakeGen(RuntimeError("down"))
    for _ in range(2):
        r = client.post("/v1/answer/stream", json=ask, headers=auth(KEY_A))
        assert parse_sse(r.text)[-1][0] == "error"
    assert state.generator.calls == 2
    state.generator = FakeGen()
    assert not parse_sse(
        client.post("/v1/answer/stream", json=ask, headers=auth(KEY_A)).text
    )[-1][1]["abstained"]


def _seed_key(state, query, principal_key=None):
    from docu.pipeline import Principal

    principal = Principal("t1", frozenset())
    with state.rw.read():
        base = state.retriever.cache_key(query, principal)
    return (
        *base,
        str(getattr(state.generator, "model", "")),
        str(state.answer_contexts),
    )


def test_cache_hit_is_refused_when_a_cited_document_is_unreadable(env):
    from docu.answer_cache import CachedAnswer

    state, client = env
    state.answer_cache = AnswerCache(8)
    query = "thu viec toi da"
    # an entry that (wrongly) cites the HR-only document under the plain caller's key
    state.answer_cache.put(
        _seed_key(state, query), CachedAnswer("lộ", False, (), frozenset({"hr"}))
    )
    reply = client.post("/v1/answer", json={"query": query}, headers=auth(KEY_A)).json()
    assert reply["answer"] != "lộ" and state.generator.calls == 1


def test_identical_concurrent_questions_share_one_llm_call(env):
    import threading

    state, client = env
    state.answer_cache = AnswerCache(8)
    started = threading.Event()

    class Slow(FakeGen):
        def generate(self, messages):
            started.set()
            time.sleep(0.3)
            return super().generate(messages)

    state.generator = Slow()
    results = []

    def ask():
        results.append(
            client.post(
                "/v1/answer", json={"query": "thu viec toi da"}, headers=auth(KEY_A)
            ).json()
        )

    threads = [threading.Thread(target=ask) for _ in range(5)]
    threads[0].start()
    started.wait(2)
    for th in threads[1:]:
        th.start()
    for th in threads:
        th.join()
    assert state.generator.calls == 1
    assert len(results) == 5 and all(not r["abstained"] for r in results)


def test_llm_concurrency_gate_answers_503_instead_of_exhausting_workers(env):
    import threading

    state, client = env
    state.llm_slots = threading.BoundedSemaphore(1)
    entered = threading.Event()
    release = threading.Event()

    class Blocking(FakeGen):
        def generate(self, messages):
            entered.set()
            release.wait(3)
            return super().generate(messages)

    state.generator = Blocking()
    first = threading.Thread(
        target=lambda: client.post(
            "/v1/answer", json={"query": "thu viec toi da"}, headers=auth(KEY_A)
        )
    )
    first.start()
    assert entered.wait(2)
    busy = client.post("/v1/answer", json={"query": "nghi phep"}, headers=auth(KEY_A))
    assert busy.status_code == 503 and busy.headers["retry-after"] == "1"
    release.set()
    first.join()
    time.sleep(0.05)
    assert 'reason="rejected"' in state.metrics.render(3)
    ok = client.post("/v1/answer", json={"query": "nghi phep"}, headers=auth(KEY_A))
    assert ok.status_code == 200  # the slot was released


def test_disabled_answer_cache_counts_no_hits_or_misses(env):
    state, client = env
    state.answer_cache = AnswerCache(0)
    client.post("/v1/answer", json={"query": "thu viec toi da"}, headers=auth(KEY_A))
    assert (state.metrics.answer_cache_hits, state.metrics.answer_cache_misses) == (
        0,
        0,
    )


def test_oversized_body_is_refused_before_authentication(env):
    _, client = env
    big = {"Content-Length": str(5_000_000), "Content-Type": "application/json"}
    r = client.post("/v1/search", content=b"{}", headers=big)
    assert r.status_code == 413


def test_readyz_is_503_until_the_index_has_chunks(env):
    state, client = env
    assert client.get("/readyz").status_code == 200
    for doc in ("pub", "hr", "o"):
        state.index.remove_document(doc)
    r = client.get("/readyz")
    assert r.status_code == 503 and r.json()["status"] == "empty"
    assert client.get("/healthz").status_code == 200


def test_upload_acl_field_that_parses_to_no_group_is_refused(env):
    _, client = env
    r = client.post(
        "/v1/documents",
        files=_pdf(),
        data={"acl_groups": " , "},
        headers=auth(KEY_ADMIN),
    )
    assert r.status_code == 422


def test_invalid_llm_timeout_fails_at_startup():
    import pytest as _pytest

    for bad in ("180", "0", "abc"):
        with _pytest.raises(SystemExit):
            settings_from_env({"DOCU_LLM_TIMEOUT": bad})
    assert settings_from_env({"DOCU_LLM_TIMEOUT": "120"})["llm_timeout"] == 120.0


# -- #81: wrong-key throttling, key length, per-tenant queue, ACL form limits ----


def test_wrong_keys_are_throttled_per_client_but_valid_keys_are_not(env):
    from docu.ops import RateLimiter

    state, client = env
    state.auth_fail_limiter = RateLimiter(rate=0.5, burst=3)
    codes = [
        client.post(
            "/v1/search", json={"query": "thu viec"}, headers=auth(f"guess-{i:020d}")
        )
        for i in range(5)
    ]
    assert [r.status_code for r in codes] == [401, 401, 401, 429, 429]
    assert int(codes[3].headers["Retry-After"]) >= 1
    # the same client with a valid key is unaffected by the failure bucket
    ok = client.post("/v1/search", json={"query": "thu viec"}, headers=auth(KEY_A))
    assert ok.status_code == 200
    # a missing header counts as a failed attempt too
    assert client.post("/v1/search", json={"query": "x"}).status_code == 429


def test_forwarded_for_is_ignored_unless_proxy_is_trusted(env):
    from docu.ops import RateLimiter

    state, client = env
    state.auth_fail_limiter = RateLimiter(rate=0.01, burst=1)

    def attempt(ip):
        headers = {**auth("x" * 30), "X-Forwarded-For": ip}
        return client.post("/v1/search", json={"query": "q"}, headers=headers)

    # untrusted: spoofing a different address does not escape the bucket
    assert [attempt("1.1.1.1").status_code, attempt("2.2.2.2").status_code] == [
        401,
        429,
    ]
    state.auth_fail_limiter = RateLimiter(rate=0.01, burst=1)
    state.trust_proxy = True
    assert [attempt("1.1.1.1").status_code, attempt("2.2.2.2").status_code] == [
        401,
        401,
    ]
    assert attempt("1.1.1.1, 9.9.9.9").status_code == 429  # first entry is the client


def test_auth_fail_settings_from_env():
    s = settings_from_env(
        {
            "DOCU_AUTH_FAIL_RPS": "2",
            "DOCU_AUTH_FAIL_BURST": "7",
            "DOCU_TRUST_PROXY": "1",
        }
    )
    assert (s["auth_fail_rps"], s["auth_fail_burst"], s["trust_proxy"]) == (
        2.0,
        7,
        True,
    )
    s = settings_from_env({})
    assert (s["auth_fail_rps"], s["auth_fail_burst"], s["trust_proxy"]) == (
        1.0,
        10,
        False,
    )


def test_api_keys_need_24_characters_unless_short_keys_are_allowed(caplog):
    short = json.dumps({"k" * 23: {"tenant": "t"}})
    with pytest.raises(ValueError, match="24"):
        load_api_keys(short)
    with caplog.at_level("WARNING", logger="docu.service"):
        keys = load_api_keys(short, allow_short=True)
    assert len(keys) == 1 and "DOCU_ALLOW_SHORT_KEYS" in caplog.text
    assert "k" * 23 not in caplog.text
    with pytest.raises(ValueError):
        load_api_keys(json.dumps({"k" * 15: {"tenant": "t"}}), allow_short=True)
    assert load_api_keys(json.dumps({"k" * 24: {"tenant": "t"}}))
    s = settings_from_env({"DOCU_API_KEYS": short, "DOCU_ALLOW_SHORT_KEYS": "1"})
    assert len(s["api_keys"]) == 1


def test_form_acl_groups_are_bounded(env):
    _, client = env
    long_group = "g" * 129
    too_many = ",".join(f"g{i}" for i in range(101))
    for value in (long_group, too_many):
        r = client.post(
            "/v1/documents",
            files=_pdf("uno"),
            data={"acl_groups": value},
            headers=auth(KEY_ADMIN),
        )
        assert r.status_code == 422
    ok = client.post(
        "/v1/documents",
        files=_pdf("uno"),
        data={"acl_groups": ",".join(f"g{i}" for i in range(100))},
        headers=auth(KEY_ADMIN),
    )
    assert ok.status_code == 202


def test_one_tenant_cannot_fill_the_ingest_queue_for_another(env):
    import threading

    from docu.jobs import JobRunner

    state, client = env
    gate = threading.Event()

    def slow(data, name, doc_id):
        gate.wait(5)
        return fake_ingestor(data, name, doc_id)

    state.ingestor = slow
    state.jobs = JobRunner(max_queue=4, per_tenant=2)
    codes = [
        client.post("/v1/documents", files=_pdf(n), headers=auth(KEY_ADMIN)).status_code
        for n in ("uno", "dos", "tres")
    ]
    assert codes == [202, 202, 429]
    time.sleep(0.1)
    other = client.post("/v1/documents", files=_pdf("uno"), headers=auth(KEY_T2))
    assert other.status_code == 202  # other tenant still gets in
    gate.set()
    assert state.jobs.wait_idle()


def test_wait_true_uses_the_queue_and_times_out_with_202(env):
    import threading

    state, client = env
    gate = threading.Event()

    def slow(data, name, doc_id):
        gate.wait(5)
        return fake_ingestor(data, name, doc_id)

    state.ingestor = slow
    state.wait_timeout_s = 0.2
    r = client.post(
        "/v1/documents",
        files=_pdf("lento"),
        params={"wait": "true"},
        headers=auth(KEY_ADMIN),
    )
    assert r.status_code == 202 and r.json()["job_id"]
    gate.set()
    assert state.jobs.wait_idle()
    job = client.get(f"/v1/jobs/{r.json()['job_id']}", headers=auth(KEY_ADMIN))
    assert job.json()["status"] == "done"


def test_shutdown_returns_503_for_new_uploads_and_job_status_stays(env):
    state, client = env
    first = client.post("/v1/documents", files=_pdf("uno"), headers=auth(KEY_ADMIN))
    assert state.jobs.wait_idle()
    state.jobs.shutdown(0.1)
    r = client.post("/v1/documents", files=_pdf("dos"), headers=auth(KEY_ADMIN))
    assert r.status_code == 503
    still = client.get(f"/v1/jobs/{first.json()['job_id']}", headers=auth(KEY_ADMIN))
    assert still.status_code == 200 and still.json()["status"] == "done"


def test_lifespan_shutdown_marks_unfinished_jobs_interrupted(env):
    import threading

    from fastapi.testclient import TestClient

    from docu.service import create_app

    state, _ = env
    gate = threading.Event()
    state.ingestor = lambda d, n, i: (gate.wait(5), fake_ingestor(d, n, i))[1]
    state.shutdown_wait_s = 0.1
    with TestClient(create_app(state)) as client:
        r = client.post("/v1/documents", files=_pdf("uno"), headers=auth(KEY_ADMIN))
        job_id = r.json()["job_id"]
    gate.set()
    job = next(j for j in state.jobs._jobs.values() if j.job_id == job_id)
    assert job is not None and job.status == "interrupted"


def test_answer_contexts_above_five_reach_the_llm_but_search_still_shows_five(tmp_path):
    from docu.serve import build_state

    env_vars = {
        "DOCU_API_KEYS": json.dumps({KEY_ADMIN: {"tenant": "t1", "ingest": True}}),
        "DOCU_DATA_DIR": str(tmp_path / "data"),
        "DOCU_ANSWER_CONTEXTS": "8",
    }
    state = build_state(env_vars, Bag(), None, ingestor=fake_ingestor, embedder_id="b")
    assert state.retriever.config.top_k == 8 and state.answer_contexts == 8
    rec = DocumentRecord("many", "t1", "v1")
    texts = [f"thu viec dieu {i}" for i in range(10)]
    state.index.add_document(
        rec,
        [chunk("many", i, t) for i, t in enumerate(texts)],
        Bag().embed_documents(texts),
    )
    client = TestClient(create_app(state))
    r = client.post(
        "/v1/search", json={"query": "thu viec"}, headers=auth(KEY_ADMIN)
    ).json()
    assert len(r["hits"]) == 5
    assert len(state.retriever.retrieve("thu viec", Principal("t1")).hits) == 8


def test_query_adapter_env_is_validated_against_the_embedder(tmp_path):
    import numpy as np
    import pytest as _pytest

    from docu.serve import load_query_adapter

    Bag_dim = len(Bag().embed_query("a"))
    ok = tmp_path / "ok.npy"
    np.save(ok, np.eye(Bag_dim, dtype=np.float32))
    assert load_query_adapter({}, Bag()) is None
    loaded = load_query_adapter({"DOCU_QUERY_ADAPTER": str(ok)}, Bag())
    assert loaded is not None and loaded.dim == Bag_dim
    bad = tmp_path / "bad.npy"
    np.save(bad, np.eye(Bag_dim + 3, dtype=np.float32))
    with _pytest.raises(SystemExit):
        load_query_adapter({"DOCU_QUERY_ADAPTER": str(bad)}, Bag())
