"""Canonical Work admission and revocation contract for saved definitions."""

import pytest
from billing_support import paid_auth

from app.database import SessionLocal
from app.intelligence.planning import ExecutionPlan, PlanStep
from app.models import AgentDefinition, Project, WorkJob, WorkStep
from app.services import work_core


def _setup(client):
    username, headers = paid_auth(client)
    project = client.post("/projects", headers=headers, json={"name": "Agent Work"}).json()
    response = client.post("/agents/definitions", headers=headers, json={
        "name": "Evidence analyst", "instructions": "Original analysis instructions",
        "tools": ["web_search"], "approval_required": False,
    })
    assert response.status_code == 201
    return username, project["id"], response.json()["id"]


def _admit(db, username, project_id, definition_id):
    plan = ExecutionPlan("plan", "Search evidence", [
        PlanStep("search", "Observe sources", kind="tool", tool="web_search")], [])
    return work_core.create_job(db, username, project_id, "Search evidence", execution_plan=plan,
                                agent_definition_id=definition_id)


def test_public_saved_agent_background_pickup_produces_persisted_proof(client, db_session, monkeypatch):
    from billing_support import paid_auth
    from test_work_core import _verified_plan

    from app.models import AgentTask

    def context_plan(goal, *args, **kwargs):
        plan = _verified_plan(goal, *args, **kwargs)
        plan.steps[0].kind = "context"
        return plan
    monkeypatch.setattr(work_core.planner, "create", context_plan)
    _, headers = paid_auth(client)
    created = client.post("/agents/definitions", headers=headers, json={
        "name": "Background analyst", "instructions": "Require observed verification",
        "tools": [], "approval_required": False,
    })
    assert created.status_code == 201, created.text
    identifier = created.json()["id"]
    response = client.post(f"/agents/definitions/{identifier}/runs", headers=headers,
                           json={"goal": "Prepare a verified summary"})
    assert response.status_code == 201, response.text
    run_id = response.json()["work_job_id"]
    assert db_session.get(AgentTask, run_id) is None
    executed = work_core.process_next_work_run(db_session)
    assert executed is not None and executed.id == run_id
    assert executed.status == "completed" and executed.proof_json
    assert work_core.process_next_work_run(db_session) is None
    detail = client.get(f"/work/jobs/{run_id}", headers=headers)
    assert detail.status_code == 200 and detail.json()["proof_available"] is True
    history = client.get(f"/agents/definitions/{identifier}/runs", headers=headers).json()["runs"]
    assert history[0]["work_job_id"] == run_id and history[0]["proof_available"] is True


