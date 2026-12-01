import json

import pytest
from auth_support import _auth

from app.database import SessionLocal
from app.models import AgentTask, AgentTaskEvent, Membership, Organization, Subscription
from app.services import task_service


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
