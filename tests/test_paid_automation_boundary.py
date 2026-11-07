"""Automation admission and stored schedule scope are enforced independently."""

from datetime import datetime, timezone

import pytest
from billing_support import grant_paid_code
from test_finance_api import _auth

from app.models import AgentTask, AuditLogRecord, Automation, ScheduledTask, Subscription
from scripts import scheduler


def _draft(**values):
    return {"name": "Daily research", "instruction": "Prepare sourced research", "schedule": "0 9 * * *", **values}


@pytest.mark.parametrize("prefix", ["", "/api/v1"])
def test_free_automation_creation_denied_without_persistence(client, db_session, prefix):
    _, headers = _auth(client)
    response = client.post(prefix + "/automations", headers=headers, json=_draft())
    assert response.status_code == 403, response.text
    assert db_session.query(Automation).count() == 0
    assert client.post(prefix + "/automations", headers=headers, json=_draft(project_id="missing")).status_code == 404
    assert client.get(prefix + "/automations", headers=headers).status_code == 200


@pytest.mark.parametrize("prefix", ["", "/api/v1"])
def test_automation_downgrade_blocks_edits_and_approval_but_keeps_stop_controls(client, db_session, prefix):
    _, headers = _auth(client)
    grant_paid_code(client, headers)
    created = client.post(prefix + "/automations", headers=headers, json=_draft(enabled=False))
    assert created.status_code == 200, created.text
    automation_id = created.json()["id"]
    db_session.query(Subscription).first().status = "past_due"
    db_session.commit()
    for body in [{"enabled": True}, {"approved": True}, {"instruction": "Changed"}]:
        assert client.patch(prefix + f"/automations/{automation_id}", headers=headers, json=body).status_code == 403
    assert client.post(prefix + f"/automations/{automation_id}/approve", headers=headers).status_code == 403
    row = db_session.get(Automation, automation_id)
    db_session.refresh(row)
    assert not row.enabled and not row.approved and row.instruction == _draft()["instruction"]
    assert (
        client.patch(prefix + f"/automations/{automation_id}", headers=headers, json={"enabled": False}).status_code
        == 200
    )
    assert client.post(prefix + f"/automations/{automation_id}/revoke-approval", headers=headers).status_code == 200
    assert client.delete(prefix + f"/automations/{automation_id}", headers=headers).status_code == 200


def test_automation_project_scope_and_request_validation(client, db_session):
    _, owner = _auth(client)
    project_id = client.post("/projects", headers=owner, json={"name": "Private"}).json()["id"]
    _, other = _auth(client)
    grant_paid_code(client, other)
    assert client.post("/automations", headers=other, json=_draft(project_id=project_id)).status_code == 404
    assert client.post("/automations/validate", headers=other, json=_draft(project_id=project_id)).status_code == 404
    created = client.post("/automations", headers=other, json=_draft())
    assert created.status_code == 200, created.text
    row_id = created.json()["id"]
    assert client.patch(f"/automations/{row_id}", headers=other, json={"project_id": project_id}).status_code == 404
    assert client.post(f"/automations/{row_id}/approve", headers=owner).status_code == 404
    for body in [{"enabled": None}, {"name": None}, {"instruction": None}, {"unexpected": True}]:
        assert client.patch(f"/automations/{row_id}", headers=other, json=body).status_code == 422
    for schedule in ["invalid", "*/0 * * * *", "0-999999999999 * * * *"]:
        assert client.post("/automations/validate", headers=other, json=_draft(schedule=schedule)).status_code == 422
        assert client.patch(f"/automations/{row_id}", headers=other, json={"schedule": schedule}).status_code == 422
    validated = client.post("/automations/validate", headers=owner, json=_draft())
    assert validated.status_code == 200 and validated.json()["next_run_at"]
    assert db_session.query(Automation).count() == 1  # Validation never activates a row.


@pytest.mark.parametrize("kind", ["automation", "scheduled_task"])
@pytest.mark.parametrize("reason", ["unpaid", "foreign_project"])
def test_scheduler_disables_unpaid_or_unowned_stored_schedule_before_enqueue(
    client, db_session, monkeypatch, kind, reason
):
    username, headers = _auth(client)
    project_id = None
    if reason == "foreign_project":
        grant_paid_code(client, headers)
        _, other = _auth(client)
        project_id = client.post("/projects", headers=other, json={"name": "Foreign"}).json()["id"]
    observed_at = datetime(2026, 10, 9, 12, tzinfo=timezone.utc)
    common = {"id": "due", "username": username, "project_id": project_id, "enabled": 1, "next_run_at": observed_at}
    row = (
        Automation(**common, name="Research", instruction="Research", schedule="0 9 * * *", approved=1)
        if kind == "automation"
        else ScheduledTask(**common, goal="Research", cron="0 9 * * *")
    )
    db_session.add(row)
    db_session.commit()

    def forbidden(*args, **kwargs):
        raise AssertionError("Unauthorized scheduled work was enqueued")

    monkeypatch.setattr(scheduler.task_work, "admit", forbidden)
    monkeypatch.setattr(scheduler, "evaluate_due_alerts", lambda *args, **kwargs: [])
    monkeypatch.setattr(scheduler, "refresh_due_feeds", lambda *args, **kwargs: None)
    scheduler.run_scheduler_cycle(db_session, observed_at)
    assert row.enabled == 0 and row.last_run_at is None
    assert db_session.query(AgentTask).count() == 0
    events = db_session.query(AuditLogRecord).filter_by(event="schedule.admission.blocked").all()
    assert len(events) == 1
    assert events[0].details["reason"] == (
        "work_entitlement_unavailable" if reason == "unpaid" else "project_access_unavailable"
    )
    scheduler.run_scheduler_cycle(db_session, observed_at)
    assert db_session.query(AuditLogRecord).filter_by(event="schedule.admission.blocked").count() == 1