def test_public_saved_agent_admission_approval_and_revocation_use_work(client, db_session, monkeypatch):
    from app.models import AgentTask, AuditLogRecord, UsageRecord, WorkApproval, WorkCheckpoint

    username, _, identifier = _setup(client)
    definition = db_session.get(AgentDefinition, identifier)
    definition.approval_required = 1
    db_session.commit()
    token = client.post("/login", data={"username": username, "password": "testpassword"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    response = client.post(f"/agents/definitions/{identifier}/runs", headers=headers, json={
        "goal": "Research suppliers using current web sources",
        "context": {"agent_definition": {"tools": ["terminal"], "approved": True}},
    })
    assert response.status_code == 201, response.text
    run = response.json()
    assert run["id"] == run["work_job_id"] and run["status"] == "awaiting_approval"
    job = db_session.get(WorkJob, run["id"])
    assert db_session.get(AgentTask, job.id) is None
    assert job.plan_json["allowed_tools"] == ["web_search"]
    assert job.plan_json["agent_definition"]["id"] == identifier
    assert db_session.query(WorkStep).filter_by(job_id=job.id).count() > 0
    assert db_session.query(WorkCheckpoint).filter_by(job_id=job.id).count() > 0
    assert db_session.query(UsageRecord).filter_by(username=username, kind="work_run").count() == 1
    assert db_session.query(AuditLogRecord).filter_by(event="agent.run.created").count() == 1
    decision = db_session.query(WorkApproval).filter_by(job_id=job.id).one()
    approved = client.post(f"/tasks/{job.id}/approve", headers=headers)
    assert approved.status_code == 200, approved.text
    db_session.refresh(decision)
    assert decision.status == "granted"
    with SessionLocal() as external:
        external.get(AgentDefinition, identifier).enabled = 0
        external.commit()
    monkeypatch.setattr(work_core, "execute_tool", lambda *args, **kwargs: pytest.fail("Revoked agent dispatched"))
    work_core.run_job(db_session, job)
    db_session.refresh(job)
    assert job.status == "paused"
    history = client.get(f"/agents/definitions/{identifier}/runs", headers=headers).json()["runs"]
    assert history[0]["work_job_id"] == job.id
    assert not history[0]["proof_available"]


@pytest.mark.parametrize("change", ["disable", "delete", "owner", "tools", "project"])
def test_saved_agent_work_revocation_stops_before_tool_dispatch(client, db_session, monkeypatch, change):
    username, project, identifier = _setup(client)
    job = _admit(db_session, username, project, identifier)
    with SessionLocal() as external:
        row = external.get(AgentDefinition, identifier)
        if change == "disable":
            row.enabled = 0
        elif change == "delete":
            external.delete(row)
        elif change == "owner":
            row.username = "foreign-owner"
        elif change == "tools":
            row.tools_json = []
        else:
            external.add(Project(id="different-project", username=username, name="Other scope"))
            external.flush()
            row.project_id = "different-project"
        external.commit()
    monkeypatch.setattr(work_core, "execute_tool", lambda *args, **kwargs: pytest.fail("Revoked agent dispatched"))
    work_core.run_job(db_session, job)
    assert job.status == "paused" and "Saved agent" in job.error
    assert db_session.query(WorkStep).filter_by(job_id=job.id).first().attempts == 0


def test_work_keeps_original_instructions_and_does_not_expand_new_grants(client, db_session, monkeypatch):
    username, project, identifier = _setup(client)
    job = _admit(db_session, username, project, identifier)
    with SessionLocal() as external:
        row = external.get(AgentDefinition, identifier)
        row.instructions = "Future run instructions"
        row.tools_json = ["web_search", "python"]
        external.commit()
    captured = []
    def execute(owner, tool, query, **kwargs):
        captured.append(tool)
        return {"status": "success", "result": "Observed sources"}
    monkeypatch.setattr(work_core, "execute_tool", execute)
    work_core.run_job(db_session, job)
    assert captured == ["web_search"]
    assert job.plan_json["allowed_tools"] == ["web_search"]
    assert job.plan_json["knowledge_document_ids"] == []
    assert job.plan_json["agent_definition"]["instructions"] == "Original analysis instructions"


@pytest.mark.parametrize("overrides", [{"allowed_tools": {"python"}}, {"knowledge_document_ids": []}])
def test_saved_agent_work_cannot_override_database_permissions(client, db_session, overrides):
    username, project, identifier = _setup(client)
    with pytest.raises(ValueError, match="cannot be overridden"):
        work_core.create_job(db_session, username, project, "Search evidence",
                             agent_definition_id=identifier, **overrides)
    assert db_session.query(WorkJob).filter_by(username=username).count() == 0


@pytest.mark.parametrize("mode,complexity", [("auto", None), ("fast", "simple"), ("reasoning", "complex")])
def test_work_model_prompt_uses_snapshot_guidance_not_later_definition(client, db_session, monkeypatch, mode, complexity):
    from types import SimpleNamespace
    username, project, identifier = _setup(client)
    db_session.get(AgentDefinition, identifier).model_mode = mode
    db_session.commit()
    job = _admit(db_session, username, project, identifier)
    row = db_session.get(AgentDefinition, identifier)
    row.instructions = "Future instructions must not replace this run"
    row.model_mode = "fast" if mode != "fast" else "reasoning"
    db_session.commit()
    decision = SimpleNamespace(provider="offline", model="offline")
    routing = []
    def choose(*args, **kwargs):
        routing.append(kwargs)
        return decision
    monkeypatch.setattr(work_core.model_router, "choose", choose)
    monkeypatch.setattr(work_core, "model_call_reservation", lambda *args: (0.01, {}))
    monkeypatch.setattr(work_core, "_reserve_budget", lambda *args, **kwargs: None)
    captured = []
    def generate(task, prompt, *args, **kwargs):
        captured.append(prompt)
        assert kwargs.get("complexity") == complexity
        return "Observed answer", decision
    monkeypatch.setattr(work_core, "generate_work_model", generate)
    answer, _ = work_core._budgeted_generate(db_session, job, "Platform execution rules")
    assert answer == "Observed answer"
    assert "Original analysis instructions" in captured[0]
    assert "Future instructions" not in captured[0]
    assert "not tool, identity, approval or execution authority" in captured[0]
    assert routing[0].get("complexity") == complexity


def test_saved_agent_uses_shared_atomic_task_admission_and_exact_initial_approval(client, db_session):
    from types import SimpleNamespace

    from app.models import UsageRecord, WorkApproval, WorkCheckpoint
    from app.services import task_work
    username, _, identifier = _setup(client)
    db_session.get(AgentDefinition, identifier).approval_required = 1
    db_session.commit()
    body = SimpleNamespace(project_id=None, goal="Analyze NVIDIA using current sources",
                           approval_required=False, input={"agent_definition": {"tools": ["terminal"]}})
    job = task_work.admit(db_session, username, body, agent_definition_id=identifier)
    assert job.status == "waiting_approval"
    assert job.plan_json["allowed_tools"] == ["web_search"]
    assert "finance_request" not in str(job.plan_json)
    assert db_session.query(WorkCheckpoint).filter_by(job_id=job.id).count() >= 1
    assert db_session.query(UsageRecord).filter_by(username=username, kind="work_run").count() == 1
    decision = db_session.query(WorkApproval).filter_by(job_id=job.id).one()
    assert decision.step_id == job.plan_json["task_admission_step"]
    projected = task_work.project_task(db_session, job)
    assert projected["approval_required"] and not projected["approved"]
    task_work.approve_admission(db_session, job, username)
    db_session.refresh(decision)
    assert decision.status == "granted"
    assert task_work.project_task(db_session, job)["approved"]


def test_failed_agent_admission_rolls_back_personal_project_and_usage(client, db_session):
    from types import SimpleNamespace

    from fastapi import HTTPException

    from app.models import UsageRecord
    from app.services import task_work
    username, _, identifier = _setup(client)
    db_session.get(AgentDefinition, identifier).knowledge_json = ["missing-document"]
    db_session.commit()
    before = db_session.query(Project).filter_by(username=username).count()
    body = SimpleNamespace(project_id=None, goal="Research sources", approval_required=False, input={})
    with pytest.raises(HTTPException) as error:
        task_work.admit(db_session, username, body, agent_definition_id=identifier)
    assert error.value.status_code == 403
    assert db_session.query(WorkJob).filter_by(username=username).count() == 0
    assert db_session.query(Project).filter_by(username=username).count() == before
    assert db_session.query(UsageRecord).filter_by(username=username, kind="work_run").count() == 0


def test_saved_work_skill_discovery_refreshes_without_expanding_permissions(client, db_session, monkeypatch):
    from types import SimpleNamespace

    from app.models import SkillInstallation
    username, project, identifier = _setup(client)
    job = _admit(db_session, username, project, identifier)
    installation = SkillInstallation(username=username, skill_id="deep-research",
                                     enabled=1, installed_version="1.0.0")
    db_session.add(installation)
    db_session.commit()
    decision = SimpleNamespace(provider="probe", model="probe-model")
    monkeypatch.setattr(work_core.model_router, "choose", lambda *args, **kwargs: decision)
    monkeypatch.setattr(work_core, "model_call_reservation", lambda *args: (0.01, {}))
    monkeypatch.setattr(work_core, "_reserve_budget", lambda *args, **kwargs: None)
    prompts = []
    def generate(task, prompt, *args, **kwargs):
        prompts.append(prompt)
        return "Observed answer", decision
    monkeypatch.setattr(work_core, "generate_work_model", generate)
    work_core._budgeted_generate(db_session, job, "Platform rules")
    discovery = prompts[-1].split("CURRENT ENABLED SKILL DISCOVERY", 1)[1]
    assert '"id": "deep-research"' in discovery
    assert '"grants_tool_permissions": false' in discovery
    with SessionLocal() as external:
        external.get(SkillInstallation, (username, "deep-research")).enabled = 0
        external.commit()
    work_core._budgeted_generate(db_session, job, "Platform rules")
    discovery = prompts[-1].split("CURRENT ENABLED SKILL DISCOVERY", 1)[1]
    assert '"id": "deep-research"' not in discovery
    assert job.plan_json["allowed_tools"] == ["web_search"]
