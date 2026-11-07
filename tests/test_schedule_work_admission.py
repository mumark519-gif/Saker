"""Scheduled task/Automation occurrences admit only canonical Work, atomically."""

from datetime import datetime, timedelta, timezone

import pytest
from billing_support import paid_auth
from test_finance_workflow import _provider

from app.database import SessionLocal
from app.finance import data
from app.models import (
    AgentTask,
    AuditLogRecord,
    Automation,
    Project,
    ScheduledTask,
    UsageRecord,
    WorkCheckpoint,
    WorkJob,
)
from app.services import task_work, work_core
from scripts import scheduler


def _seed(client, kind, **values):
    username, headers = paid_auth(client)
    observed = datetime(2026, 10, 10, 9, tzinfo=timezone.utc)
    common = dict(id="schedule-source", username=username, enabled=1, next_run_at=observed, **values)
    row = (
        Automation(**common, name="Company analysis", instruction="Analyze NVDA", schedule="0 9 * * *", approved=1)
        if kind == "automation"
        else ScheduledTask(**common, goal="Analyze NVDA", cron="0 9 * * *")
    )
    with SessionLocal() as db:
        db.add(row)
        db.commit()
    return username, headers, observed, type(row)


@pytest.mark.parametrize("kind", ["automation", "scheduled_task"])
def test_schedule_admits_work_once_and_independent_worker_produces_proof(client, monkeypatch, kind):
    monkeypatch.setattr(data, "create_finance_data_provider", _provider)
    username, headers, observed, model = _seed(client, kind)
    with SessionLocal() as db:
        scheduler.run_scheduler_cycle(db, observed)
        scheduler.run_scheduler_cycle(db, observed)
        assert db.query(AgentTask).count() == 0
        job = db.query(WorkJob).one()
        job_id = job.id
        assert job.status == "pending" and job.started_at is None
        assert job.plan_json["schedule_source"] == {
            "id": "schedule-source",
            "kind": kind,
            "occurrence": observed.isoformat(),
        }
        assert db.get(Project, job.project_id).username == username
        assert db.query(WorkCheckpoint).filter_by(job_id=job.id).count() == 1
        assert db.query(UsageRecord).filter_by(username=username, kind="work_run").count() == 1
        assert db.query(AuditLogRecord).filter_by(event="schedule.work.admitted").count() == 1
        saved = db.get(model, "schedule-source")
        assert scheduler._utc(saved.last_run_at) == observed
        assert scheduler._utc(saved.next_run_at) == observed + timedelta(days=1)
    with SessionLocal() as worker:
        assert work_core.process_next_work_run(worker).status == "completed"
    result = client.get(f"/tasks/{job_id}", headers=headers).json()
    assert result["proof_available"] and result["status"] == "completed"
    assert client.get(f"/work/jobs/{job_id}/proof", headers=headers).status_code == 200


@pytest.mark.parametrize("kind", ["automation", "scheduled_task"])
def test_stale_scheduler_cannot_duplicate_claimed_occurrence(client, kind):
    _, _, observed, model = _seed(client, kind)
    dispatch = scheduler._schedule_automation if kind == "automation" else scheduler._schedule_task
    with SessionLocal() as first, SessionLocal() as stale:
        current = first.get(model, "schedule-source")
        old = stale.get(model, "schedule-source")
        dispatch(first, current, observed)
        dispatch(stale, old, observed)
        assert stale.query(WorkJob).count() == 1
        assert stale.query(UsageRecord).filter_by(kind="work_run").count() == 1
        assert stale.query(AuditLogRecord).filter_by(event="schedule.work.admitted").count() == 1


@pytest.mark.parametrize("kind", ["automation", "scheduled_task"])
def test_checkpoint_failure_rolls_back_due_advance_then_restart_admits_one_run(client, monkeypatch, kind):
    username, _, observed, model = _seed(client, kind)
    checkpoint = task_work.checkpoint

    def fail(*args, **kwargs):
        raise RuntimeError("PRIVATE-ADMISSION-DETAIL")

    monkeypatch.setattr(task_work, "checkpoint", fail)
    with SessionLocal() as db:
        scheduler.run_scheduler_cycle(db, observed)
        saved = db.get(model, "schedule-source")
        assert scheduler._utc(saved.next_run_at) == observed and saved.last_run_at is None and saved.enabled
        assert db.query(WorkJob).count() == db.query(WorkCheckpoint).count() == 0
        assert db.query(UsageRecord).filter_by(username=username, kind="work_run").count() == 0
        assert db.query(AuditLogRecord).filter_by(event="schedule.work.admitted").count() == 0
    monkeypatch.setattr(task_work, "checkpoint", checkpoint)
    with SessionLocal() as restarted:
        scheduler.run_scheduler_cycle(restarted, observed)
        assert restarted.query(WorkJob).count() == 1
        assert scheduler._utc(restarted.get(model, "schedule-source").next_run_at) > observed


@pytest.mark.parametrize("kind", ["automation", "scheduled_task"])
def test_changed_schedule_goal_fences_stale_admission(client, kind):
    _, _, observed, model = _seed(client, kind)
    dispatch = scheduler._schedule_automation if kind == "automation" else scheduler._schedule_task
    with SessionLocal() as stale:
        original = stale.get(model, "schedule-source")
        with SessionLocal() as editor:
            saved = editor.get(model, original.id)
            if kind == "automation":
                saved.instruction = "Analyze AMD"
            else:
                saved.goal = "Analyze AMD"
            editor.commit()
        dispatch(stale, original, observed)
        assert stale.query(WorkJob).count() == 0
        assert scheduler._utc(original.next_run_at) == observed and original.last_run_at is None
        dispatch(stale, original, observed)
        assert stale.query(WorkJob).one().goal == "Analyze AMD"


def test_revoked_automation_approval_fences_stale_scheduler(client):
    _, _, observed, model = _seed(client, "automation", approval_required=1)
    with SessionLocal() as stale:
        original = stale.get(model, "schedule-source")
        with SessionLocal() as editor:
            editor.get(model, original.id).approved = 0
            editor.commit()
        scheduler._schedule_automation(stale, original, observed)
        assert stale.query(WorkJob).count() == 0
        assert not original.approved and original.last_run_at is None
        assert scheduler._utc(original.next_run_at) == observed


def test_automation_pending_approval_creates_no_job_and_preserves_last_run(client):
    _, _, observed, model = _seed(client, "automation", approval_required=1)
    with SessionLocal() as db:
        row = db.get(model, "schedule-source")
        row.approved = 0
        db.commit()
        scheduler.run_scheduler_cycle(db, observed)
        assert db.query(WorkJob).count() == db.query(AgentTask).count() == 0
        db.refresh(row)
        assert row.last_run_at is None and scheduler._utc(row.next_run_at) > observed
