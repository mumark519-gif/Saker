"""Verify the deployed worker entry point, not just direct service calls."""
import os
import subprocess
import sys
from pathlib import Path

import pytest
from billing_support import paid_auth as _auth
from test_work_core import _project, _verified_plan

from app.models import RuntimeHeartbeat, WorkJob
from app.services import work_core
from scripts import worker


class FakeSession:
    def __init__(self):
        self.rolled_back = False
        self.closed = False

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


def test_dispatch_failure_does_not_starve_other_queues(monkeypatch, caplog):
    sessions = [FakeSession() for _ in range(4)]
    available = iter(sessions)
    visited = []
    monkeypatch.setattr(worker, "SessionLocal", lambda: next(available))

    def failed(db):
        visited.append("work")
        raise RuntimeError("private-token-and-user-data")

    def coding(db):
        visited.append("coding")
        assert db is sessions[2] and sessions[1] is not db
        return object()

    def task(db):
        visited.append("task")
        assert db is sessions[3]
        return None

    monkeypatch.setattr(worker, "reconcile_cancelled_run", lambda db: visited.append("cancellation"))
    monkeypatch.setattr(worker, "process_next_work_run", failed)
    monkeypatch.setattr(worker, "process_next_coding_run", coding)
    monkeypatch.setattr(worker, "process_next", task)
    result = worker.run_worker_cycle()
    assert visited == ["cancellation", "work", "coding", "task"]
    assert result.progressed and result.errors == ("RuntimeError",)
    assert sessions[1].rolled_back
    assert all(db.closed for db in sessions)
    assert "RuntimeError" in caplog.text
    assert "private-token-and-user-data" not in caplog.text


def test_session_creation_error_still_attempts_other_dispatches(monkeypatch):
    sessions = [FakeSession(), FakeSession(), FakeSession()]
    calls = []

    def factory():
        calls.append("session")
        if len(calls) == 1:
            raise ConnectionError("private database address")
        return sessions[len(calls) - 2]

    monkeypatch.setattr(worker, "SessionLocal", factory)
    monkeypatch.setattr(worker, "reconcile_cancelled_run", lambda db: None)
    monkeypatch.setattr(worker, "process_next_work_run", lambda db: None)
    monkeypatch.setattr(worker, "process_next_coding_run", lambda db: None)
    monkeypatch.setattr(worker, "process_next", lambda db: None)
    result = worker.run_worker_cycle()
    assert result.errors == ("ConnectionError",) and not result.progressed
    assert len(calls) == 4 and all(db.closed for db in sessions)


@pytest.mark.parametrize("operation", ["rollback", "close"])
def test_session_cleanup_failure_does_not_skip_later_queues(monkeypatch, caplog, operation):
    sessions = [FakeSession() for _ in range(4)]
    available = iter(sessions)
    visited = []

    def broken_cleanup():
        raise ConnectionError("private cleanup connection data")

    setattr(sessions[0], operation, broken_cleanup)
    monkeypatch.setattr(worker, "SessionLocal", lambda: next(available))

    def work(db):
        visited.append("work")
        raise RuntimeError("private tool data")

    def later(db):
        visited.append("later")
        return None

    monkeypatch.setattr(worker, "reconcile_cancelled_run", work)
    monkeypatch.setattr(worker, "process_next_work_run", later)
    monkeypatch.setattr(worker, "process_next_coding_run", later)
    monkeypatch.setattr(worker, "process_next", later)
    result = worker.run_worker_cycle()
    assert visited == ["work", "later", "later", "later"]
    assert result.errors == ("RuntimeError", "ConnectionError")
    assert all(session.closed for session in sessions[1:])
    assert "private" not in caplog.text


def test_once_reports_failure_and_stops_heartbeat(monkeypatch):
    events = []

    class Ticker:
        def __init__(self, *args):
            pass

        def start(self):
            events.append("start")

        def update(self, phase, cycles, **kwargs):
            events.append((phase, cycles, kwargs))

        def stop(self):
            events.append("stop")

    monkeypatch.setattr(worker, "HeartbeatLoop", Ticker)
    monkeypatch.setattr(worker, "run_worker_cycle", lambda: worker.WorkerCycle(True, ("RuntimeError",)))
    assert worker.main(once=True) == 1
    assert events[-1] == "stop"
    assert ("error", 1, {"error_type": "RuntimeError", "immediate": True}) in events


def test_worker_module_process_completes_queued_run_without_pythonpath(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    created = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Prepare a verified project summary.",
    })
    assert created.status_code == 201, created.text
    job_id = created.json()["id"]
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "-m", "scripts.worker", "--once"], cwd=root, env=env,
        capture_output=True, text=True, timeout=120, check=False,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    db_session.expire_all()
    job = db_session.get(WorkJob, job_id)
    assert job.status == "completed" and job.proof_json
    assert job.runner_token is None
    heartbeat = db_session.query(RuntimeHeartbeat).filter_by(role="worker").one()
    assert heartbeat.phase == "idle" and heartbeat.cycles == 1
    assert client.get(f"/work/jobs/{job_id}", headers=headers).json()["proof_available"]
