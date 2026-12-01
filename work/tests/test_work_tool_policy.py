"""Whole-plan permission contracts shared by saved agents and durable Work."""

import pytest
from billing_support import paid_auth

from app.intelligence.planning import ExecutionPlan, PlanStep, planner
from app.models import DocumentFile, WorkJob, WorkStep
from app.services import work_core


@pytest.mark.parametrize("tool", ["web_search", "code.propose", "code.apply", ""])
def test_whole_plan_permission_check_rejects_ungranted_specialized_steps(tool):
    plan = ExecutionPlan("plan", "goal", [PlanStep("step", "action", tool=tool)], [])
    with pytest.raises(PermissionError):
        plan.require_tool_permissions(set())


def test_whole_plan_permission_check_accepts_reasoning_and_explicit_grants():
    plan = ExecutionPlan("plan", "goal", [PlanStep("reason", "reason"),
        PlanStep("tool", "search", kind="tool", tool="document_search")], [])
    plan.require_tool_permissions({"document_search"})


def test_restricted_work_admission_rejects_specialized_coding_before_persistence(client, db_session):
    username, headers = paid_auth(client)
    project = client.post("/projects", headers=headers, json={"name": "Restricted"}).json()
    goal = "Fix the login bug in my repository and test the code"
    plan = planner.create(goal)
    assert any(step.tool == "code.apply" for step in plan.steps)
    with pytest.raises(PermissionError):
        work_core.create_job(db_session, username, project["id"], goal,
                             execution_plan=plan, allowed_tools={"web_search"})
    assert db_session.query(WorkJob).filter_by(username=username).count() == 0


@pytest.mark.parametrize("policy", [[], None, "web_search"])
def test_persisted_policy_is_rechecked_before_worker_dispatch(client, db_session, monkeypatch, policy):
    username, headers = paid_auth(client)
    project = client.post("/projects", headers=headers, json={"name": "Restricted"}).json()
    plan = ExecutionPlan("plan", "Search evidence", [
        PlanStep("search", "search", kind="tool", tool="web_search")], [])
    job = work_core.create_job(db_session, username, project["id"], "Search evidence",
                               execution_plan=plan, allowed_tools={"web_search"})
    assert job.plan_json["allowed_tools"] == ["web_search"]
    job.plan_json = {**job.plan_json, "allowed_tools": policy}
    db_session.commit()
    monkeypatch.setattr(work_core, "execute_tool", lambda *args, **kwargs: pytest.fail("Denied tool dispatched"))
    work_core.run_job(db_session, job)
    assert job.status == "paused" and "tool permissions" in job.error
    assert db_session.query(WorkStep).filter_by(job_id=job.id).first().attempts == 0


def _document(db, username):
    from uuid import uuid4
    identifier = uuid4().hex
    row = DocumentFile(id=identifier, username=username, original_filename="evidence.txt",
                       stored_filename=identifier, storage_key=identifier, extension="txt", status="ready")
    db.add(row)
    db.commit()
    return row


@pytest.mark.parametrize("parallel", [False, True])
@pytest.mark.parametrize("selected", [False, True])
def test_work_forwards_exact_document_selection_to_each_dispatch(client, db_session, monkeypatch, parallel, selected):
    username, headers = paid_auth(client)
    project = client.post("/projects", headers=headers, json={"name": "Knowledge"}).json()
    document = _document(db_session, username)
    selection = [document.id] if selected else []
    steps = [PlanStep("documents", "retrieve", kind="tool", tool="document_search")]
    if parallel:
        steps.append(PlanStep("web", "search", kind="tool", tool="web_search"))
    plan = ExecutionPlan("plan", "Find evidence", steps, [])
    job = work_core.create_job(db_session, username, project["id"], "Find evidence",
                               execution_plan=plan, knowledge_document_ids=selection)
    captured = []
    def execute(owner, tool, query, **kwargs):
        captured.append((owner, tool, kwargs))
        return {"status": "success", "result": "Observed evidence"}
    monkeypatch.setattr(work_core, "execute_tool", execute)
    work_core.run_job(db_session, job)
    document_calls = [item for item in captured if item[1] == "document_search"]
    assert len(document_calls) == 1
    assert document_calls[0][0] == username
    assert document_calls[0][2]["tool_context"] == {"document_ids": selection}
    if parallel:
        assert len(captured) == 2
        assert "tool_context" not in next(item[2] for item in captured if item[1] == "web_search")


@pytest.mark.parametrize("change", ["deleted", "foreign"])
def test_work_denies_revoked_selected_documents_before_dispatch(client, db_session, monkeypatch, change):
    username, headers = paid_auth(client)
    project = client.post("/projects", headers=headers, json={"name": "Knowledge"}).json()
    document = _document(db_session, username)
    plan = ExecutionPlan("plan", "Find evidence", [
        PlanStep("documents", "retrieve", kind="tool", tool="document_search")], [])
    job = work_core.create_job(db_session, username, project["id"], "Find evidence",
                               execution_plan=plan, knowledge_document_ids=[document.id])
    from app.database import SessionLocal
    with SessionLocal() as external:
        row = external.get(DocumentFile, document.id)
        if change == "deleted":
            external.delete(row)
        else:
            row.username = "foreign-owner"
        external.commit()
    monkeypatch.setattr(work_core, "execute_tool", lambda *args, **kwargs: pytest.fail("Revoked knowledge read"))
    work_core.run_job(db_session, job)
    assert job.status == "paused" and "knowledge" in job.error
    assert db_session.query(WorkStep).filter_by(job_id=job.id).first().attempts == 0


def test_work_rejects_foreign_document_selection_before_persistence(client, db_session):
    username, headers = paid_auth(client)
    project = client.post("/projects", headers=headers, json={"name": "Knowledge"}).json()
    document = _document(db_session, "foreign-owner")
    with pytest.raises(PermissionError):
        work_core.create_job(db_session, username, project["id"], "Find evidence",
                             knowledge_document_ids=[document.id])
    assert db_session.query(WorkJob).filter_by(username=username).count() == 0
