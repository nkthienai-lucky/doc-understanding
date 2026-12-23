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


def test_job_state_survives_restart_and_unfinished_become_interrupted(tmp_path):
    import json
    import time

    path = tmp_path / "jobs.json"
    gate = threading.Event()
    first = JobRunner(state_path=path)
    done = first.submit("t", "d1", lambda: 3)
    assert first.wait_for(done, 5)
    stuck = first.submit("t", "d2", lambda: gate.wait(5) or 1)
    time.sleep(0.1)  # d2 is running when the "process dies"
    raw = path.read_text()
    assert "pdf" not in raw and "d1" in raw  # metadata only
    assert not list(tmp_path.glob("*.tmp"))
    first._state_path = None  # the "dead" process writes nothing more
    second = JobRunner(state_path=path)  # restart
    again = second.get(done.job_id, "t")
    assert again is not None and again.status == "done" and again.chunks == 3
    lost = second.get(stuck.job_id, "t")
    assert lost is not None and lost.status == "interrupted"
    assert "resubmit" in (lost.error or "")
    assert second.get(stuck.job_id, "other") is None  # tenant check kept
    # an interrupted job is not reused by a new submission of the same document
    assert second.submit("t", "d2", lambda: 1).job_id != stuck.job_id
    gate.set()
    assert second.wait_idle()
    assert "interrupted" in json.loads(path.read_text())["jobs"][1]["status"]


def test_corrupt_state_file_is_ignored(tmp_path):
    path = tmp_path / "jobs.json"
    path.write_text("{not json")
    assert JobRunner(state_path=path).get("x", "t") is None


def test_shutdown_stops_intake_and_interrupts_stragglers(tmp_path):
    import time

    from docu.jobs import ShuttingDownError

    gate = threading.Event()
    runner = JobRunner(state_path=tmp_path / "jobs.json")
    running = runner.submit("t", "d1", lambda: gate.wait(5) or 1)
    time.sleep(0.1)
    queued = runner.submit("t", "d2", lambda: 1)
    runner.shutdown(0.2)
    with pytest.raises(ShuttingDownError):
        runner.submit("t", "d3", lambda: 1)
    assert running.status == queued.status == "interrupted"
    gate.set()
    time.sleep(0.2)
    assert running.status == "interrupted" and queued.status == "interrupted"


def test_shutdown_lets_running_job_finish_within_the_grace(tmp_path):
    import time

    runner = JobRunner(state_path=tmp_path / "jobs.json")

    def slow() -> int:
        time.sleep(0.2)
        return 5

    job = runner.submit("t", "d1", slow)
    runner.shutdown(3)
    assert job.status == "done" and job.chunks == 5


def test_queue_bytes_cap_and_release():
    gate = threading.Event()
    runner = JobRunner(max_queue=4, max_queue_bytes=100)
    runner.submit("t", "d1", lambda: gate.wait(5) or 1, size=60)  # taken by worker
    import time

    time.sleep(0.1)  # running: its bytes no longer count against the queue
    runner.submit("t", "d2", lambda: 1, size=80)
    with pytest.raises(QueueFullError):
        runner.submit("t", "d3", lambda: 1, size=30)
    gate.set()
    assert runner.wait_idle()
    runner.submit("t", "d3", lambda: 1, size=100)  # budget fully released
    assert runner.wait_idle()
