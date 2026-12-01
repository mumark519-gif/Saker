import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event, Lock

import pytest
from billing_support import paid_auth as _auth
from test_work_core import _project, _verified_plan

from app.database import SessionLocal
from app.models import Project, WorkJob, WorkMission, WorkMissionRun
from app.services import work_core, work_missions
from scripts import scheduler
from scripts.scheduler import run_scheduler_cycle


def _create(client, headers, project, due, **extra):
    return client.post("/work/missions", headers=headers, json={
        "project_id": project["id"], "title": "One-time review",
        "objective": "Prepare a verified project summary.",
        "success_criteria": [{"type": "run_verified"}], "run_once_at": due,
        **extra,
    })


def test_once_validation_and_paused_revision_edit(client):
    _, headers = _auth(client)
    project = _project(client, headers)
    due = datetime.now(timezone.utc) + timedelta(days=1)
    for value, extra in [
        (due.replace(tzinfo=None).isoformat(), {}),
        ((due - timedelta(days=2)).isoformat(), {}),
        (due.isoformat(), {"schedule_cron": "0 9 * * *", "max_scheduled_runs": 2}),
        (due.isoformat(), {"max_scheduled_runs": 2}),
    ]:
        assert _create(client, headers, project, value, **extra).status_code == 422
    response = _create(client, headers, project, due.isoformat())
    assert response.status_code == 201, response.text
    mission = response.json()
    path = f"/work/missions/{mission['id']}"
    body = {"run_once_at": (due + timedelta(hours=2)).isoformat(),
            "expected_updated_at": mission["updated_at"]}
    assert client.put(path + "/schedule", headers=headers, json=body).status_code == 409
    paused = client.post(path + "/state", headers=headers, json={"status": "paused"}).json()
    body["expected_updated_at"] = paused["updated_at"]
    _, other = _auth(client)
    assert client.put(path + "/schedule", headers=other, json=body).status_code == 404
    edited = client.put(path + "/schedule", headers=headers, json=body).json()
    assert edited["status"] == "paused" and edited["next_run_at"] is None
    assert edited["run_once_at"] == body["run_once_at"]
    assert client.put(path + "/schedule", headers=headers, json=body).status_code == 409
    resumed = client.post(path + "/state", headers=headers, json={"status": "active"}).json()
    assert resumed["next_run_at"] and not resumed["runs"]
    cancelled = client.post(path + "/state", headers=headers, json={"status": "cancelled"}).json()
    assert cancelled["next_run_at"] is None


@pytest.mark.parametrize("fault_window", [False, True])
def test_once_durable_dispatch_replay_and_verified_completion(client, monkeypatch, db_session, fault_window):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    username, headers = _auth(client)
    project = _project(client, headers)
    due = datetime.now(timezone.utc) + timedelta(days=1)
    response = _create(client, headers, project, due.isoformat())
    assert response.status_code == 201, response.text
    mission = db_session.get(WorkMission, response.json()["id"])
    key = work_missions.once_key(due)
    with pytest.raises(ValueError, match="not due yet"):
        work_missions.trigger_run(db_session, username, mission.id, key)
    db_session.rollback()
    with pytest.raises(ValueError, match="does not match"):
        work_missions.trigger_run(db_session, username, mission.id, "once:forged")
    db_session.rollback()
    run_scheduler_cycle(db_session, due - timedelta(seconds=1))
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission.id).count() == 0
    if fault_window:
        # Durable Run/link committed, scheduler advancement interrupted.
        job = work_missions.trigger_run(db_session, username, mission.id, key, observed_at=due)
        assert work_core.run_job(db_session, job).status == "completed"
    run_scheduler_cycle(db_session, due + timedelta(hours=2))
    db_session.refresh(mission)
    assert mission.status == "paused" and mission.next_run_at is None
    links = db_session.query(WorkMissionRun).filter_by(mission_id=mission.id).all()
    assert len(links) == 1 and links[0].trigger_key == key
    job = work_missions.trigger_run(db_session, username, mission.id, key)
    assert job.id == links[0].job_id
    if not fault_window:
        assert work_core.run_job(db_session, job).status == "completed"
    assert job.proof_json and work_missions.evaluate_run(db_session, mission, job)["status"] == "met"
    run_scheduler_cycle(db_session, due + timedelta(days=10))
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission.id).count() == 1
    with pytest.raises(ValueError, match="already dispatched"):
        work_missions.set_status(db_session, username, mission.id, "active")
    db_session.rollback()


