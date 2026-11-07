"""Admission deadlines on the canonical Mission runtime, never fake completion."""
from datetime import datetime, timedelta, timezone

from billing_support import paid_auth as _auth
from test_work_core import _project, _verified_plan

from app.models import WorkJob, WorkMission, WorkMissionRun
from app.services import work_core, work_missions
from scripts.scheduler import run_scheduler_cycle


def _create(client, owner, project, deadline):
    return client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Deadline governed research",
        "objective": "Prepare a verified summary", "success_criteria": [{"type": "run_verified"}],
        "deadline_at": deadline,
    })


def test_deadline_timezone_validation_and_persistence(client):
    _, owner = _auth(client)
    project = _project(client, owner)
    for value in ("2030-01-01T10:00:00", "2000-01-01T10:00:00Z", "not-a-time"):
        assert _create(client, owner, project, value).status_code == 422
    created = _create(client, owner, project, "2030-01-01T10:00:00+05:00")
    assert created.status_code == 201, created.text
    mission = created.json()
    assert mission["deadline_at"] == "2030-01-01T05:00:00+00:00"
    assert mission["deadline_elapsed"] is False
    assert client.get(f"/work/missions/{mission['id']}", headers=owner).json()["deadline_at"] == mission["deadline_at"]


def test_elapsed_deadline_rejects_new_admission_but_keeps_idempotent_replay(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    deadline = datetime.now(timezone.utc) + timedelta(days=1)
    mission = _create(client, owner, project, deadline.isoformat()).json()
    path = f"/work/missions/{mission['id']}/runs"
    admitted = client.post(path, headers=owner, json={"trigger_key": "before"})
    assert admitted.status_code == 201, admitted.text
    monkeypatch.setattr(work_missions, "_now", lambda: deadline)
    rejected = client.post(path, headers=owner, json={"trigger_key": "after"})
    assert rejected.status_code == 409, rejected.text
    assert "deadline elapsed" in rejected.text
    replay = client.post(path, headers=owner, json={"trigger_key": "before"})
    assert replay.status_code == 201 and replay.json()["id"] == admitted.json()["id"]
    observed = client.get(f"/work/missions/{mission['id']}", headers=owner).json()
    assert observed["status"] == "paused" and observed["deadline_elapsed"] is True
    assert observed["run_count"] == 1 and observed["runs"][0]["job"]["status"] == "pending"
    resumed = client.post(f"/work/missions/{mission['id']}/state", headers=owner, json={"status": "active"})
    assert resumed.status_code == 409 and "deadline elapsed" in resumed.text


def test_webhook_deadline_rejects_new_event_but_replays_original_run(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    deadline = datetime.now(timezone.utc) + timedelta(days=1)
    mission = _create(client, owner, project, deadline.isoformat()).json()
    token = client.post(f"/work/missions/{mission['id']}/webhook", headers=owner,
                        json={"max_runs": 2}).json()["token"]
    path = f"/work/mission-hooks/{mission['id']}"
    headers = {"X-Falcon-Webhook-Token": token, "X-Falcon-Event-ID": "first"}
    admitted = client.post(path, headers=headers)
    assert admitted.status_code == 202, admitted.text
    monkeypatch.setattr(work_missions, "_now", lambda: deadline)
    rejected = client.post(path, headers={**headers, "X-Falcon-Event-ID": "second"})
    assert rejected.status_code == 409 and "deadline elapsed" in rejected.text
    replay = client.post(path, headers=headers)
    assert replay.status_code == 202 and replay.json()["run_id"] == admitted.json()["run_id"]


def test_webhook_replay_cannot_return_a_run_moved_outside_mission_hub(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    other_project = _project(client, owner)
    mission = _create(client, owner, project, "2030-01-01T00:00:00Z").json()
    token = client.post(f"/work/missions/{mission['id']}/webhook", headers=owner,
                        json={"max_runs": 1}).json()["token"]
    path = f"/work/mission-hooks/{mission['id']}"
    headers = {"X-Falcon-Webhook-Token": token, "X-Falcon-Event-ID": "same"}
    admitted = client.post(path, headers=headers)
    assert admitted.status_code == 202, admitted.text
    job = db_session.query(WorkJob).filter_by(id=admitted.json()["run_id"]).one()
    job.project_id = other_project["id"]
    db_session.commit()
    replay = client.post(path, headers=headers)
    assert replay.status_code == 404, replay.text
    assert admitted.json()["run_id"] not in replay.text


def test_deadline_crossed_during_planning_rolls_back_partial_run(client, monkeypatch, db_session):
    _, owner = _auth(client)
    project = _project(client, owner)
    deadline = datetime.now(timezone.utc) + timedelta(days=1)
    mission = _create(client, owner, project, deadline.isoformat()).json()

    def plan(*args, **kwargs):
        result = _verified_plan(*args, **kwargs)
        monkeypatch.setattr(work_missions, "_now", lambda: deadline)
        return result

    monkeypatch.setattr(work_core.planner, "create", plan)
    result = client.post(f"/work/missions/{mission['id']}/runs", headers=owner, json={"trigger_key": "slow-plan"})
    assert result.status_code == 409, result.text
    assert db_session.query(WorkJob).count() == 0
    assert db_session.query(WorkMissionRun).count() == 0
    db_session.expire_all()
    persisted = db_session.query(WorkMission).filter_by(id=mission["id"]).one()
    assert persisted.status == "paused" and persisted.next_run_at is None


def test_late_scheduled_dispatch_pauses_without_creating_run_or_retrying_planner(client, monkeypatch, db_session):
    now = datetime.now(timezone.utc)
    deadline = now + timedelta(hours=2)
    monkeypatch.setattr(work_missions, "_now", lambda: now)
    _, owner = _auth(client)
    project = _project(client, owner)
    created = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Deadline Routine", "objective": "Prepare summary",
        "success_criteria": [{"type": "run_verified"}], "run_once_at": (now + timedelta(hours=1)).isoformat(),
        "deadline_at": deadline.isoformat(),
    })
    assert created.status_code == 201, created.text
    calls = []
    monkeypatch.setattr(work_core.planner, "create", lambda *args, **kwargs: calls.append(args))
    monkeypatch.setattr(work_missions, "_now", lambda: deadline)
    run_scheduler_cycle(db_session, now=deadline)
    db_session.expire_all()
    mission = db_session.query(WorkMission).filter_by(id=created.json()["id"]).one()
    assert mission.status == "paused" and mission.next_run_at is None
    assert not mission.policy_json.get("schedule_error")
    assert not calls and db_session.query(WorkMissionRun).count() == 0


def test_schedule_cannot_start_at_or_after_deadline(client):
    _, owner = _auth(client)
    project = _project(client, owner)
    deadline = datetime.now(timezone.utc) + timedelta(days=1)
    result = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Impossible schedule", "objective": "Prepare summary",
        "success_criteria": [{"type": "run_verified"}], "run_once_at": deadline.isoformat(),
        "deadline_at": deadline.isoformat(),
    })
    assert result.status_code == 422 and "precede" in result.text
