from datetime import datetime, timedelta, timezone

from test_finance_api import _auth
from test_work_core import _project, _verified_plan

from app.models import WorkMission, WorkMissionRun
from app.services import work_core, work_missions
from scripts.scheduler import run_scheduler_cycle


def _mission(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    username, headers = _auth(client)
    project = _project(client, headers)
    response = client.post("/work/missions", headers=headers, json={
        "project_id": project["id"], "title": "Recover scheduled briefing",
        "objective": "Prepare a verified project summary.",
        "success_criteria": [{"type": "run_verified"}],
        "schedule_cron": "*/15 * * * *", "max_scheduled_runs": 2,
    })
    assert response.status_code == 201, response.text
    mission = db_session.get(WorkMission, response.json()["id"])
    due = datetime(2026, 10, 1, 9, tzinfo=timezone.utc)
    mission.next_run_at = due
    db_session.commit()
    return username, mission, due


def test_replay_after_completed_run_commit_does_not_consume_another_slot(client, monkeypatch, db_session):
    username, mission, due = _mission(client, monkeypatch, db_session)
    job = work_missions.trigger_run(db_session, username, mission.id, f"schedule:{due.isoformat()}")
    assert work_core.run_job(db_session, job).status == "completed"
    assert job.proof_json
    # Reproduce the persisted fault window: the Run/link/checkpoint committed,
    # but the scheduler never committed Mission advancement.
    db_session.refresh(mission)
    assert mission.next_run_at.replace(tzinfo=timezone.utc) == due
    run_scheduler_cycle(db_session, due)
    db_session.refresh(mission)
    assert mission.status == "active"
    assert mission.next_run_at.replace(tzinfo=timezone.utc) == due + timedelta(minutes=15)
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission.id).count() == 1
    run_scheduler_cycle(db_session, mission.next_run_at)
    db_session.refresh(mission)
    assert mission.status == "paused" and mission.next_run_at is None
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission.id).count() == 2


def test_missed_ticks_coalesce_without_overlapping_active_run(client, monkeypatch, db_session):
    _, mission, due = _mission(client, monkeypatch, db_session)
    observed = due + timedelta(hours=2)
    run_scheduler_cycle(db_session, observed)
    db_session.refresh(mission)
    assert mission.status == "active"
    first_next = mission.next_run_at.replace(tzinfo=timezone.utc)
    assert first_next == observed + timedelta(minutes=15)
    run_scheduler_cycle(db_session, first_next + timedelta(hours=1))
    db_session.refresh(mission)
    assert mission.status == "active"
    assert mission.next_run_at.replace(tzinfo=timezone.utc) > first_next + timedelta(hours=1)
    assert mission.last_run_at.replace(tzinfo=timezone.utc) == due
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission.id).count() == 1