def test_once_waits_for_prior_run_and_cancel_prevents_dispatch(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    username, headers = _auth(client)
    project = _project(client, headers)
    due = datetime.now(timezone.utc) + timedelta(days=1)
    response = _create(client, headers, project, due.isoformat())
    assert response.status_code == 201, response.text
    mission = db_session.get(WorkMission, response.json()["id"])
    preceding = work_missions.trigger_run(db_session, username, mission.id, "manual:preceding")
    run_scheduler_cycle(db_session, due)
    db_session.refresh(mission)
    assert mission.status == "active" and mission.next_run_at is not None
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission.id).count() == 1
    assert work_core.run_job(db_session, preceding).status == "completed"
    run_scheduler_cycle(db_session, due + timedelta(hours=1))
    db_session.refresh(mission)
    assert mission.status == "paused" and mission.next_run_at is None
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission.id).count() == 2

    second = _create(client, headers, project, (due + timedelta(hours=2)).isoformat()).json()
    work_missions.set_status(db_session, username, second["id"], "paused")
    run_scheduler_cycle(db_session, due + timedelta(hours=3))
    assert db_session.query(WorkMissionRun).filter_by(mission_id=second["id"]).count() == 0
    work_missions.set_status(db_session, username, second["id"], "cancelled")
    run_scheduler_cycle(db_session, due + timedelta(days=2))
    assert db_session.query(WorkMissionRun).filter_by(mission_id=second["id"]).count() == 0


def test_once_hard_scheduler_death_recovers_same_durable_run(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    due = datetime.now(timezone.utc) + timedelta(days=1)
    response = _create(client, headers, project, due.isoformat())
    assert response.status_code == 201, response.text
    mission_id = response.json()["id"]
    db_session.commit()
    root = Path(__file__).resolve().parents[1]
    child = subprocess.run(
        [sys.executable, str(Path(__file__).with_name("mission_once_restart_child.py")), mission_id, due.isoformat()],
        cwd=root, env={**os.environ, "PYTHONPATH": str(root), "PYTHON_DOTENV_DISABLED": "1"},
        capture_output=True, text=True, timeout=45, check=False,
    )
    assert child.returncode == 77, "Child did not terminate at the controlled durable fault window"
    db_session.expire_all()
    mission = db_session.get(WorkMission, mission_id)
    assert mission.status == "active" and mission.next_run_at is not None
    link = db_session.query(WorkMissionRun).filter_by(mission_id=mission_id).one()
    committed_job_id = link.job_id
    assert db_session.get(WorkJob, committed_job_id).status == "pending"
    run_scheduler_cycle(db_session, due + timedelta(minutes=1))
    db_session.refresh(mission)
    assert mission.status == "paused" and mission.next_run_at is None
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission_id).one().job_id == committed_job_id
    job = db_session.get(WorkJob, committed_job_id)
    assert work_core.run_job(db_session, job).status == "completed"
    assert work_missions.evaluate_run(db_session, mission, job)["status"] == "met"
    run_scheduler_cycle(db_session, due + timedelta(days=3))
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission_id).count() == 1


