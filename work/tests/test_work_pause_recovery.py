"""Real persisted pause/recovery boundaries across independent Run requests."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from threading import Event, Lock

import pytest
from billing_support import paid_auth as _auth
from sqlalchemy.orm import Session
from test_work_core import _approval_plan, _project, _verified_plan

from app.intelligence.planning import ExecutionPlan, PlanStep
from app.models import WorkJob
from app.services import work_core, work_runner


def _create(client, monkeypatch, plan=_verified_plan):
    monkeypatch.setattr(work_core.planner, "create", plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    response = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Prepare a verified project summary.",
    })
    assert response.status_code == 201, response.text
    return response.json(), headers


def test_queued_pause_persists_and_background_worker_leaves_it_paused(client, monkeypatch, db_session):
    job, headers = _create(client, monkeypatch)
    paused = client.post(f"/work/jobs/{job['id']}/pause", headers=headers)
    assert paused.status_code == 200, paused.text
    assert paused.json()["status"] == "paused"
    assert paused.json()["pause_requested"] is True
    assert all(step["attempts"] == 0 for step in paused.json()["steps"])
    assert work_core.process_next_work_run(db_session) is None
    completed = client.post(f"/work/jobs/{job['id']}/resume", headers=headers)
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "completed"
    assert completed.json()["pause_requested"] is False
    assert completed.json()["worker_active"] is False
    assert completed.json()["proof_available"] is True


def test_pause_waits_for_verification_and_resume_never_repeats_completed_step(client, monkeypatch):
    job, headers = _create(client, monkeypatch)
    entered, release = Event(), Event()
    original = work_core._run_internal

    def slow(db, run, step):
        if step.position == 0:
            entered.set()
            assert release.wait(15)
        return original(db, run, step)

    monkeypatch.setattr(work_core, "_run_internal", slow)
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(client.post, f"/work/jobs/{job['id']}/run", headers=headers)
        try:
            assert entered.wait(10)
            paused = client.post(f"/work/jobs/{job['id']}/pause", headers=headers)
            assert paused.status_code == 200, paused.text
            assert paused.json()["status"] == "running"
            assert paused.json()["pause_requested"] is True
            assert paused.json()["worker_active"] is True
            duplicate = client.post(f"/work/jobs/{job['id']}/resume", headers=headers)
            assert duplicate.status_code == 409, duplicate.text
        finally:
            release.set()
        result = running.result(timeout=15)
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "paused"
    assert result.json()["steps"][0]["status"] == "completed"
    assert result.json()["steps"][0]["verification"]["verified"] is True
    assert all(step["status"] == "pending" for step in result.json()["steps"][1:])
    assert not result.json()["proof_available"]
    completed = client.post(f"/work/jobs/{job['id']}/resume", headers=headers)
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "completed"
    assert completed.json()["steps"][0]["attempts"] == 1
    assert int(completed.json()["consumed"].get("retries", 0)) == 0


def test_pausing_decision_expires_old_scope_and_resume_requests_a_fresh_decision(client, monkeypatch):
    job, headers = _create(client, monkeypatch, _approval_plan)
    waiting = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert waiting["status"] == "waiting_approval"
    old = waiting["approvals"][0]
    paused = client.post(f"/work/jobs/{job['id']}/pause", headers=headers)
    assert paused.status_code == 200, paused.text
    assert paused.json()["approvals"][0]["status"] == "expired"
    denied = client.post(f"/work/jobs/{job['id']}/steps/{old['step_id']}/approve", headers=headers,
                         json={"scope_hash": old["scope_hash"]})
    assert denied.status_code == 409
    resumed = client.post(f"/work/jobs/{job['id']}/resume", headers=headers)
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["status"] == "waiting_approval"
    pending = [approval for approval in resumed.json()["approvals"] if approval["status"] == "pending"]
    assert len(pending) == 1 and pending[0]["scope_hash"] != old["scope_hash"]


@pytest.mark.parametrize("cancel", [False, True])
def test_failure_or_cancellation_during_pause_preserves_the_actual_outcome(client, monkeypatch, cancel):
    job, headers = _create(client, monkeypatch)
    entered, release = Event(), Event()
    original = work_core._run_internal

    def failing(*_args):
        entered.set()
        assert release.wait(15)
        raise RuntimeError("Invocation failed while pause was pending")

    monkeypatch.setattr(work_core, "_run_internal", failing)
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(client.post, f"/work/jobs/{job['id']}/run", headers=headers)
        try:
            assert entered.wait(10)
            assert client.post(f"/work/jobs/{job['id']}/pause", headers=headers).status_code == 200
            if cancel:
                assert client.post(f"/work/jobs/{job['id']}/cancel", headers=headers).status_code == 200
        finally:
            release.set()
        result = running.result(timeout=15)
    assert result.status_code == 200, result.text
    assert result.json()["status"] == ("cancelled" if cancel else "failed")
    assert not result.json()["proof_available"]
    assert not any(event["type"] == "JOB_PAUSED" for event in result.json()["events"])
    if cancel:
        assert result.json()["pause_requested"] is False
        assert client.post(f"/work/jobs/{job['id']}/resume", headers=headers).status_code == 409
    else:
        monkeypatch.setattr(work_core, "_run_internal", original)
        recovered = client.post(f"/work/jobs/{job['id']}/resume", headers=headers)
        assert recovered.status_code == 200, recovered.text
        assert recovered.json()["status"] == "completed"
        assert recovered.json()["pause_requested"] is False
        assert recovered.json()["consumed"]["retries"] == 1


def test_expired_worker_cannot_overwrite_recovery_results(client, monkeypatch, db_session):
    job, headers = _create(client, monkeypatch)
    entered, release = Event(), Event()
    original = work_core._run_internal
    calls = Counter()

    def slow(db, run, step):
        calls[step.position] += 1
        if step.position == 0 and calls[0] == 1:
            entered.set()
            assert release.wait(15)
            return {"answer": "superseded worker output"}, "reasoning", "Stale output"
        return original(db, run, step)

    monkeypatch.setattr(work_core, "_run_internal", slow)
    monkeypatch.setattr(work_runner, "renew", lambda _bind, _id, _token, stop: stop.wait(20))
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(client.post, f"/work/jobs/{job['id']}/run", headers=headers)
        try:
            assert entered.wait(10)
            with Session(bind=db_session.get_bind()) as other_db:
                persisted = other_db.get(WorkJob, job["id"])
                persisted.runner_lease_expires_at = work_core.now() - timedelta(seconds=1)
                other_db.commit()
            recovered = client.post(f"/work/jobs/{job['id']}/resume", headers=headers)
            assert recovered.status_code == 200, recovered.text
            assert recovered.json()["status"] == "completed"
        finally:
            release.set()
        late = running.result(timeout=15)
    assert late.status_code == 200, late.text
    restored = client.get(f"/work/jobs/{job['id']}", headers=headers).json()
    assert restored["status"] == "completed"
    assert restored["steps"][0]["attempts"] == 2
    assert restored["steps"][0]["result"].get("answer") != "superseded worker output"
    assert restored["proof_available"] is True
    late_events = [event for event in restored["events"] if event["type"] == "STEP_RETURNED_AFTER_LEASE_LOSS"]
    assert len(late_events) == 1
    assert late_events[0]["payload"]["verified"] is False
    assert late_events[0]["payload"]["response"]["answer"] == "superseded worker output"


def test_parallel_read_batch_is_verified_before_pause_and_is_not_repeated(client, monkeypatch):
    def plan(goal, *_args, **_kwargs):
        return ExecutionPlan(id="parallel", goal=goal, success_criteria=["verified"], steps=[
            PlanStep(id="web", action="Search the web", kind="tool", tool="web_search"),
            PlanStep(id="docs", action="Search documents", kind="tool", tool="document_search"),
            PlanStep(id="verify", action="Verify", kind="verification", depends_on=["web", "docs"]),
            PlanStep(id="finish", action="Finish", kind="synthesis", depends_on=["verify"]),
        ])

    job, headers = _create(client, monkeypatch, plan)
    entered, release, lock = Event(), Event(), Lock()
    calls = Counter()

    def read(_username, tool, _goal, **_kwargs):
        with lock:
            calls[tool] += 1
            if sum(calls.values()) == 2:
                entered.set()
        assert release.wait(15)
        return {"status": "success", "content": f"Evidence from {tool}"}

    monkeypatch.setattr(work_core, "execute_tool", read)
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(client.post, f"/work/jobs/{job['id']}/run", headers=headers)
        try:
            assert entered.wait(10)
            assert client.post(f"/work/jobs/{job['id']}/pause", headers=headers).status_code == 200
        finally:
            release.set()
        result = running.result(timeout=15)
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "paused"
    assert all(step["verification"]["verified"] for step in result.json()["steps"][:2])
    completed = client.post(f"/work/jobs/{job['id']}/resume", headers=headers)
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "completed"
    assert calls == {"web_search": 1, "document_search": 1}


def test_general_run_hard_process_death_recovers_via_background_pickup(client, monkeypatch, db_session):
    job, headers = _create(client, monkeypatch)
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ)
    env["PYTHONPATH"] = str(root)
    child = subprocess.run([sys.executable, str(Path(__file__).with_name("work_general_restart_child.py")), job["id"]],
                           cwd=root, env=env, capture_output=True, text=True, timeout=90, check=False)
    assert child.returncode == 77, (child.returncode, child.stderr[-1000:])
    deadline = time.monotonic() + work_runner.LEASE_SECONDS + 8
    while True:
        db_session.expire_all()
        recovered = work_core.process_next_work_run(db_session)
        if recovered is not None:
            break
        assert time.monotonic() < deadline, "Interrupted worker lease did not expire"
        time.sleep(0.2)
    assert recovered.status == "completed", recovered.error
    restored = client.get(f"/work/jobs/{job['id']}", headers=headers).json()
    assert restored["steps"][0]["attempts"] == 1
    assert restored["proof_available"] is True
    assert restored["worker_active"] is False
