"""New /tasks uses canonical durable Work; retained task records are read-only compatibility."""

from copy import deepcopy

import pytest
from billing_support import paid_auth
from auth_support import _auth

from app.database import SessionLocal
from app.models import (
    AgentTask,
    Notification,
    Project,
    Subscription,
    UsageRecord,
    WorkApproval,
    WorkCheckpoint,
    WorkJob,
    WorkStep,
)
from app.services import task_work, work_core


def test_task_admission_worker_proof_and_history(client, monkeypatch):
    from app.intelligence.planning import ExecutionPlan, PlanStep

    def context_plan(goal, *_args, **_kwargs):
        context = PlanStep(id="context", action="Load task context", kind="context")
        understand = PlanStep(id="understand", action="Understand", kind="reasoning", depends_on=[context.id])
        verify = PlanStep(id="verify", action="Verify", kind="verification", depends_on=[understand.id],
                          success_criteria=["prior work has observations"])
        finish = PlanStep(id="finish", action="Finish", kind="synthesis", depends_on=[verify.id],
                          success_criteria=["verified completion report exists"])
        return ExecutionPlan(id="plan", goal=goal, steps=[context, understand, verify, finish],
                             success_criteria=["verified"])

    monkeypatch.setattr(work_core.planner, "create", context_plan)
    username, headers = paid_auth(client)
    context = {"username": "someone-else", "approved": True, "instructions": "Untrusted client context"}
    response = client.post(
        "/tasks", headers=headers, json={"goal": "Prepare a verified research brief", "input": context}
    )
    assert response.status_code == 200, response.text
    created = response.json()
    job_id = created["id"]
    assert created["status"] == "queued" and created["work_job_id"] == job_id
    assert created["output"] is None and not created["proof_available"]
    with SessionLocal() as worker:
        assert worker.query(AgentTask).count() == 0
        job = worker.get(WorkJob, job_id)
        assert job.username == username and job.started_at is None
        assert worker.get(Project, job.project_id).username == username
        snapshot = worker.query(WorkStep).filter_by(job_id=job_id, kind="context").one().input_json["source_context"]
        assert snapshot["user_context"] == context
        assert worker.query(WorkCheckpoint).filter_by(job_id=job_id).count() == 1
        assert worker.query(UsageRecord).filter_by(username=username, kind="work_run").count() == 1
        assert work_core.process_next_work_run(worker).status == "completed"
        worker.add(
            AgentTask(
                id="retained-task", username=username, goal="Old history", status="completed", output_json={"old": True}
            )
        )
        worker.commit()
    result = client.get(f"/tasks/{job_id}", headers=headers).json()
    assert result["status"] == "completed" and result["proof_available"] and result["output"]
    assert result["events"] and isinstance(result["artifacts"], list)
    assert client.get(f"/work/jobs/{job_id}/proof", headers=headers).status_code == 200
    for item in result["artifacts"]:
        url = f"/artifacts/editable/{item['id']}/export/md" if "version" in item else item["url"]
        download = client.get(url, headers=headers)
        assert download.status_code == 200 and download.content
    listing = client.get("/tasks", headers=headers).json()
    assert {row["id"] for row in listing} == {job_id, "retained-task"}
    assert client.get("/tasks?offset=1&limit=1", headers=headers).json() == listing[1:]
    assert client.get("/tasks/retained-task", headers=headers).json()["output"] == {"old": True}
    _, stranger = _auth(client)
    for action in ["", "/approve", "/cancel"]:
        response = (client.get if not action else client.post)(f"/tasks/{job_id}{action}", headers=stranger)
        assert response.status_code == 404
    with SessionLocal() as worker:
        job = worker.get(WorkJob, job_id)
        proof = deepcopy(job.proof_json)
        proof["project_id"] = "foreign"
        job.proof_json = proof
        worker.commit()
    damaged = client.get(f"/tasks/{job_id}", headers=headers).json()
    assert damaged["status"] == "needs_attention" and damaged["output"] is None and damaged["artifacts"] == []


def test_task_initial_decision_cannot_be_bypassed_or_repeated(client, monkeypatch):
    _, headers = paid_auth(client)
    created = client.post("/tasks", headers=headers, json={"goal": "Analyze NVDA", "approval_required": True}).json()
    job_id = created["id"]
    assert created["status"] == "awaiting_approval" and not created["approved"]
    with SessionLocal() as worker:
        assert work_core.process_next_work_run(worker) is None
        assert worker.query(WorkApproval).filter_by(job_id=job_id, status="pending").count() == 1
        assert worker.query(Notification).filter_by(work_job_id=job_id, kind="decision_requested").count() == 1
    response = client.post(f"/work/jobs/{job_id}/resume", headers=headers)
    assert response.status_code == 200 and response.json()["status"] == "waiting_approval"
    assert client.post(f"/work/jobs/{job_id}/run", headers=headers).status_code == 409
    approved = client.post(f"/tasks/{job_id}/approve", headers=headers)
    assert approved.status_code == 200, approved.text
    assert approved.json()["approved"] and approved.json()["status"] == "queued"
    assert client.post(f"/tasks/{job_id}/approve", headers=headers).status_code == 409
    with SessionLocal() as worker:
        assert work_core.process_next_work_run(worker).status == "completed"
    assert client.get(f"/tasks/{job_id}", headers=headers).json()["proof_available"]


def test_task_admission_atomic_rollback(client, monkeypatch):
    username, headers = paid_auth(client)

    def fail(*args, **kwargs):
        raise RuntimeError("checkpoint unavailable")

    monkeypatch.setattr(task_work, "checkpoint", fail)
    with pytest.raises(RuntimeError, match="checkpoint unavailable"):
        client.post("/tasks", headers=headers, json={"goal": "Analyze NVDA", "approval_required": True})
    with SessionLocal() as worker:
        for model in [WorkJob, WorkStep, WorkApproval, WorkCheckpoint, Notification, UsageRecord]:
            assert worker.query(model).filter_by(username=username).count() == 0


def test_task_new_admission_downgrade_and_cancellation(client):
    username, headers = paid_auth(client)
    created = client.post("/tasks", headers=headers, json={"goal": "Analyze NVDA"}).json()
    with SessionLocal() as worker:
        worker.query(Subscription).first().status = "past_due"
        worker.commit()
        job = work_core.process_next_work_run(worker)
        assert job.id == created["id"] and job.status == "paused"
        assert worker.query(AgentTask).count() == 0
    assert client.post("/tasks", headers=headers, json={"goal": "Another task"}).status_code == 403
    assert client.get(f"/tasks/{created['id']}", headers=headers).status_code == 200
    assert client.post(f"/tasks/{created['id']}/cancel", headers=headers).json()["status"] == "cancelled"


def test_task_initial_decision_expiry_requires_fresh_review(client):
    from datetime import timedelta

    from app.services.work_core import DECISION_WINDOW, decision_now

    _, headers = paid_auth(client)
    created = client.post("/tasks", headers=headers, json={"goal": "Analyze NVDA", "approval_required": True}).json()
    with SessionLocal() as worker:
        decision = worker.query(WorkApproval).filter_by(job_id=created["id"]).one()
        decision.requested_at = decision_now() - DECISION_WINDOW - timedelta(seconds=1)
        worker.commit()
    assert client.post(f"/tasks/{created['id']}/approve", headers=headers).status_code == 409
    with SessionLocal() as worker:
        assert worker.get(WorkJob, created["id"]).status == "waiting_approval"
        assert worker.query(WorkApproval).filter_by(job_id=created["id"], status="granted").count() == 0
        assert work_core.process_next_work_run(worker) is None