def test_scheduler_failure_is_persisted_redacted_and_cleared_by_exact_recovery(client, monkeypatch, db_session, caplog):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    username, headers = _auth(client)
    project = _project(client, headers)
    due = datetime.now(timezone.utc) + timedelta(days=1)
    failed_id = _create(client, headers, project, due.isoformat()).json()["id"]
    healthy_id = _create(client, headers, project, due.isoformat()).json()["id"]
    original = scheduler.trigger_run

    def failing(db, owner, mission_id, key, **kwargs):
        if mission_id == failed_id:
            raise RuntimeError("private-provider-token-do-not-display")
        return original(db, owner, mission_id, key, **kwargs)

    monkeypatch.setattr(scheduler, "trigger_run", failing)
    run_scheduler_cycle(db_session, due)
    failed = client.get(f"/work/missions/{failed_id}", headers=headers).json()
    assert failed["schedule_error"]["code"] == "dispatch_failed"
    assert failed["schedule_error"]["trigger_key"] == work_missions.once_key(due)
    assert failed["status"] == "active" and failed["next_run_at"] and failed["runs"] == []
    assert "private-provider-token" not in str(failed) + caplog.text
    assert db_session.query(WorkMissionRun).filter_by(mission_id=healthy_id).count() == 1
    _, other = _auth(client)
    assert client.get(f"/work/missions/{failed_id}", headers=other).status_code == 404
    manual = work_missions.trigger_run(db_session, username, failed_id, "manual:diagnostic-review")
    db_session.refresh(db_session.get(WorkMission, failed_id))
    assert db_session.get(WorkMission, failed_id).policy_json["schedule_error"]
    assert work_core.run_job(db_session, manual).status == "completed"
    monkeypatch.setattr(scheduler, "trigger_run", original)
    run_scheduler_cycle(db_session, due + timedelta(minutes=1))
    recovery_response = client.get(f"/work/missions/{failed_id}", headers=headers)
    assert recovery_response.status_code == 200, recovery_response.text
    recovered = recovery_response.json()
    assert recovered["schedule_error"] is None and recovered["status"] == "paused"
    assert len(recovered["runs"]) == 2


def test_late_schedule_error_does_not_overwrite_paused_mission(client, db_session):
    username, headers = _auth(client)
    project = _project(client, headers)
    due = datetime.now(timezone.utc) + timedelta(days=1)
    mission_id = _create(client, headers, project, due.isoformat()).json()["id"]
    paused = work_missions.set_status(db_session, username, mission_id, "paused")
    revision = paused.updated_at
    work_missions.record_schedule_error(db_session, username, mission_id, due, work_missions.once_key(due), due)
    db_session.refresh(paused)
    assert "schedule_error" not in paused.policy_json
    assert paused.updated_at == revision and paused.status == "paused"


@pytest.mark.parametrize("recurring", [False, True])
def test_scheduler_dispatch_retry_backoff_and_exhaustion_require_schedule_review(client, monkeypatch, db_session, recurring):
    username, headers = _auth(client)
    project = _project(client, headers)
    due = datetime.now(timezone.utc) + timedelta(days=1)
    extra = {"run_once_at": None, "schedule_cron": "*/15 * * * *", "max_scheduled_runs": 3} if recurring else {}
    mission_id = _create(client, headers, project, due.isoformat(), **extra).json()["id"]
    mission = db_session.get(WorkMission, mission_id)
    mission.next_run_at = due
    db_session.commit()
    calls = []

    def failing(*args, **kwargs):
        calls.append(args[2])
        raise RuntimeError("controlled dispatch failure")

    monkeypatch.setattr(scheduler, "trigger_run", failing)
    run_scheduler_cycle(db_session, due)
    run_scheduler_cycle(db_session, due + timedelta(seconds=59))
    assert len(calls) == 1
    # A late duplicate diagnostic during backoff cannot consume another attempt.
    work_missions.record_schedule_error(db_session, username, mission_id, due,
                                       ("schedule:" if recurring else "once:") + due.isoformat(), due)
    assert db_session.get(WorkMission, mission_id).policy_json["schedule_error"]["attempts"] == 1
    run_scheduler_cycle(db_session, due + timedelta(seconds=60))
    run_scheduler_cycle(db_session, due + timedelta(seconds=179))
    assert len(calls) == 2
    run_scheduler_cycle(db_session, due + timedelta(seconds=180))
    run_scheduler_cycle(db_session, due + timedelta(days=3))
    assert len(calls) == 3
    paused = client.get(f"/work/missions/{mission_id}", headers=headers).json()
    assert paused["status"] == "paused" and paused["next_run_at"] is None
    assert paused["schedule_error"]["exhausted"] is True
    assert paused["schedule_error"]["attempts"] == 3 and paused["runs"] == []
    assert client.post(f"/work/missions/{mission_id}/state", headers=headers, json={"status": "active"}).status_code == 409
    edited = client.put(f"/work/missions/{mission_id}/schedule", headers=headers, json={
        "expected_updated_at": paused["updated_at"],
        **({"schedule_cron": "*/15 * * * *", "max_scheduled_runs": 3} if recurring
           else {"run_once_at": (due + timedelta(days=1)).isoformat()}),
    })
    assert edited.status_code == 200, edited.text
    assert edited.json()["schedule_error"] is None and edited.json()["status"] == "paused"
    assert client.post(f"/work/missions/{mission_id}/state", headers=headers, json={"status": "active"}).status_code == 200


