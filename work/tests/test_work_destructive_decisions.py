"""Destructive Work actions require an explicit second, exact-scoped confirmation."""
import pytest
from billing_support import paid_auth as _auth
from test_work_core import _approval_plan, _project
from test_work_decision_expiry import _waiting

from app.models import WorkApproval, WorkJob, WorkStep
from app.services import work_core
from app.services.work_decision_policy import external_action_risk


@pytest.mark.parametrize("payload,capability", [
    ({"target_element": {"name": "Delete account"}, "risk_level": 0}, "browser.click"),
    ({"operation": "delete_record"}, "connector"),
    ({"operation": "remove"}, "connector"),
    ({}, "database.drop"),
])
def test_observed_destructive_operation_cannot_be_downgraded(payload, capability):
    assert external_action_risk("Manage my account", capability, payload, existing_risk=0) == 3


def test_read_only_context_does_not_make_ordinary_external_write_destructive():
    assert external_action_risk("Create an issue", "github.create_issue", {"title": "delete all docs"}) == 2
    assert external_action_risk("Create an issue", "github.create_issue", {}, existing_risk=3) == 3


def test_destructive_request_cannot_be_planned_as_ordinary_external_approval(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _approval_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    created = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Delete all supplier records from the connected website.",
    })
    assert created.status_code == 201, created.text
    result = client.post(f"/work/jobs/{created.json()['id']}/run", headers=headers).json()
    assert result["status"] == "waiting_approval"
    assert result["steps"][0]["risk_level"] == 3
    assert result["approvals"][0]["requires_second_confirmation"] is True


@pytest.mark.parametrize("confirmation", [None, "wrong", "exact"])
def test_critical_review_requires_separate_exact_scope_confirmation(
    client, monkeypatch, db_session, confirmation,
):
    job, headers, step, approval = _waiting(client, monkeypatch)
    persisted_step = db_session.get(WorkStep, step["id"])
    persisted_step.risk_level = 3
    persisted_approval = db_session.get(WorkApproval, approval["id"])
    persisted_approval.risk_level = 3
    persisted_job = db_session.get(WorkJob, job["id"])
    scope = work_core._scope_hash(persisted_job, persisted_step)
    persisted_approval.scope_hash = scope
    db_session.commit()
    body = {"scope_hash": scope}
    if confirmation is not None:
        body["confirmation_scope_hash"] = scope if confirmation == "exact" else "0" * 64
    response = client.post(f"/work/jobs/{job['id']}/steps/{step['id']}/approve",
                           headers=headers, json=body)
    assert response.status_code == (200 if confirmation == "exact" else 409), response.text
    current = client.get(f"/work/jobs/{job['id']}", headers=headers).json()
    assert current["steps"][0]["attempts"] == 0
    assert current["proof_available"] is False
    if confirmation == "exact":
        granted = next(event for event in current["events"] if event["type"] == "APPROVAL_GRANTED")
        assert granted["payload"]["second_confirmation"] is True
        assert granted["payload"]["approval_id"] == approval["id"]
        db_session.refresh(persisted_job)
        db_session.refresh(persisted_step)
        db_session.refresh(persisted_approval)
        assert work_core._approval_authorized(db_session, persisted_job, persisted_step, persisted_approval)
    else:
        assert current["status"] == "waiting_approval"
        assert current["approvals"][0]["status"] == "pending"


def test_legacy_critical_grant_without_confirmation_cannot_execute(client, monkeypatch, db_session):
    job, headers, step, approval = _waiting(client, monkeypatch)
    granted = client.post(f"/work/jobs/{job['id']}/steps/{step['id']}/approve", headers=headers,
                          json={"scope_hash": approval["scope_hash"]})
    assert granted.status_code == 200, granted.text
    persisted_step = db_session.get(WorkStep, step["id"])
    persisted_step.risk_level = 3
    persisted_approval = db_session.get(WorkApproval, approval["id"])
    persisted_approval.risk_level = 3
    persisted_job = db_session.get(WorkJob, job["id"])
    persisted_approval.scope_hash = work_core._scope_hash(persisted_job, persisted_step)
    db_session.commit()
    calls = []
    monkeypatch.setattr(work_core, "_run_internal", lambda *args: calls.append(args))
    response = client.post(f"/work/jobs/{job['id']}/resume", headers=headers)
    assert response.status_code == 200, response.text
    current = response.json()
    assert calls == []
    assert current["status"] == "waiting_approval"
    assert current["steps"][0]["attempts"] == 0 and current["proof_available"] is False
    assert sorted(item["status"] for item in current["approvals"]) == ["expired", "pending"]
