"""Remaining legacy workers must enforce current persisted access, not admission history."""
import pytest
from billing_support import paid_auth

from app.database import SessionLocal
from app.models import AgentDefinition, AgentTaskEvent, Project, Subscription
from app.services import task_service


@pytest.mark.parametrize("inputs", [{}, {"workflow": "finance.company_analysis"}, {"agent_definition": {"id": "saved"}}])
@pytest.mark.parametrize("pickup", ["direct", "worker"])
def test_legacy_worker_denies_revoked_paid_access_before_execution(client, db_session, monkeypatch, inputs, pickup):
    username, _ = paid_auth(client)
    task = task_service.enqueue(db_session, username, "Queued while paid", input_data=inputs)
    assert db_session.query(Subscription).first().status == "active"
    with SessionLocal() as billing:
        billing.query(Subscription).update({"status": "past_due"})
        billing.commit()
    monkeypatch.setattr(task_service, "_execute_task", lambda *args: pytest.fail("Unpaid task executed"))
    if pickup == "direct":
        assert task_service.run_task(db_session, task).status == "failed"
    else:
        assert task_service.process_next(db_session) is None
    db_session.refresh(task)
    assert task.status == "failed" and task.started_at is None and task.output_json is None
    assert task.error == "Task execution requires current paid access."
    assert db_session.query(AgentTaskEvent).filter_by(task_id=task.id, event_type="execution_denied").count() == 1
    assert task_service.process_next(db_session) is None
    assert task_service.run_task(db_session, task).status == "failed"


def test_legacy_worker_cannot_finalize_success_after_payment_revocation(client, db_session, monkeypatch):
    username, _ = paid_auth(client)
    task = task_service.enqueue(db_session, username, "Paid legacy work")
    def execute(db, task):
        with SessionLocal() as billing:
            billing.query(Subscription).update({"status": "canceled"})
            billing.commit()
        return {"status": "completed", "message": "Unverified completion"}
    monkeypatch.setattr(task_service, "_execute_task", execute)
    assert task_service.process_next(db_session).status == "failed"
    db_session.refresh(task)
    assert task.output_json is None
    assert db_session.query(AgentTaskEvent).filter_by(task_id=task.id, event_type="completed").count() == 0


def test_legacy_worker_rechecks_project_owner(client, db_session, monkeypatch):
    username, headers = paid_auth(client)
    project = client.post("/projects", headers=headers, json={"name": "Owned at admission"}).json()
    task = task_service.enqueue(db_session, username, "Project task", project_id=project["id"])
    with SessionLocal() as external:
        external.query(Project).filter_by(id=project["id"]).update({"username": "other-owner"})
        external.commit()
    monkeypatch.setattr(task_service, "_execute_task", lambda *args: pytest.fail("Foreign project executed"))
    assert task_service.run_task(db_session, task).status == "failed"
    assert "owned project" in task.error


@pytest.mark.parametrize("change", ["disabled", "deleted", "foreign", "tools", "knowledge"])
@pytest.mark.parametrize("pickup", ["direct", "worker"])
def test_saved_agent_revocation_denies_queued_execution(client, db_session, monkeypatch, change, pickup):
    username, headers = paid_auth(client)
    agent = client.post("/agents/definitions", headers=headers, json={
        "name": "Revocable", "instructions": "Use evidence", "tools": ["web_search"],
        "approval_required": False,
    }).json()
    task = task_service.enqueue(db_session, username, "Research suppliers",
                                input_data={"agent_definition": agent})
    if change == "knowledge":
        task.input_json = {**task.input_json, "agent_definition": {
            **task.input_json["agent_definition"], "knowledge_document_ids": ["revoked-document"],
        }}
        db_session.commit()
    with SessionLocal() as external:
        definition = external.get(AgentDefinition, agent["id"])
        if change == "disabled":
            definition.enabled = 0
        elif change == "deleted":
            external.delete(definition)
        elif change == "foreign":
            definition.username = "other-owner"
        elif change == "tools":
            definition.tools_json = []
        external.commit()
    monkeypatch.setattr(task_service, "_execute_task", lambda *args: pytest.fail("Revoked agent executed"))
    if pickup == "direct":
        assert task_service.run_task(db_session, task).status == "failed"
    else:
        assert task_service.process_next(db_session) is None
    db_session.refresh(task)
    assert task.status == "failed" and task.started_at is None and task.output_json is None
    assert db_session.query(AgentTaskEvent).filter_by(task_id=task.id, event_type="execution_denied").count() == 1


def test_saved_agent_cannot_finalize_after_disable(client, db_session, monkeypatch):
    username, headers = paid_auth(client)
    agent = client.post("/agents/definitions", headers=headers, json={
        "name": "Revocable", "instructions": "Original instructions", "tools": [],
        "approval_required": False,
    }).json()
    task = task_service.enqueue(db_session, username, "Explain this",
                                input_data={"agent_definition": agent})
    def execute(db, task):
        with SessionLocal() as external:
            external.get(AgentDefinition, agent["id"]).enabled = 0
            external.commit()
        return {"status": "completed", "message": "done"}
    monkeypatch.setattr(task_service, "_execute_task", execute)
    assert task_service.run_task(db_session, task).status == "failed"
    assert task.output_json is None
    assert db_session.query(AgentTaskEvent).filter_by(task_id=task.id, event_type="completed").count() == 0