def test_overlapping_schedulers_cannot_repeat_planning_before_failure_backoff(client, monkeypatch, db_session):
    _, headers = _auth(client)
    project = _project(client, headers)
    due = datetime.now(timezone.utc) + timedelta(days=1)
    mission_id = _create(client, headers, project, due.isoformat()).json()["id"]
    db_session.commit()
    planner_entered, second_snapshot, release = Event(), Event(), Event()
    calls, scheduling_calls = [], []
    counter_lock = Lock()
    original = scheduler._schedule_mission

    def failing_plan(*args, **kwargs):
        calls.append("planner")
        planner_entered.set()
        assert release.wait(15), "Parent did not release controlled planner"
        raise RuntimeError("controlled overlapping admission failure")

    def observed_schedule(*args, **kwargs):
        with counter_lock:
            scheduling_calls.append("snapshot")
            if len(scheduling_calls) == 2:
                second_snapshot.set()
        return original(*args, **kwargs)

    def cycle():
        with SessionLocal() as db:
            run_scheduler_cycle(db, due)

    monkeypatch.setattr(work_core.planner, "create", failing_plan)
    monkeypatch.setattr(scheduler, "_schedule_mission", observed_schedule)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(cycle)
        assert planner_entered.wait(15), "First scheduler did not enter planner"
        second = pool.submit(cycle)
        try:
            assert second_snapshot.wait(15), "Second scheduler did not observe the same due Mission"
        finally:
            release.set()
        first.result(timeout=20)
        second.result(timeout=20)
    db_session.expire_all()
    mission = db_session.get(WorkMission, mission_id)
    assert calls == ["planner"]
    assert mission.policy_json["schedule_error"]["attempts"] == 1
    assert mission.status == "active" and mission.next_run_at is not None
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission_id).count() == 0


def test_scheduled_admission_integrity_failure_rolls_back_partial_run_and_retains_backoff(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    due = datetime.now(timezone.utc) + timedelta(days=1)
    mission_id = _create(client, headers, project, due.isoformat()).json()["id"]
    original = work_missions.create_job
    admitted_ids = []

    def broken_admission(db, username, project_id, *args, **kwargs):
        job = original(db, username, project_id, *args, **kwargs)
        admitted_ids.append(job.id)
        # Force a real ORM flush failure after partial Run/steps admission.
        db.add(Project(id=project_id, username=username, name="Controlled duplicate primary key"))
        db.flush()
        return job

    monkeypatch.setattr(work_missions, "create_job", broken_admission)
    run_scheduler_cycle(db_session, due)
    run_scheduler_cycle(db_session, due + timedelta(seconds=30))
    db_session.expire_all()
    mission = db_session.get(WorkMission, mission_id)
    assert len(admitted_ids) == 1
    assert mission.policy_json["schedule_error"]["attempts"] == 1
    assert mission.status == "active"
    assert db_session.get(WorkJob, admitted_ids[0]) is None
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission_id).count() == 0
