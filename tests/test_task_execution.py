import json
from datetime import timedelta
from threading import Event

import pytest
from test_finance_api import _auth

from app.database import SessionLocal
from app.finance.data import FinanceDataRateLimitError
from app.finance.workflow import FINANCE_WORKFLOW
from app.models import AgentTask, AgentTaskEvent, Membership, Organization, Subscription
from app.services import task_service
from app.services.artifact_storage import user_artifact_root


@pytest.fixture(autouse=True)
def paid_legacy_unit_owners(db_session):
    """Explicit persisted paid setup for these legacy worker unit fixtures only."""
    for username in ("task-owner", "quota-owner", "daily-quota-owner"):
        organization_id = f"legacy-unit-{username}"
        db_session.add(Organization(id=organization_id, name=username, owner_username=username, plan="pro"))
        db_session.flush()
        db_session.add(Membership(organization_id=organization_id, username=username, role="admin"))
        db_session.add(Subscription(organization_id=organization_id, plan="pro", status="active"))
    db_session.commit()


@pytest.mark.parametrize("status", ["cancelled", "completed", "failed", "running"])
def test_terminal_or_running_tasks_are_never_rearmed(db_session, monkeypatch, status):
    task = task_service.enqueue(db_session, "task-owner", "Test", approval_required=True)
    task.status = status
    db_session.commit()
    monkeypatch.setattr(task_service, "_execute_task", lambda *_: pytest.fail("Must not execute"))
    before = db_session.query(AgentTaskEvent).count()
    assert task_service.run_task(db_session, task).status == status
    assert db_session.query(AgentTaskEvent).count() == before


def test_waiting_for_approval_does_not_duplicate_events(db_session):
    task = task_service.enqueue(db_session, "task-owner", "Test", approval_required=True)
    before = db_session.query(AgentTaskEvent).count()
    for _ in range(2):
        assert task_service.run_task(db_session, task).status == "awaiting_approval"
    assert db_session.query(AgentTaskEvent).count() == before


def test_worker_skips_unapproved_rows_without_starving_ready_work(db_session):
    blocked = task_service.enqueue(db_session, "task-owner", "Blocked", approval_required=True)
    blocked.status = "queued"
    blocked.priority = 100
    db_session.commit()
    ready = task_service.enqueue(db_session, "task-owner", "Ready")
    assert task_service.claim_next(db_session).id == ready.id
    assert task_service.claim_next(db_session) is None


def test_stale_session_cannot_execute_an_already_claimed_task(db_session, monkeypatch):
    task = task_service.enqueue(db_session, "task-owner", "Test")
    with SessionLocal() as worker:
        assert task_service.claim_next(worker).id == task.id
    monkeypatch.setattr(task_service, "_execute_task", lambda *_: pytest.fail("Must not execute twice"))
    assert task_service.run_task(db_session, task).status == "running"
    assert db_session.query(AgentTaskEvent).filter_by(event_type="started").count() == 1


def test_failure_does_not_persist_provider_secrets(db_session, monkeypatch):
    task = task_service.enqueue(db_session, "task-owner", "Test")
    private = "private-token-from-provider-response"

    def fail(*_):
        raise RuntimeError(private)

    monkeypatch.setattr(task_service, "_execute_task", fail)
    result = task_service.run_task(db_session, task)
    assert result.status == "failed"
    assert "RuntimeError" in result.error
    assert private not in result.error
    events = db_session.query(AgentTaskEvent).filter_by(task_id=task.id).all()
    assert private not in json.dumps([event.payload for event in events])


