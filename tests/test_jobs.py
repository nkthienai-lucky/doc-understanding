import threading

import pytest

from docu.jobs import JobRunner, QueueFullError


def test_inline_runner_records_success_and_failure():
    runner = JobRunner(inline=True)
    ok = runner.submit("t", "d1", lambda: 7)
    assert (ok.status, ok.chunks, ok.error) == ("done", 7, None) and ok.finished

    def boom() -> int:
        raise ValueError("private text")

    bad = runner.submit("t", "d2", boom)
    assert bad.status == "failed" and bad.error == "ingest_failed"
    assert "private" not in repr(bad)
    assert runner.get(ok.job_id, "t") is ok
    assert runner.get(ok.job_id, "other") is None and runner.get("nope", "t") is None


def test_history_is_bounded():
    runner = JobRunner(inline=True, max_history=3)
    jobs = [runner.submit("t", f"d{i}", lambda: 1) for i in range(6)]
    assert runner.get(jobs[0].job_id, "t") is None
    assert runner.get(jobs[-1].job_id, "t") is jobs[-1]


def test_worker_runs_jobs_in_order_and_queue_is_bounded():
    runner = JobRunner(max_queue=1)
    gate = threading.Event()
    order: list[str] = []

    def make(name: str):
        def work() -> int:
            gate.wait(5)
            order.append(name)
            return 1

        return work

    runner.submit("t", "a", make("a"))
    import time

    time.sleep(0.1)  # the worker has taken "a"
    runner.submit("t", "b", make("b"))
    with pytest.raises(QueueFullError):
        runner.submit("t", "c", make("c"))
    gate.set()
    assert runner.wait_idle()
    assert order == ["a", "b"]


def test_same_document_reuses_an_unfinished_job_but_not_a_finished_one():
    runner = JobRunner(max_queue=2)
    gate = threading.Event()
    first = runner.submit("t", "d", lambda: gate.wait(5) and 1 or 1)
    assert runner.submit("t", "d", lambda: 2) is first
    assert runner.submit("other", "d", lambda: 3) is not first  # tenants are separate
    gate.set()
    assert runner.wait_idle()
    assert runner.submit("t", "d", lambda: 4) is not first
    assert runner.wait_idle()


def test_same_document_with_a_different_variant_is_not_deduplicated():
    import threading

    from docu.jobs import JobRunner

    gate = threading.Event()
    runner = JobRunner(max_queue=4)
    first = runner.submit("t", "d", lambda: gate.wait(5) and 1, variant="")
    again = runner.submit("t", "d", lambda: 1, variant="")
    restricted = runner.submit("t", "d", lambda: 1, variant="hr")
    assert again is first and restricted is not first
    gate.set()


def test_per_tenant_cap_leaves_room_for_other_tenants():
    runner = JobRunner(max_queue=4, per_tenant=2)
    gate = threading.Event()
    runner.submit("a", "1", lambda: gate.wait(5) and 1 or 1)
    runner.submit("a", "2", lambda: 1)
    with pytest.raises(QueueFullError):
        runner.submit("a", "3", lambda: 1)
    assert runner.submit("b", "1", lambda: 1).tenant == "b"
    gate.set()
    assert runner.wait_idle()
    assert runner.submit("a", "3", lambda: 1).tenant == "a"  # slots freed
    assert runner.wait_idle()
