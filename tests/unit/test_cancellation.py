"""Cooperative job cancellation (audit §3 item 8).

Covers the JobManager cancellation state machine (queued → cancelled without
running; running → cancelling → cancelled; finished → refused; unknown → 404
semantics at the API layer) and the run-orchestration side: a cancelled run
is persisted with the ``cancelled`` verdict and never counted as a pass.
"""
from __future__ import annotations

import threading
import time

import pytest

from continuitylab.api.jobs import JobManager
from continuitylab.core.errors import CancelledError

from ._phase2_helpers import make_project, make_scenario


# ---------------------------------------------------------------------------
# JobManager state machine
# ---------------------------------------------------------------------------


def test_cancel_queued_job_never_runs():
    manager = JobManager(max_workers=1)
    gate = threading.Event()
    started = threading.Event()
    ran = []

    def blocker(job):
        started.set()
        gate.wait(10)

    def queued(job):
        ran.append(job.job_id)
        return "ok"

    manager.submit("test", blocker, {})
    assert started.wait(5)
    second = manager.submit("test", queued, {})
    outcome = manager.request_cancel(second.job_id)
    assert outcome == "cancelled"  # queued: cancelled immediately
    gate.set()
    deadline = time.time() + 5
    while time.time() < deadline and manager.get(second.job_id).status != "cancelled":
        time.sleep(0.02)
    job = manager.get(second.job_id)
    assert job.status == "cancelled"
    assert ran == []  # the work function never ran
    manager.shutdown(timeout=5)


def test_cancel_running_job_records_cancelled():
    manager = JobManager(max_workers=1)
    started = threading.Event()
    release = threading.Event()

    def work(job):
        started.set()
        # Cooperative: poll the cancel event like real run orchestration does.
        while not manager.is_cancelled(job):
            if release.wait(0.05):
                break
        raise CancelledError("cancelled at step boundary")

    manager.submit("test", work, {})
    assert started.wait(5)
    job = manager.list(limit=10)[0]
    outcome = manager.request_cancel(job.job_id)
    assert outcome == "cancelling"
    assert manager.get(job.job_id).status == "cancelling"
    release.set()
    deadline = time.time() + 5
    while time.time() < deadline:
        current = manager.get(job.job_id)
        if current.status in ("cancelled", "failed", "succeeded"):
            break
        time.sleep(0.02)
    assert manager.get(job.job_id).status == "cancelled"
    manager.shutdown(timeout=5)


def test_cancel_finished_job_is_refused():
    manager = JobManager(max_workers=1)
    done = threading.Event()

    def work(job):
        done.set()
        return "ok"

    manager.submit("test", work, {})
    assert done.wait(5)
    deadline = time.time() + 5
    while time.time() < deadline and manager.list(limit=10)[0].status != "succeeded":
        time.sleep(0.02)
    job = manager.list(limit=10)[0]
    assert manager.request_cancel(job.job_id) == "finished"
    manager.shutdown(timeout=5)


def test_cancel_unknown_job():
    manager = JobManager(max_workers=1)
    assert manager.request_cancel("nope") is None
    manager.shutdown(timeout=5)


def test_is_cancelled_reflects_request():
    manager = JobManager(max_workers=1)
    started = threading.Event()
    release = threading.Event()

    def work(job):
        started.set()
        release.wait(10)
        return "ok"

    manager.submit("test", work, {})
    assert started.wait(5)
    job = manager.list(limit=10)[0]
    assert manager.is_cancelled(job) is False
    manager.request_cancel(job.job_id)
    assert manager.is_cancelled(job) is True
    release.set()
    manager.shutdown(timeout=5)


# ---------------------------------------------------------------------------
# run orchestration: cancelled runs are honest
# ---------------------------------------------------------------------------


def test_run_scenario_cancelled_at_step_boundary(tmp_path):
    project, services = make_project(tmp_path)
    scenario = make_scenario()
    calls = {"n": 0}

    def cancel_check():
        calls["n"] += 1
        # Checks happen: before start (1), before step 0 (2), before step 1 (3)…
        return calls["n"] >= 3  # cancel before the second action

    with pytest.raises(CancelledError):
        services.orchestrator.run_scenario(
            scenario, [], run_id="run-cancel-test", cancel_check=cancel_check,
        )
    # The record was persisted with the cancelled verdict — never a pass.
    stored = services.db.get_run("run-cancel-test")
    assert stored is not None
    record = stored["record"]
    assert record["verdict"] == "cancelled"
    assert record["reproducibility"]["cancelled"] is True
    assert len(record["steps"]) == 1  # stopped before step 2
    services.close()


def test_run_scenario_cancel_before_start(tmp_path):
    project, services = make_project(tmp_path)
    scenario = make_scenario()
    with pytest.raises(CancelledError, match="before start"):
        services.orchestrator.run_scenario(
            scenario, [], run_id="run-cancel-0", cancel_check=lambda: True,
        )
    # The record is persisted honestly: cancelled verdict, zero steps,
    # never a pass.
    stored = services.db.get_run("run-cancel-0")
    assert stored is not None
    record = stored["record"]
    assert record["verdict"] == "cancelled"
    assert record["steps"] == []
    services.close()