def test_finance_quota_retries_are_durable_bounded_and_not_claimed_early(db_session, monkeypatch):
    task = task_service.enqueue(
        db_session, "quota-owner", "Analyze NVDA", input_data={"workflow": FINANCE_WORKFLOW},
    )

    def rate_limited(*_args):
        raise FinanceDataRateLimitError("private provider detail", provider="alpha_vantage")

    monkeypatch.setattr(task_service, "_execute_task", rate_limited)
    for attempt in (1, 2):
        result = task_service.run_task(db_session, task)
        assert result.status == "queued"
        assert result.retry_count == attempt
        assert result.retry_after > task_service.now().replace(tzinfo=None)
        assert task_service.claim_next(db_session, username="quota-owner") is None
        assert task_service.run_task(db_session, task).retry_count == attempt
        task.retry_after = task_service.now() - timedelta(seconds=1)
        db_session.commit()

    result = task_service.run_task(db_session, task)
    assert result.status == "failed"
    assert result.retry_count == 2
    assert "private provider detail" not in result.error
    events = db_session.query(AgentTaskEvent).filter_by(task_id=task.id).all()
    assert len([item for item in events if item.event_type == "retry_scheduled"]) == 2
    assert len([item for item in events if item.event_type == "failed"]) == 1


def test_finance_daily_quota_schedules_a_next_day_retry(db_session, monkeypatch):
    task = task_service.enqueue(
        db_session, "daily-quota-owner", "Analyze NVDA", input_data={"workflow": FINANCE_WORKFLOW},
    )

    def daily_limited(*_args):
        raise FinanceDataRateLimitError("private daily quota detail", provider="alpha_vantage", retry_after_seconds=86_400)

    monkeypatch.setattr(task_service, "_execute_task", daily_limited)
    before = task_service.now()
    result = task_service.run_task(db_session, task)
    assert result.status == "queued"
    assert result.retry_after.replace(tzinfo=before.tzinfo) >= before + timedelta(hours=23, minutes=59)
    assert "private daily quota detail" not in json.dumps([
        item.payload for item in db_session.query(AgentTaskEvent).filter_by(task_id=task.id).all()
    ])


def test_superseded_finance_worker_stops_before_appending_late_progress(db_session, monkeypatch):
    task = task_service.enqueue(
        db_session, "task-owner", "Analyze NVDA", input_data={"workflow": FINANCE_WORKFLOW},
    )

    def late_workflow(inputs, *, username, run_id, progress):
        with SessionLocal() as other:
            other.query(AgentTask).filter_by(id=run_id).update({"status": "failed"})
            other.commit()
        progress("valuation", "Late progress must not be saved.", 80, None)
        pytest.fail("A superseded worker must stop at its next progress checkpoint")

    monkeypatch.setattr(task_service, "run_company_analysis", late_workflow)
    result = task_service.run_task(db_session, task)
    assert result.status == "failed"
    events = db_session.query(AgentTaskEvent).filter_by(task_id=task.id).all()
    assert not any(item.event_type == "progress" for item in events)
    assert not any(item.event_type in {"completed", "cancelled"} for item in events)


def test_finance_heartbeat_only_refreshes_running_task(db_session):
    task = task_service.enqueue(
        db_session, "task-owner", "Analyze NVDA", input_data={"workflow": FINANCE_WORKFLOW},
    )
    old = task_service.now() - timedelta(minutes=50)
    task.status = "running"
    task.updated_at = old
    db_session.commit()

    assert task_service._heartbeat_once(task.id) is True
    db_session.refresh(task)
    assert task.updated_at.replace(tzinfo=None) > old.replace(tzinfo=None)
    assert db_session.query(AgentTaskEvent).filter_by(task_id=task.id).count() == 1

    task.status = "failed"
    db_session.commit()
    failed_at = task.updated_at
    assert task_service._heartbeat_once(task.id) is False
    db_session.refresh(task)
    assert task.updated_at == failed_at


