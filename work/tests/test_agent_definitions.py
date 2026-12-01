from uuid import uuid4

from billing_support import paid_auth as _auth

from app.models import AgentTask, AuditLogRecord, SkillInstallation, WorkJob
from app.services import task_service


def _agent_payload(**overrides):
    return {
        "name": "Investment researcher",
        "description": "Auditable company research",
        "instructions": "Use evidence, identify uncertainty, and never invent completed actions.",
        "model_mode": "reasoning",
        "tools": ["web_search", "document_search", "python"],
        "knowledge_document_ids": [],
        "approval_required": True,
        **overrides,
    }


def _other_auth(client):
    suffix = uuid4().hex[:8]
    username = f"agent-other-{suffix}"
    password = "testpassword"
    assert (
        client.post(
            "/register", json={"username": username, "password": password, "email": f"{suffix}@example.com"}
        ).status_code
        == 200
    )
    token = client.post("/login", data={"username": username, "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_agent_definition_crud_scope_and_snapshot_run(client, db_session):
    _, headers = _auth(client)
    project = client.post("/projects", headers=headers, json={"name": "Agent project", "description": ""}).json()
    created = client.post("/agents/definitions", headers=headers, json=_agent_payload(project_id=project["id"]))
    assert created.status_code == 201, created.text
    agent = created.json()
    assert agent["tools"] == ["web_search", "document_search", "python"]
    assert client.get("/agents/definitions", headers=headers).json()["agents"][0]["id"] == agent["id"]

    run = client.post(f"/agents/definitions/{agent['id']}/runs", headers=headers, json={"goal": "Analyze NVIDIA"})
    assert run.status_code == 201, run.text
    assert run.json()["status"] == "awaiting_approval"
    task = db_session.get(WorkJob, run.json()["id"])
    assert run.json()["work_job_id"] == task.id
    assert db_session.get(AgentTask, task.id) is None
    assert task.plan_json["agent_definition"]["instructions"] == agent["instructions"]

    updated = client.patch(
        f"/agents/definitions/{agent['id']}",
        headers=headers,
        json={"instructions": "Updated future instructions", "enabled": False},
    )
    assert updated.status_code == 200
    db_session.expire_all()
    assert db_session.get(WorkJob, task.id).plan_json["agent_definition"]["instructions"] == agent["instructions"]
    assert (
        client.post(
            f"/agents/definitions/{agent['id']}/runs", headers=headers, json={"goal": "Should not run"}
        ).status_code
        == 409
    )

    other = _other_auth(client)
    assert client.get(f"/agents/definitions/{agent['id']}/runs", headers=other).status_code == 404
    assert client.delete(f"/agents/definitions/{agent['id']}", headers=other).status_code == 404
    assert client.delete(f"/agents/definitions/{agent['id']}", headers=headers).status_code == 204


def test_agent_definition_rejects_unowned_scope_and_unknown_tools(client):
    _, owner = _auth(client)
    project = client.post("/projects", headers=owner, json={"name": "Private", "description": ""}).json()
    other = _other_auth(client)
    assert (
        client.post("/agents/definitions", headers=other, json=_agent_payload(project_id=project["id"])).status_code
        == 404
    )
    assert (
        client.post("/agents/definitions", headers=owner, json=_agent_payload(tools=["shell_escape"])).status_code
        == 422
    )
    assert (
        client.post(
            "/agents/definitions", headers=owner, json=_agent_payload(knowledge_document_ids=["missing"])
        ).status_code
        == 404
    )


def test_unauthorized_plan_is_persisted_as_safe_failed_run(client, db_session, monkeypatch):
    from app.intelligence.own_module import AgentToolPermissionError

    def denied(*args, **kwargs):
        raise AgentToolPermissionError("private diagnostic must not reach API")
    monkeypatch.setattr(task_service.falcon_own_module, "run", denied)
    username, headers = _auth(client)
    agent = client.post("/agents/definitions", headers=headers,
                        json=_agent_payload(approval_required=False)).json()
    # Retained pre-migration rows must still fail safely in the compatibility worker.
    task = task_service.enqueue(db_session, username, "Research a supplier",
                                input_data={"agent_definition": agent})
    assert task_service.run_task(db_session, task).status == "failed"
    db_session.expire_all()
    listed = client.get(f"/agents/definitions/{agent['id']}/runs", headers=headers).json()["runs"][0]
    assert listed["status"] == "failed"
    assert "unauthorized tool" in listed["error"]
    assert "private diagnostic" not in str(listed)
    assert any(event["type"] == "failed" for event in listed["events"])


def test_legacy_saved_agent_run_executes_snapshot_through_task_runtime(client, db_session, monkeypatch):
    captured = {}

    def run_own_module(goal, **kwargs):
        captured.update({"goal": goal, **kwargs})
        return {"status": "complete", "response": "done"}

    monkeypatch.setattr(task_service.falcon_own_module, "run", run_own_module)
    username, headers = _auth(client)
    agent = client.post("/agents/definitions", headers=headers, json=_agent_payload(approval_required=False)).json()
    task = task_service.enqueue(db_session, username, "Research a supplier", input_data={
        "agent_definition": agent, "context": {"region": "EU", "available_skills": [{"id": "forged"}]},
    })
    db_session.add(SkillInstallation(username=task.username, skill_id="deep-research",
                                    enabled=1, installed_version="1.0.0"))
    db_session.commit()
    finished = task_service.run_task(db_session, task)
    assert finished.status == "completed"
    assert captured["goal"] == "Research a supplier"
    assert captured["context"]["region"] == "EU"
    assert [skill["id"] for skill in captured["context"]["available_skills"]] == ["deep-research"]
    assert captured["context"]["available_skills"][0]["grants_tool_permissions"] is False
    assert captured["allowed_tools"] == ("web_search", "document_search", "python")
    assert captured["knowledge_document_ids"] == ()
    listed = client.get(f"/agents/definitions/{agent['id']}/runs", headers=headers).json()["runs"]
    assert listed[0]["id"] == task.id and listed[0]["status"] == "completed"
    assert any(event["type"] == "agent_configured" for event in listed[0]["events"])
    audit_events = {row.event for row in db_session.query(AuditLogRecord).all()}
    assert "agent.definition.created" in audit_events
    next_task = task_service.enqueue(db_session, username, "Research another supplier",
                                    input_data={"agent_definition": agent})
    installation = db_session.get(SkillInstallation, (task.username, "deep-research"))
    installation.enabled = 0
    db_session.commit()
    assert task_service.run_task(db_session, next_task).status == "completed"
    assert captured["context"]["available_skills"] == []
    assert captured["allowed_tools"] == ("web_search", "document_search", "python")