def test_finance_worker_heartbeats_during_silent_work(db_session, monkeypatch):
    task = task_service.enqueue(
        db_session, "task-owner", "Analyze NVDA", input_data={"workflow": FINANCE_WORKFLOW},
    )
    heartbeat_seen = Event()
    original_beat = task_service._heartbeat_once

    def observed_beat(task_id):
        result = original_beat(task_id)
        if result:
            heartbeat_seen.set()
        return result

    def silent_work(*_):
        assert heartbeat_seen.wait(5), "A live Finance worker should refresh its lease"
        return {"status": "success"}

    monkeypatch.setattr(task_service, "FINANCE_HEARTBEAT_INTERVAL_SECONDS", 0.01)
    monkeypatch.setattr(task_service, "_heartbeat_once", observed_beat)
    monkeypatch.setattr(task_service, "_execute_task", silent_work)
    assert task_service.run_task(db_session, task).status == "completed"
    assert heartbeat_seen.is_set()


def test_superseded_finance_result_discards_unpublished_artifact(db_session, monkeypatch):
    task = task_service.enqueue(
        db_session, "task-owner", "Analyze NVDA", input_data={"workflow": FINANCE_WORKFLOW},
    )
    path = user_artifact_root(task.username) / f"NVDA-{task.id[:24]}-valuation.xlsx"

    def late_result(*_):
        path.write_bytes(b"unpublished model")
        with SessionLocal() as other:
            other.query(AgentTask).filter_by(id=task.id).update({"status": "failed"})
            other.commit()
        return {"status": "completed", "artifacts": [{"name": path.name}]}

    monkeypatch.setattr(task_service, "_execute_task", late_result)
    assert task_service.run_task(db_session, task).status == "failed"
    assert not path.exists()


@pytest.mark.parametrize("fails", [False, True])
def test_cancellation_during_execution_wins_over_late_result(db_session, monkeypatch, fails):
    task = task_service.enqueue(db_session, "task-owner", "Test")

    def execute(*_):
        with SessionLocal() as other:
            other.query(AgentTask).filter_by(id=task.id).update({"status": "cancelled"})
            other.commit()
        if fails:
            raise RuntimeError("Late failure")
        return {"status": "success", "content": "Late output"}

    monkeypatch.setattr(task_service, "_execute_task", execute)
    result = task_service.run_task(db_session, task)
    assert result.status == "cancelled"
    assert result.output_json is None
    assert result.error is None
    assert not db_session.query(AgentTaskEvent).filter(AgentTaskEvent.event_type.in_(["completed", "failed"])).count()


@pytest.mark.parametrize("status", ["cancelled", "completed", "failed", "running", "queued"])
def test_approval_endpoint_cannot_restart_a_task(client, db_session, monkeypatch, status):
    username, headers = _auth(client)
    task = task_service.enqueue(db_session, username, "Test", approval_required=True)
    task.status = status
    db_session.commit()
    monkeypatch.setattr(task_service, "_execute_task", lambda *_: pytest.fail("Must not execute"))
    response = client.post(f"/tasks/{task.id}/approve", headers=headers)
    assert response.status_code == 409
    db_session.refresh(task)
    assert task.status == status
    assert not task.approved


def test_approval_is_single_use_and_respects_worker_mode(client, db_session, monkeypatch):
    from billing_support import grant_paid_code
    username, headers = _auth(client)
    grant_paid_code(client, headers)
    task = task_service.enqueue(db_session, username, "Test", approval_required=True)
    response = client.post(f"/tasks/{task.id}/approve", headers=headers)
    assert response.status_code == 200
    assert response.json()["status"] == "queued"
    assert client.post(f"/tasks/{task.id}/approve", headers=headers).status_code == 409
    assert db_session.query(AgentTaskEvent).filter_by(task_id=task.id, event_type="approved").count() == 1


@pytest.mark.parametrize(
    "endpoint,payload",
    [
        ("/tasks", {"goal": "Test", "approval_required": True}),
        ("/tasks/schedules", {"goal": "Test", "cron": "0 9 * * *"}),
    ],
)
def test_task_and_schedule_reject_unowned_projects(client, db_session, endpoint, payload):
    _, headers = _auth(client)
    response = client.post(endpoint, headers=headers, json={**payload, "project_id": "not-owned"})
    assert response.status_code == 404
    assert db_session.query(AgentTask).count() == 0
