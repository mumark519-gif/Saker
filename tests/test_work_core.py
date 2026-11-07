from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Event
from types import SimpleNamespace

import pytest
from test_finance_api import _auth

from app.intelligence.classification import classify_task
from app.intelligence.planning import ExecutionPlan, PlanStep
from app.intelligence.planning import planner as real_planner
from app.models import WorkJob, WorkStep
from app.services import work_core


@pytest.mark.parametrize("damage", ["identity", "verification", "steps", "observations", "step_state", "run_state"])
def test_general_proof_api_rejects_inconsistent_completion(client, db_session, monkeypatch, damage):
    from copy import deepcopy

    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    hub = _project(client, headers)
    created = client.post("/work/jobs", headers=headers, json={
        "project_id": hub["id"], "goal": "Prepare a verified project summary.",
    }).json()
    completed = client.post(f"/work/jobs/{created['id']}/run", headers=headers)
    assert completed.status_code == 200 and completed.json()["proof_available"] is True
    job = db_session.get(WorkJob, created["id"])
    proof = deepcopy(job.proof_json)
    if damage == "identity":
        proof["project_id"] = "foreign-hub"
    elif damage == "verification":
        proof["verification"]["verified"] = "true"
    elif damage == "steps":
        proof["steps"] = proof["steps"][:-1]
    elif damage == "observations":
        proof["steps"][0]["observation_ids"] = ["foreign-observation"]
    elif damage == "step_state":
        db_session.query(WorkStep).filter_by(job_id=job.id).first().status = "failed"
    else:
        job.status = "cancelled"
    job.proof_json = proof
    db_session.commit()
    assert client.get(f"/work/jobs/{job.id}/proof", headers=headers).status_code == 404
    saved = client.get(f"/work/jobs/{job.id}", headers=headers).json()
    assert saved["proof_available"] is False
    assert saved["status"] == ("cancelled" if damage == "run_state" else "needs_attention")


def _project(client, headers, name="Work project"):
    from billing_support import grant_paid_code
    grant_paid_code(client, headers)
    response = client.post("/projects", headers=headers, json={"name": name, "description": ""})
    assert response.status_code in {200, 201}, response.text
    return response.json()


def test_corrupt_persisted_budget_blocks_before_work_execution(client, db_session, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    hub = _project(client, headers)
    created = client.post("/work/jobs", headers=headers, json={
        "project_id": hub["id"], "goal": "Prepare a verified project summary.",
    }).json()
    job = db_session.get(WorkJob, created["id"])
    job.consumed_json = {"tool_calls": "corrupted"}
    db_session.commit()
    response = client.post(f"/work/jobs/{job.id}/run", headers=headers)
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "blocked"
    assert result["proof_available"] is False
    assert "budget evidence is invalid" in result["error"]
    assert result["consumed"]["tool_calls"] == "corrupted"
    assert all(step["attempts"] == 0 for step in result["steps"])


def _verified_plan(goal, *_args, **_kwargs):
    understand = PlanStep(id="understand", action="Understand", kind="reasoning")
    verify = PlanStep(
        id="verify",
        action="Verify",
        kind="verification",
        depends_on=[understand.id],
        success_criteria=["prior work has observations"],
    )
    finish = PlanStep(
        id="finish",
        action="Finish",
        kind="synthesis",
        depends_on=[verify.id],
        success_criteria=["verified completion report exists"],
    )
    return ExecutionPlan(
        id="plan", goal=goal, steps=[understand, verify, finish],
        success_criteria=["verified"],
    )


def _approval_plan(goal, *_args, **_kwargs):
    action = PlanStep(
        id="external",
        action="Perform external action",
        kind="action",
        requires_approval=True,
        success_criteria=["external state is observed"],
    )
    verify = PlanStep(
        id="verify", action="Verify", kind="verification", depends_on=[action.id]
    )
    return ExecutionPlan(
        id="plan", goal=goal, steps=[action, verify], success_criteria=["verified"]
    )


def _workspace_plan(goal, *_args, **_kwargs):
    files = PlanStep(id="files", action="Inspect files", kind="tool", tool="files")
    terminal = PlanStep(
        id="terminal", action="Run tests", kind="tool", tool="terminal", depends_on=[files.id]
    )
    git = PlanStep(
        id="git", action="Inspect Git state", kind="tool", tool="git", depends_on=[terminal.id]
    )
    verify = PlanStep(
        id="verify", action="Verify", kind="verification", depends_on=[git.id]
    )
    finish = PlanStep(
        id="finish", action="Finish", kind="synthesis", depends_on=[verify.id]
    )
    return ExecutionPlan(
        id="workspace-plan", goal=goal, steps=[files, terminal, git, verify, finish],
        success_criteria=["tests pass", "Git state observed"],
    )


def _browser_action_plan(goal, *_args, **_kwargs):
    browser = PlanStep(id="browser", action="Observe page", kind="tool", tool="browser")
    action = PlanStep(
        id="action", action="Perform exact browser action", kind="action",
        requires_approval=True, depends_on=[browser.id],
    )
    verify = PlanStep(id="verify", action="Verify", kind="verification", depends_on=[action.id])
    finish = PlanStep(id="finish", action="Finish", kind="synthesis", depends_on=[verify.id])
    return ExecutionPlan(
        id="browser-plan", goal=goal, steps=[browser, action, verify, finish],
        success_criteria=["approved browser action is observed"],
    )


def _artifact_plan(goal, *_args, **_kwargs):
    understand = PlanStep(id="understand", action="Understand", kind="reasoning")
    artifact = PlanStep(id="artifact", action="Create report", kind="artifact", depends_on=[understand.id])
    verify = PlanStep(id="verify", action="Verify", kind="verification", depends_on=[artifact.id])
    finish = PlanStep(id="finish", action="Finish", kind="synthesis", depends_on=[verify.id])
    return ExecutionPlan(
        id="artifact-plan", goal=goal, steps=[understand, artifact, verify, finish],
        success_criteria=["editable report exists"],
    )


def _github_action_plan(goal, *_args, **_kwargs):
    github = PlanStep(id="github", action="Inspect GitHub", kind="tool", tool="github")
    action = PlanStep(
        id="action", action="Create issue", kind="action", requires_approval=True,
        depends_on=[github.id],
    )
    verify = PlanStep(id="verify", action="Verify", kind="verification", depends_on=[action.id])
    finish = PlanStep(id="finish", action="Finish", kind="synthesis", depends_on=[verify.id])
    return ExecutionPlan(
        id="github-plan", goal=goal, steps=[github, action, verify, finish],
        success_criteria=["GitHub confirms the issue"],
    )


def test_work_job_persists_events_checkpoints_and_verified_completion(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    project = _project(client, headers)

    created = client.post(
        "/work/jobs",
        headers=headers,
        json={"project_id": project["id"], "goal": "Prepare a verified project summary."},
    )
    assert created.status_code == 201, created.text
    job = created.json()
    assert job["status"] == "pending"
    assert job["checkpoints"] == 1
    assert job["proof_available"] is False
    assert client.get(f"/work/jobs/{job['id']}/proof", headers=headers).status_code == 404

    completed = client.post(f"/work/jobs/{job['id']}/run", headers=headers)
    assert completed.status_code == 200, completed.text
    payload = completed.json()
    assert payload["status"] == "completed"
    assert payload["verification"]["verified"] is True
    assert payload["proof_available"] is True
    proof_response = client.get(f"/work/jobs/{job['id']}/proof", headers=headers)
    assert proof_response.status_code == 200
    proof = proof_response.json()
    assert proof["status"] == "completed"
    assert proof["verification"]["verified"] is True
    assert {step["step_id"] for step in proof["steps"]} == {step["id"] for step in payload["steps"]}
    assert all(step["observation_ids"] for step in proof["steps"])
    assert all(step["status"] == "completed" for step in payload["steps"])
    assert all(step["verification"]["observation_id"] for step in payload["steps"])
    event_types = [event["type"] for event in payload["events"]]
    assert "STEP_ATTEMPTED" in event_types
    assert "STEP_VERIFYING" in event_types
    assert "STEP_VERIFIED" in event_types
    assert event_types[-2:] == ["JOB_COMPLETED", "CHECKPOINT_CREATED"]

    events = client.get(
        f"/work/jobs/{job['id']}/events", headers=headers, params={"after_id": payload["events"][0]["id"]}
    )
    assert events.status_code == 200
    assert all(item["id"] > payload["events"][0]["id"] for item in events.json()["events"])


def test_general_work_budget_rejects_invalid_limit_before_planning(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", lambda *_args, **_kwargs: pytest.fail("planning started"))
    _, headers = _auth(client)
    project = _project(client, headers)
    response = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Inspect the project.",
        "budget": {"max_tool_calls": 1000},
    })
    assert response.status_code == 422


def test_general_work_tool_budget_blocks_before_invocation(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _workspace_plan)
    monkeypatch.setattr(work_core, "_run_tool", lambda *_args: pytest.fail("tool invoked"))
    _, headers = _auth(client)
    project = _project(client, headers)
    created = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Inspect the project files.",
        "budget": {"max_tool_calls": 1},
    })
    assert created.status_code == 201, created.text
    job = db_session.get(WorkJob, created.json()["id"])
    job.consumed_json = {"tool_calls": 1}
    db_session.commit()
    result = client.post(f"/work/jobs/{job.id}/run", headers=headers)
    assert result.status_code == 200, result.text
    payload = result.json()
    assert payload["status"] == "blocked"
    assert payload["consumed"]["tool_calls"] == 1
    assert any(event["type"] == "BUDGET_EXHAUSTED" for event in payload["events"])
    assert payload["proof_available"] is False


def test_general_work_model_budget_blocks_before_provider_call(client, monkeypatch, db_session):
    def plan(goal, *_args, **_kwargs):
        return ExecutionPlan(id="model-budget", goal=goal, steps=[
            PlanStep(id="agent", action="Analyze", kind="agent"),
        ], success_criteria=["analysis exists"])
    monkeypatch.setattr(work_core.planner, "create", plan)
    monkeypatch.setattr(work_core.model_router, "generate_with_meta", lambda *_args, **_kwargs: pytest.fail("model invoked"))
    _, headers = _auth(client)
    project = _project(client, headers)
    created = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Analyze this project.",
        "budget": {"max_model_calls": 1},
    })
    assert created.status_code == 201, created.text
    job = db_session.get(WorkJob, created.json()["id"])
    job.consumed_json = {"model_calls": 1}
    db_session.commit()
    result = client.post(f"/work/jobs/{job.id}/run", headers=headers)
    assert result.status_code == 200, result.text
    payload = result.json()
    assert payload["status"] == "blocked"
    assert payload["consumed"]["model_calls"] == 1
    assert any(event["type"] == "BUDGET_EXHAUSTED" for event in payload["events"])


def test_general_work_retry_budget_blocks_before_recovery(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    monkeypatch.setattr(work_core, "run_job", lambda *_args: pytest.fail("recovery invoked"))
    _, headers = _auth(client)
    project = _project(client, headers)
    created = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Prepare a verified project summary.",
        "budget": {"max_retries": 1},
    })
    assert created.status_code == 201, created.text
    job = db_session.get(WorkJob, created.json()["id"])
    step = db_session.query(WorkStep).filter_by(job_id=job.id, position=0).one()
    job.status = "failed"
    job.current_step_id = step.id
    job.consumed_json = {"retries": 1}
    step.status = "failed"
    step.attempts = 1
    db_session.commit()
    result = client.post(f"/work/jobs/{job.id}/resume", headers=headers)
    assert result.status_code == 200, result.text
    payload = result.json()
    assert payload["status"] == "blocked"
    assert payload["consumed"]["retries"] == 1
    assert payload["steps"][0]["status"] == "failed"
    assert any(event["type"] == "BUDGET_EXHAUSTED" for event in payload["events"])


def test_general_work_repair_budget_blocks_before_replan(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _workspace_plan)
    monkeypatch.setattr(work_core, "_insert_code_repair", lambda *_args: pytest.fail("repair inserted"))
    _, headers = _auth(client)
    project = _project(client, headers)
    created = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Fix the project tests.",
        "budget": {"max_repair_cycles": 1},
    })
    assert created.status_code == 201, created.text
    job = db_session.get(WorkJob, created.json()["id"])
    step = db_session.query(WorkStep).filter_by(job_id=job.id, capability="terminal").one()
    job.status = "failed"
    job.current_step_id = step.id
    job.consumed_json = {"repair_cycles": 1}
    step.status = "failed"
    step.attempts = 1
    db_session.commit()
    result = client.post(f"/work/jobs/{job.id}/resume", headers=headers)
    assert result.status_code == 200, result.text
    payload = result.json()
    assert payload["status"] == "blocked"
    assert payload["consumed"]["repair_cycles"] == 1
    assert payload["steps"][1]["status"] == "failed"
    assert not any(event["type"] == "PLAN_REVISED" for event in payload["events"])


def test_general_work_terminal_uses_run_deadline(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _workspace_plan)
    monkeypatch.setattr(work_core, "_workspace_verification_command", lambda *_args: ["python", "-m", "pytest", "-q"])
    captured = {}

    def execute(_db, _project_id, _username, _argv, timeout_seconds=30, deadline_at=None):
        captured["timeout"] = timeout_seconds
        captured["deadline"] = deadline_at
        return {"status": "completed", "exit_code": 0}

    monkeypatch.setattr(work_core, "execute_workspace_command", execute)
    _, headers = _auth(client)
    project = _project(client, headers)
    created = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Run the project tests.",
        "budget": {"max_runtime_seconds": 5},
    })
    assert created.status_code == 201, created.text
    job = db_session.get(WorkJob, created.json()["id"])
    started = datetime.now(timezone.utc) - timedelta(seconds=1)
    job.started_at = started
    db_session.commit()
    step = db_session.query(WorkStep).filter_by(job_id=job.id, capability="terminal").one()
    work_core._run_tool(db_session, job, step)
    assert captured["timeout"] == 120
    assert captured["deadline"] == started + timedelta(seconds=5)


def test_general_work_tool_step_disables_hidden_tool_retries(client, monkeypatch):
    def plan(goal, *_args, **_kwargs):
        return ExecutionPlan(id="one-tool", goal=goal, steps=[
            PlanStep(id="search", action="Search", kind="tool", tool="web_search"),
        ], success_criteria=["search observed"])

    monkeypatch.setattr(work_core.planner, "create", plan)
    calls = []

    def execute(_username, _tool, _query, **kwargs):
        calls.append(kwargs)
        return {"status": "error", "error": "provider unavailable", "attempts": 1}

    monkeypatch.setattr(work_core, "execute_tool", execute)
    _, headers = _auth(client)
    project = _project(client, headers)
    created = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Search for project evidence.",
    })
    assert created.status_code == 201, created.text
    result = client.post(f"/work/jobs/{created.json()['id']}/run", headers=headers)
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "failed"
    assert calls == [{"approved": False, "attempt_limit": 1}]
    assert result.json()["consumed"]["tool_calls"] == 1


def test_work_job_approval_is_exact_and_unsupported_action_never_completes(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _approval_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = client.post(
        "/work/jobs", headers=headers,
        json={"project_id": project["id"], "goal": "Send the approved external update."},
    ).json()

    waiting = client.post(f"/work/jobs/{job['id']}/run", headers=headers)
    assert waiting.status_code == 200, waiting.text
    payload = waiting.json()
    assert payload["status"] == "waiting_approval"
    step = payload["steps"][0]
    approval = payload["approvals"][0]
    assert step["status"] == "waiting_approval"

    wrong = client.post(
        f"/work/jobs/{job['id']}/steps/{step['id']}/approve",
        headers=headers,
        json={"scope_hash": "0" * 64},
    )
    assert wrong.status_code == 409
    granted = client.post(
        f"/work/jobs/{job['id']}/steps/{step['id']}/approve",
        headers=headers,
        json={"scope_hash": approval["scope_hash"]},
    )
    assert granted.status_code == 200, granted.text

    resumed = client.post(f"/work/jobs/{job['id']}/resume", headers=headers)
    assert resumed.status_code == 200, resumed.text
    result = resumed.json()
    assert result["status"] == "blocked"
    assert result["steps"][0]["status"] == "blocked"
    assert result["steps"][0]["verification"] is None
    assert "no connected executor" in result["steps"][0]["error"].lower()


@pytest.mark.parametrize("approve_first", [False, True])
def test_cancelled_run_cannot_be_reactivated_by_old_decision(client, monkeypatch, approve_first):
    monkeypatch.setattr(work_core.planner, "create", _approval_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = client.post("/work/jobs", headers=headers,
                      json={"project_id": project["id"], "goal": "Send an approved update."}).json()
    waiting = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    step, approval = waiting["steps"][0], waiting["approvals"][0]
    approval_url = f"/work/jobs/{job['id']}/steps/{step['id']}/approve"
    if approve_first:
        result = client.post(approval_url, headers=headers, json={"scope_hash": approval["scope_hash"]})
        assert result.status_code == 200, result.text
    cancelled = client.post(f"/work/jobs/{job['id']}/cancel", headers=headers)
    assert cancelled.status_code == 200, cancelled.text
    late = client.post(approval_url, headers=headers, json={"scope_hash": approval["scope_hash"]})
    assert late.status_code == 409, late.text
    restored = client.get(f"/work/jobs/{job['id']}", headers=headers).json()
    assert restored["status"] == "cancelled"
    assert restored["steps"][0]["status"] == "cancelled"
    assert restored["approvals"][0]["status"] == "expired"
    resumed = client.post(f"/work/jobs/{job['id']}/resume", headers=headers)
    assert resumed.status_code == 409, resumed.text
    assert client.get(f"/work/jobs/{job['id']}", headers=headers).json()["status"] == "cancelled"


def test_concurrent_cancel_and_approve_leave_run_cancelled(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _approval_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = client.post("/work/jobs", headers=headers,
                      json={"project_id": project["id"], "goal": "Send an approved update."}).json()
    waiting = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    step, approval = waiting["steps"][0], waiting["approvals"][0]
    with ThreadPoolExecutor(max_workers=2) as pool:
        approving = pool.submit(client.post, f"/work/jobs/{job['id']}/steps/{step['id']}/approve",
                                headers=headers, json={"scope_hash": approval["scope_hash"]})
        cancelling = pool.submit(client.post, f"/work/jobs/{job['id']}/cancel", headers=headers)
        approved, cancelled = approving.result(), cancelling.result()
    assert approved.status_code in {200, 409}, approved.text
    assert cancelled.status_code == 200, cancelled.text
    restored = client.get(f"/work/jobs/{job['id']}", headers=headers).json()
    assert restored["status"] == "cancelled"
    assert restored["steps"][0]["status"] == "cancelled"
    assert restored["approvals"][0]["status"] == "expired"


@pytest.mark.parametrize("failure", [None, RuntimeError, NotImplementedError])
def test_cancelled_run_rejects_late_worker_success_or_failure(client, monkeypatch, failure):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    entered, release = Event(), Event()

    def slow_internal(*args):
        entered.set()
        assert release.wait(10), "Test did not release the in-flight worker"
        if failure:
            raise failure("late worker failure")
        return {"answer": "late result", "api_key": "private-late-response-key"}, "reasoning", "Late worker result"

    monkeypatch.setattr(work_core, "_run_internal", slow_internal)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = client.post("/work/jobs", headers=headers,
                      json={"project_id": project["id"], "goal": "Prepare a verified report."}).json()
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(client.post, f"/work/jobs/{job['id']}/run", headers=headers)
        try:
            assert entered.wait(10), "Worker did not reach its invocation"
            cancelled = client.post(f"/work/jobs/{job['id']}/cancel", headers=headers)
            assert cancelled.status_code == 200, cancelled.text
        finally:
            release.set()
        result = running.result(timeout=10)
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "cancelled"
    restored = client.get(f"/work/jobs/{job['id']}", headers=headers).json()
    assert restored["status"] == "cancelled"
    assert all(step["status"] == "cancelled" for step in restored["steps"])
    assert not restored["proof_available"]
    assert not any(event["type"] in {"STEP_VERIFIED", "JOB_COMPLETED", "STEP_FAILED"} for event in restored["events"])
    late_events = [event for event in restored["events"] if event["type"] == "STEP_RETURNED_AFTER_STOP"]
    assert len(late_events) == 1
    assert late_events[0]["payload"]["verified"] is False
    assert late_events[0]["payload"]["step_id"] == restored["steps"][0]["id"]
    assert "private-late-response-key" not in json.dumps(restored)
    if failure:
        assert "late worker failure" in late_events[0]["payload"]["error"]
    else:
        assert late_events[0]["payload"]["response"]["answer"] == "late result"
        assert late_events[0]["payload"]["response"]["api_key"] == "[REDACTED]"


def test_work_job_binds_approves_executes_and_verifies_exact_browser_control(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _browser_action_plan)
    calls = []

    def interactive(session, action_type, **kwargs):
        calls.append((action_type, kwargs))
        clicked = action_type == "click"
        page = {
            "url": kwargs.get("url") or session.current_url,
            "title": "Checkout", "text": "Order confirmed" if clicked else "Buy now",
            "accessibility": '- status "Order confirmed"' if clicked else '- button "Buy now"',
            "elements": [{
                "ref": "e0", "tag": "button", "role": "button", "name": "Buy now",
                "type": "submit", "disabled": False, "visible": True,
            }],
            "screenshot_available": True,
        }
        session.current_url = page["url"]
        session.title = page["title"]
        session.text_excerpt = page["text"]
        session.page_json = page
        session.screenshot_path = "mock.png"
        return page

    monkeypatch.setattr(work_core.interactive_browser, "execute", interactive)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Click Buy now on https://example.com/checkout",
    }).json()

    waiting = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert waiting["status"] == "waiting_approval"
    action_step = waiting["steps"][1]
    assert action_step["capability"] == "browser.click"
    assert action_step["status"] == "waiting_approval"
    assert len(calls) == 1 and calls[0][0] == "navigate"
    assert calls[0][1]["url"] == "https://example.com/checkout"
    assert calls[0][1]["deadline_at"] > datetime.now(timezone.utc)
    approval = waiting["approvals"][0]
    granted = client.post(
        f"/work/jobs/{job['id']}/steps/{action_step['id']}/approve", headers=headers,
        json={"scope_hash": approval["scope_hash"]},
    )
    assert granted.status_code == 200, granted.text

    completed = client.post(f"/work/jobs/{job['id']}/resume", headers=headers).json()
    assert completed["status"] == "completed", json.dumps(completed["steps"], default=str)
    assert completed["verification"]["verified"] is True
    assert calls[-1][0] == "click"
    assert calls[-1][1]["deadline_at"] > datetime.now(timezone.utc)
    assert {key: value for key, value in calls[-1][1].items() if key != "deadline_at"} == {
        "ref": "e0",
        "expected_url": "https://example.com/checkout",
        "expected_context_digest": action_step["input"]["browser_context_digest"],
        "expected_target": {
            "ref": "e0", "tag": "button", "role": "button", "name": "Buy now", "type": "submit",
        },
    }
    sessions = client.get("/work/sessions", headers=headers).json()["sessions"]
    assert any(item["project_id"] == project["id"] and item["runtime_mode"] == "interactive" for item in sessions)


def test_work_browser_action_without_observed_change_never_completes(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _browser_action_plan)
    calls = []

    def unchanged(session, _action_type, **kwargs):
        calls.append(_action_type)
        page = {
            "url": kwargs.get("url") or session.current_url,
            "title": "Checkout", "text": "Buy now", "accessibility": '- button "Buy now"',
            "elements": [{
                "ref": "e0", "tag": "button", "role": "button", "name": "Buy now",
                "type": "submit", "disabled": False, "visible": True,
            }], "screenshot_available": True,
        }
        session.current_url, session.title, session.text_excerpt = page["url"], page["title"], page["text"]
        session.page_json = page
        return page

    monkeypatch.setattr(work_core.interactive_browser, "execute", unchanged)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Click Buy now on https://example.com/checkout",
    }).json()
    waiting = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    step, approval = waiting["steps"][1], waiting["approvals"][0]
    client.post(
        f"/work/jobs/{job['id']}/steps/{step['id']}/approve", headers=headers,
        json={"scope_hash": approval["scope_hash"]},
    )
    result = client.post(f"/work/jobs/{job['id']}/resume", headers=headers).json()
    assert result["status"] == "failed"
    assert result["steps"][1]["status"] == "failed"
    assert result["steps"][1]["verification"] is None
    assert "no observable page change" in result["steps"][1]["error"].lower()
    resumed = client.post(f"/work/jobs/{job['id']}/resume", headers=headers).json()
    assert resumed["status"] == "waiting_approval"
    assert resumed["steps"][1]["status"] == "waiting_approval"
    assert [item["status"] for item in resumed["approvals"]] == ["expired", "pending"]
    assert calls == ["navigate", "click"]
    assert "APPROVAL_REFRESH_REQUIRED" in [event["type"] for event in resumed["events"]]


def test_work_browser_download_is_verified_and_attached_when_page_is_unchanged(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _browser_action_plan)

    def download(session, action_type, **kwargs):
        page = {
            "url": kwargs.get("url") or session.current_url,
            "title": "Files", "text": "Download report", "accessibility": '- button "Download report"',
            "elements": [{
                "ref": "e0", "tag": "button", "role": "button", "name": "Download report",
                "type": "button", "disabled": False, "visible": True,
            }], "screenshot_available": True,
        }
        if action_type == "click":
            page["downloads"] = [{
                "artifact_id": "report-1", "name": "report.pdf", "type": "document",
                "size_bytes": 4096, "download": "/api/v1/artifacts/report.pdf",
            }]
        session.current_url, session.title, session.text_excerpt = page["url"], page["title"], page["text"]
        session.page_json = page
        return page

    monkeypatch.setattr(work_core.interactive_browser, "execute", download)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Click Download report on https://example.com/files",
    }).json()
    waiting = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    step, approval = waiting["steps"][1], waiting["approvals"][0]
    client.post(
        f"/work/jobs/{job['id']}/steps/{step['id']}/approve", headers=headers,
        json={"scope_hash": approval["scope_hash"]},
    )
    completed = client.post(f"/work/jobs/{job['id']}/resume", headers=headers).json()
    assert completed["status"] == "completed"
    assert completed["artifacts"] == [{
        "id": "report-1", "title": "report.pdf", "kind": "document",
        "url": "/api/v1/artifacts/report.pdf", "size": 4096,
    }]
    assert completed["steps"][1]["result"]["verification"]["downloads_captured"] == 1


def test_work_job_inspects_github_then_approves_exact_issue_and_verifies_provider(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _github_action_plan)
    calls = []

    def create_action(_db, _username, operation, parameters):
        calls.append(("create", operation, parameters))
        if operation == "inspect_repository":
            return SimpleNamespace(
                id="read-1", operation=operation, status="completed",
                result_json={"repository": "falcon/test", "observed": True}, error=None,
                parameters_json=parameters,
            )
        return SimpleNamespace(
            id="write-1", operation=operation, status="pending_approval",
            result_json=None, error=None, parameters_json=parameters,
        )

    def approve_action(_db, _username, action_id):
        calls.append(("approve", action_id))
        return SimpleNamespace(
            id=action_id, operation="create_issue", status="completed",
            result_json={"number": 17, "url": "https://github.com/falcon/test/issues/17", "observed": True},
            error=None, parameters_json={"title": "Broken login"},
        )

    monkeypatch.setattr(work_core, "create_github_action", create_action)
    monkeypatch.setattr(work_core, "approve_github_action", approve_action)
    _, headers = _auth(client)
    project = _project(client, headers)
    goal = 'Create a GitHub issue titled "Broken login"'
    job = client.post("/work/jobs", headers=headers, json={"project_id": project["id"], "goal": goal}).json()
    waiting = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert waiting["status"] == "waiting_approval"
    step, approval = waiting["steps"][1], waiting["approvals"][0]
    assert step["capability"] == "github.create_issue"
    assert calls == [("create", "inspect_repository", {})]
    granted = client.post(
        f"/work/jobs/{job['id']}/steps/{step['id']}/approve", headers=headers,
        json={"scope_hash": approval["scope_hash"]},
    )
    assert granted.status_code == 200, granted.text
    completed = client.post(f"/work/jobs/{job['id']}/resume", headers=headers).json()
    assert completed["status"] == "completed"
    assert calls[1][0:2] == ("create", "create_issue")
    assert calls[1][2]["title"] == "Broken login"
    assert calls[1][2]["repository"] == "falcon/test"
    assert calls[2] == ("approve", "write-1")
    assert completed["steps"][1]["result"]["provider_result"]["observed"] is True


def test_planner_routes_github_issue_without_unrelated_code_mutation_steps():
    goal = 'Create a GitHub issue titled "Broken login"'
    plan = real_planner.create(goal, classify_task(goal))
    assert [step.tool for step in plan.steps if step.kind == "tool"] == ["github"]
    assert "action" in [step.kind for step in plan.steps]
    assert "code_proposal" not in [step.kind for step in plan.steps]
    assert "code_apply" not in [step.kind for step in plan.steps]


def test_work_job_creates_project_owned_editable_artifact_and_attaches_it(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _artifact_plan)
    monkeypatch.setattr(
        work_core.model_router, "generate_with_meta",
        lambda *_args, **_kwargs: (
            "# Verified report\n\nThis deliverable uses the observed project evidence.",
            SimpleNamespace(provider="test", model="fable"),
        ),
    )
    _, headers = _auth(client)
    project = _project(client, headers)
    job = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Create a verified project report.",
    }).json()
    completed = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert completed["status"] == "completed"
    assert completed["verification"]["verified"] is True
    assert len(completed["artifacts"]) == 1
    attached = completed["artifacts"][0]
    artifact = client.get(f"/artifacts/editable/{attached['id']}", headers=headers)
    assert artifact.status_code == 200, artifact.text
    assert artifact.json()["project_id"] == project["id"]
    assert artifact.json()["kind"] == "report"
    assert artifact.json()["content"].startswith("# Verified report")


@pytest.mark.parametrize("after_interrupt", ["edited", "deleted"])
def test_editable_deliverable_restart_reuses_original_version_without_duplicate_generation(client, monkeypatch, db_session, after_interrupt):
    from app.models import EditableArtifact, EditableArtifactVersion
    from app.services.editable_artifact_service import save

    class ProcessInterrupted(BaseException):
        pass

    calls = []
    def generate(*_args, **_kwargs):
        calls.append(1)
        return "# Original report\n\nObserved project evidence.", SimpleNamespace(provider="test", model="test")

    monkeypatch.setattr(work_core.planner, "create", _artifact_plan)
    monkeypatch.setattr(work_core.model_router, "generate_with_meta", generate)
    username, headers = _auth(client)
    project = _project(client, headers)
    job = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Create a project report.",
    }).json()
    original_internal = work_core._run_internal

    def interrupt_after_saved_output(db, saved_job, step):
        result = original_internal(db, saved_job, step)
        if step.kind == "artifact":
            raise ProcessInterrupted()
        return result

    monkeypatch.setattr(work_core, "_run_internal", interrupt_after_saved_output)
    with pytest.raises(ProcessInterrupted):
        work_core.run_job(db_session, db_session.get(WorkJob, job["id"]))
    artifact_step = db_session.query(WorkStep).filter_by(job_id=job["id"], kind="artifact").one()
    artifact = db_session.get(EditableArtifact, artifact_step.id)
    assert artifact is not None and len(calls) == 1
    if after_interrupt == "deleted":
        assert client.delete(f"/artifacts/editable/{artifact.id}", headers=headers).status_code == 204
    else:
        save(db_session, username, artifact.id, title="User revised report", content="User version two",
             project_id=project["id"], expected_version=1)
    monkeypatch.setattr(work_core, "_run_internal", original_internal)
    resumed = client.post(f"/work/jobs/{job['id']}/resume", headers=headers)
    assert resumed.status_code == 200, resumed.text
    completed = resumed.json()
    if after_interrupt == "deleted":
        assert completed["status"] != "completed" and completed["proof_available"] is False
        assert len(calls) == 1
        assert client.get(f"/artifacts/editable/{artifact.id}", headers=headers).status_code == 404
        return
    assert completed["status"] == "completed", json.dumps(completed, default=str)
    assert completed["proof_available"] is True
    assert len(calls) == 1  # Recovery and deterministic synthesis issue no further model calls.
    assert db_session.query(EditableArtifact).filter_by(username=username, project_id=project["id"]).count() == 1
    assert db_session.query(EditableArtifactVersion).filter_by(artifact_id=artifact.id).count() == 2
    current = client.get(f"/artifacts/editable/{artifact.id}", headers=headers).json()
    assert current["content"] == "User version two" and current["current_version"] == 2
    assert completed["artifacts"][0]["version"] == 1
    result = next(step["result"] for step in completed["steps"] if step["kind"] == "artifact")
    assert result["content"].startswith("# Original report") and result["current_version"] == 1


@pytest.mark.parametrize("tamper_before_final", [False, True, "synthesis"])
def test_work_job_creates_and_inspects_real_spreadsheet_artifact(client, monkeypatch, db_session, tamper_before_final):
    monkeypatch.setattr(work_core.planner, "create", _artifact_plan)
    monkeypatch.setattr(
        work_core.model_router, "generate_with_meta",
        lambda *_args, **_kwargs: (
            json.dumps({"sheets": [{
                "title": "Summary",
                "rows": [["Metric", "Value"], ["Revenue", 125], ["Cost", 50], ["Profit", "=B2-B3"]],
            }]}),
            SimpleNamespace(provider="test", model="fable"),
        ),
    )
    username, headers = _auth(client)
    artifact_root = work_core.user_artifact_root(username)
    if tamper_before_final:
        original_internal = work_core._run_internal
        tampered = []

        def tamper_then_verify(db, saved_job, step):
            phase = "synthesis" if tamper_before_final == "synthesis" else "verification"
            if step.kind == phase and saved_job.artifacts_json and not tampered:
                output = artifact_root / saved_job.artifacts_json[0]["title"]
                contents = output.read_bytes()
                output.write_bytes(bytes([contents[0] ^ 1]) + contents[1:])
                tampered.append(output)
            return original_internal(db, saved_job, step)

        monkeypatch.setattr(work_core, "_run_internal", tamper_then_verify)
    project = _project(client, headers)
    job = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Create a verified Excel spreadsheet workbook.",
    }).json()
    completed = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    if tamper_before_final:
        assert tampered
        assert completed["status"] != "completed" and completed["proof_available"] is False
        assert client.get(f"/work/jobs/{job['id']}/proof", headers=headers).status_code == 404
        return
    assert completed["status"] == "completed", json.dumps(completed["steps"], default=str)
    assert completed["artifacts"][0]["kind"] == "spreadsheet"
    generated = list(artifact_root.glob("*.xlsx"))
    assert len(generated) == 1 and generated[0].stat().st_size > 0
    inspected = work_core.SpreadsheetCapability().inspect(str(generated[0]))
    assert inspected["sheets"] == ["Summary"]
    assert inspected["rows"]["Summary"] == 4
    from app.services import work_missions

    mission_id = client.post("/work/missions", headers=headers, json={
        "project_id": project["id"], "title": "Spreadsheet evidence", "objective": "Create a verified workbook",
        "success_criteria": [{"type": "deliverable_kind", "kind": "spreadsheet"}],
    }).json()["id"]
    mission = work_missions.owned_mission(db_session, username, mission_id)
    saved_job = db_session.get(WorkJob, job["id"])
    assert work_missions.evaluate_run(db_session, mission, saved_job)["status"] == "met"
    assert saved_job.proof_json["deliverables"][0]["sha256"] == completed["artifacts"][0]["sha256"]
    original_bytes = generated[0].read_bytes()
    generated[0].write_bytes(bytes([original_bytes[0] ^ 1]) + original_bytes[1:])
    assert generated[0].stat().st_size == len(original_bytes)
    assert work_missions.evaluate_run(db_session, mission, saved_job)["status"] == "unmet"
    generated[0].write_bytes(original_bytes)
    assert work_missions.evaluate_run(db_session, mission, saved_job)["status"] == "met"
    generated[0].write_bytes(b"")
    assert work_missions.evaluate_run(db_session, mission, saved_job)["status"] == "unmet"


@pytest.mark.parametrize("format_kind", ["spreadsheet", "presentation"])
@pytest.mark.parametrize("damage", ["intact", "changed", "deleted", "unrecorded"])
def test_binary_deliverable_restart_reuses_receipt_and_rejects_changed_files(client, monkeypatch, db_session, format_kind, damage):
    class ProcessInterrupted(BaseException):
        pass

    calls = []
    spec = {"sheets": [{"title": "Summary", "rows": [["Metric", "Value"], ["Total", 42]]}]} if format_kind == "spreadsheet" else {"slides": [{"title": "Summary", "body": "Observed evidence"}]}
    def generate(*_args, **_kwargs):
        calls.append(1)
        return json.dumps(spec), SimpleNamespace(provider="test", model="test")

    monkeypatch.setattr(work_core.planner, "create", _artifact_plan)
    monkeypatch.setattr(work_core.model_router, "generate_with_meta", generate)
    username, headers = _auth(client)
    project = _project(client, headers)
    job = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": f"Create a verified {format_kind}.",
    }).json()
    original_internal = work_core._run_internal
    if damage == "unrecorded":
        capability = work_core.SpreadsheetCapability if format_kind == "spreadsheet" else work_core.PresentationCapability
        original_create = capability.create
        def interrupt_before_receipt(self, *args, **kwargs):
            original_create(self, *args, **kwargs)
            raise ProcessInterrupted()
        monkeypatch.setattr(capability, "create", interrupt_before_receipt)
    def interrupt_after_receipt(db, saved_job, step):
        result = original_internal(db, saved_job, step)
        if step.kind == "artifact":
            raise ProcessInterrupted()
        return result

    monkeypatch.setattr(work_core, "_run_internal", interrupt_after_receipt)
    with pytest.raises(ProcessInterrupted):
        work_core.run_job(db_session, db_session.get(WorkJob, job["id"]))
    step = db_session.query(WorkStep).filter_by(job_id=job["id"], kind="artifact").one()
    receipt = step.input_json.get("generated_receipt")
    root = work_core.user_artifact_root(username)
    path = root / f"{step.id}{'.xlsx' if format_kind == 'spreadsheet' else '.pptx'}"
    assert path.stem == step.id and path.is_file()
    if damage == "unrecorded":
        assert receipt is None
        unrecorded_bytes = path.read_bytes()
    else:
        assert receipt["id"] == step.id
    if damage == "changed":
        original_bytes = path.read_bytes()
        path.write_bytes(bytes([original_bytes[0] ^ 1]) + original_bytes[1:])
    elif damage == "deleted":
        path.unlink()
    monkeypatch.setattr(work_core, "_run_internal", original_internal)
    resumed = client.post(f"/work/jobs/{job['id']}/resume", headers=headers)
    assert resumed.status_code == 200, resumed.text
    result = resumed.json()
    assert len(calls) == 1
    if damage == "intact":
        assert result["status"] == "completed" and result["proof_available"] is True, json.dumps(result)
        assert len(list(root.glob(f"*{path.suffix}"))) == 1
        assert result["artifacts"][0]["sha256"] == receipt["sha256"]
    else:
        assert result["status"] != "completed" and result["proof_available"] is False
        if damage == "deleted":
            assert not path.exists()
        if damage == "unrecorded":
            assert path.read_bytes() == unrecorded_bytes


def test_spreadsheet_artifact_blocks_external_link_formulas(tmp_path):
    with pytest.raises(ValueError, match="External-link"):
        work_core.SpreadsheetCapability().create(
            [{"title": "Unsafe", "rows": [["Link"], ['=HYPERLINK("https://example.com","x")']]}],
            str(tmp_path / "unsafe.xlsx"), approved=True,
        )
    assert not (tmp_path / "unsafe.xlsx").exists()


def test_work_owner_can_reject_exact_approval_and_cancel_remaining_steps(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _approval_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = client.post(
        "/work/jobs", headers=headers,
        json={"project_id": project["id"], "goal": "Send an external update."},
    ).json()
    waiting = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    approval = waiting["approvals"][0]
    step = waiting["steps"][0]

    stale = client.post(
        f"/work/jobs/{job['id']}/steps/{step['id']}/reject", headers=headers,
        json={"scope_hash": "0" * 64},
    )
    assert stale.status_code == 409
    rejected = client.post(
        f"/work/jobs/{job['id']}/steps/{step['id']}/reject", headers=headers,
        json={"scope_hash": approval["scope_hash"]},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "denied"
    result = client.get(f"/work/jobs/{job['id']}", headers=headers).json()
    assert result["status"] == "cancelled"
    assert result["current_step_id"] is None
    assert result["steps"][0]["status"] == "cancelled"
    assert result["approvals"][0]["status"] == "denied"
    assert "APPROVAL_DENIED" in [event["type"] for event in result["events"]]
    assert client.post(f"/work/jobs/{job['id']}/resume", headers=headers).status_code == 409


def test_work_jobs_are_project_bound_and_tenant_isolated_on_both_api_surfaces(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner_headers = _auth(client)
    project = _project(client, owner_headers)
    job = client.post(
        "/v1/work/jobs", headers=owner_headers,
        json={"project_id": project["id"], "goal": "Retain this job durably."},
    )
    assert job.status_code == 201, job.text
    job_id = job.json()["id"]

    _, other_headers = _auth(client)
    assert client.get(f"/work/jobs/{job_id}", headers=other_headers).status_code == 404
    assert client.post(
        "/work/jobs", headers=other_headers,
        json={"project_id": project["id"], "goal": "Cross tenant attempt."},
    ).status_code == 404
    assert client.get(f"/v1/work/jobs/{job_id}", headers=owner_headers).status_code == 200


def test_work_goal_rejects_inline_credentials(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    response = client.post(
        "/work/jobs", headers=headers,
        json={"project_id": project["id"], "goal": "Deploy using api_key=sk-secret-value-123456789"},
    )
    assert response.status_code == 422


def test_deleting_project_removes_its_durable_work_jobs(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = client.post(
        "/work/jobs", headers=headers,
        json={"project_id": project["id"], "goal": "Persist until the project is removed."},
    )
    assert job.status_code == 201
    job_id = job.json()["id"]

    deleted = client.delete(f"/projects/{project['id']}", headers=headers)
    assert deleted.status_code == 200, deleted.text
    assert client.get(f"/work/jobs/{job_id}", headers=headers).status_code == 404


def test_work_job_executes_project_files_terminal_and_git_with_observed_results(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _workspace_plan)
    commands = []

    def execute(_db, project_id, username, argv, timeout_seconds=30, deadline_at=None):
        commands.append((project_id, username, argv, timeout_seconds))
        return {
            "status": "completed", "exit_code": 0, "stdout": "ok", "stderr": "",
            "stdout_truncated": False, "stderr_truncated": False,
            "executable": argv[0], "command_sha256": "digest",
        }

    monkeypatch.setattr(work_core, "execute_workspace_command", execute)
    username, headers = _auth(client)
    project = _project(client, headers)
    proposal = client.post(f"/code/projects/{project['id']}/proposals", headers=headers, json={
        "title": "Add tests",
        "base_revision": 0,
        "changes": [
            {"operation": "create", "path": "pyproject.toml", "content": "[tool.pytest.ini_options]\n"},
            {"operation": "create", "path": "tests/test_ok.py", "content": "def test_ok():\n    assert True\n"},
        ],
    })
    assert proposal.status_code == 200, proposal.text
    assert client.post(
        f"/code/projects/{project['id']}/proposals/{proposal.json()['id']}/accept",
        headers=headers, json={"expected_revision": 0},
    ).status_code == 200
    job = client.post(
        "/work/jobs", headers=headers,
        json={"project_id": project["id"], "goal": "Inspect this repository and run its tests."},
    ).json()

    response = client.post(f"/work/jobs/{job['id']}/run", headers=headers)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["status"] == "completed"
    assert commands == [
        (project["id"], username, ["python", "-m", "pytest", "-q"], 120),
        (project["id"], username, ["git", "status", "--short"], 120),
    ]
    assert payload["tools_used"] == ["files", "terminal", "git"]
    kinds = [event["type"] for event in payload["events"]]
    assert kinds.count("TOOL_CALLED") == 3
    assert kinds.count("TOOL_RESULT") == 3


def test_work_terminal_nonzero_exit_is_failed_not_verified(client, monkeypatch):
    def terminal_only(goal, *_args, **_kwargs):
        return ExecutionPlan(
            id="terminal", goal=goal,
            steps=[PlanStep(id="terminal", action="Run tests", kind="tool", tool="terminal")],
            success_criteria=["tests pass"],
        )

    monkeypatch.setattr(work_core.planner, "create", terminal_only)
    monkeypatch.setattr(work_core, "_workspace_verification_command", lambda *_args: ["python", "-m", "pytest", "-q"])
    monkeypatch.setattr(work_core, "execute_workspace_command", lambda *_args, **_kwargs: {
        "status": "completed", "exit_code": 1, "stdout": "", "stderr": "1 failed",
    })
    _, headers = _auth(client)
    project = _project(client, headers)
    job = client.post(
        "/work/jobs", headers=headers,
        json={"project_id": project["id"], "goal": "Run the project tests."},
    ).json()
    result = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert result["status"] == "failed"
    assert result["steps"][0]["status"] == "failed"
    assert result["steps"][0]["verification"] is None
    assert not any(event["type"] == "STEP_VERIFIED" for event in result["events"])


def test_coding_work_plan_proposes_approves_applies_tests_and_verifies(client, monkeypatch):
    goal = "Fix the bug in this repository and implement the corrected result."
    analysis = classify_task(goal)
    plan = real_planner.create(goal, analysis)
    kinds = [step.kind for step in plan.steps]
    assert kinds.index("code_proposal") < kinds.index("code_apply") < kinds.index("verification")
    assert [step.tool for step in plan.steps if step.kind == "tool"] == ["files", "terminal", "git"]
    assert kinds.index("code_apply") < next(
        index for index, step in enumerate(plan.steps) if step.tool == "terminal"
    )

    def model(_task, prompt, **_kwargs):
        if "Return only one JSON object" in prompt:
            return json.dumps({
                "title": "Fix greeting",
                "changes": [{
                    "operation": "edit", "path": "src/app.py",
                    "content": "def greeting():\n    return 'fixed'\n", "new_path": None,
                }],
            }), SimpleNamespace(provider="test", model="code")
        return "The observed implementation returns the wrong greeting.", SimpleNamespace(provider="test", model="critic")

    commands = []
    monkeypatch.setattr(work_core.model_router, "generate_with_meta", model)
    monkeypatch.setattr(work_core, "execute_workspace_command", lambda _db, project_id, username, argv, timeout_seconds=30, deadline_at=None: (
        commands.append(argv) or {
            "status": "completed", "exit_code": 0, "stdout": "passed", "stderr": "",
            "stdout_truncated": False, "stderr_truncated": False,
            "executable": argv[0], "command_sha256": "digest",
        }
    ))
    _, headers = _auth(client)
    project = _project(client, headers)
    proposal = client.post(f"/code/projects/{project['id']}/proposals", headers=headers, json={
        "title": "Initial source", "base_revision": 0,
        "changes": [
            {"operation": "create", "path": "src/app.py", "content": "def greeting():\n    return 'broken'\n"},
            {"operation": "create", "path": "pyproject.toml", "content": "[tool.pytest.ini_options]\n"},
            {"operation": "create", "path": "tests/test_app.py", "content": "def test_app():\n    assert True\n"},
        ],
    }).json()
    assert client.post(
        f"/code/projects/{project['id']}/proposals/{proposal['id']}/accept",
        headers=headers, json={"expected_revision": 0},
    ).status_code == 200
    created = client.post(
        "/work/jobs", headers=headers, json={"project_id": project["id"], "goal": goal},
    )
    assert created.status_code == 201, created.text
    job_id = created.json()["id"]

    waiting = client.post(f"/work/jobs/{job_id}/run", headers=headers)
    assert waiting.status_code == 200, waiting.text
    body = waiting.json()
    assert body["status"] == "waiting_approval"
    apply_step = next(step for step in body["steps"] if step["kind"] == "code_apply")
    pending = next(item for item in body["approvals"] if item["step_id"] == apply_step["id"])
    before = client.get(
        f"/code/projects/{project['id']}/file", headers=headers, params={"path": "src/app.py"},
    ).json()
    assert "broken" in before["content"]

    approved = client.post(
        f"/work/jobs/{job_id}/steps/{apply_step['id']}/approve", headers=headers,
        json={"scope_hash": pending["scope_hash"]},
    )
    assert approved.status_code == 200, approved.text
    completed = client.post(f"/work/jobs/{job_id}/resume", headers=headers)
    assert completed.status_code == 200, completed.text
    result = completed.json()
    assert result["status"] == "completed"
    assert result["verification"]["verified"] is True
    after = client.get(
        f"/code/projects/{project['id']}/file", headers=headers, params={"path": "src/app.py"},
    ).json()
    assert after["content"] == "def greeting():\n    return 'fixed'\n"
    assert commands == [["python", "-m", "pytest", "-q"], ["git", "status", "--short"]]


def test_failed_code_verification_replans_repairs_reapproves_and_retests(client, monkeypatch):
    goal = "Fix the bug in this repository and implement the corrected result."
    proposals = []

    def model(_task, prompt, **_kwargs):
        if "Return only one JSON object" in prompt:
            repairing = "RECOVERY EVIDENCE" in prompt
            proposals.append("repair" if repairing else "initial")
            value = "repaired" if repairing else "first-attempt"
            return json.dumps({
                "title": "Repair greeting" if repairing else "Fix greeting",
                "changes": [{
                    "operation": "edit", "path": "src/app.py",
                    "content": f"def greeting():\n    return '{value}'\n", "new_path": None,
                }],
            }), SimpleNamespace(provider="test", model="code")
        return "Inspect the failing greeting implementation.", SimpleNamespace(provider="test", model="critic")

    commands = []

    def execute(_db, _project_id, _username, argv, timeout_seconds=30, deadline_at=None):
        commands.append(argv)
        fails = argv[:3] == ["python", "-m", "pytest"] and len(
            [item for item in commands if item[:3] == ["python", "-m", "pytest"]]
        ) == 1
        return {
            "status": "completed", "exit_code": 1 if fails else 0,
            "stdout": "", "stderr": "assertion failed" if fails else "",
            "stdout_truncated": False, "stderr_truncated": False,
            "executable": argv[0], "command_sha256": "digest",
        }

    monkeypatch.setattr(work_core.model_router, "generate_with_meta", model)
    monkeypatch.setattr(work_core, "execute_workspace_command", execute)
    _, headers = _auth(client)
    project = _project(client, headers)
    source = client.post(f"/code/projects/{project['id']}/proposals", headers=headers, json={
        "title": "Initial source", "base_revision": 0,
        "changes": [
            {"operation": "create", "path": "src/app.py", "content": "def greeting():\n    return 'broken'\n"},
            {"operation": "create", "path": "pyproject.toml", "content": "[tool.pytest.ini_options]\n"},
            {"operation": "create", "path": "tests/test_app.py", "content": "def test_app():\n    assert True\n"},
        ],
    }).json()
    assert client.post(
        f"/code/projects/{project['id']}/proposals/{source['id']}/accept",
        headers=headers, json={"expected_revision": 0},
    ).status_code == 200
    job = client.post(
        "/work/jobs", headers=headers, json={"project_id": project["id"], "goal": goal},
    ).json()

    first_wait = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    first_apply = next(step for step in first_wait["steps"] if step["kind"] == "code_apply")
    first_approval = next(item for item in first_wait["approvals"] if item["step_id"] == first_apply["id"])
    assert client.post(
        f"/work/jobs/{job['id']}/steps/{first_apply['id']}/approve", headers=headers,
        json={"scope_hash": first_approval["scope_hash"]},
    ).status_code == 200
    failed = client.post(f"/work/jobs/{job['id']}/resume", headers=headers).json()
    assert failed["status"] == "failed"
    terminal = next(step for step in failed["steps"] if step["capability"] == "terminal")
    assert terminal["attempts"] == 1 and terminal["verification"] is None

    repair_wait = client.post(f"/work/jobs/{job['id']}/resume", headers=headers).json()
    assert repair_wait["status"] == "waiting_approval"
    assert len(repair_wait["plan"]["replans"]) == 1
    repair_apply = [step for step in repair_wait["steps"] if step["kind"] == "code_apply"][-1]
    repair_approval = next(
        item for item in repair_wait["approvals"]
        if item["step_id"] == repair_apply["id"] and item["status"] == "pending"
    )
    assert client.post(
        f"/work/jobs/{job['id']}/steps/{repair_apply['id']}/approve", headers=headers,
        json={"scope_hash": repair_approval["scope_hash"]},
    ).status_code == 200
    completed = client.post(f"/work/jobs/{job['id']}/resume", headers=headers).json()
    assert completed["status"] == "completed"
    assert proposals == ["initial", "repair"]
    assert "PLAN_REVISED" in [event["type"] for event in completed["events"]]
    repaired = client.get(
        f"/code/projects/{project['id']}/file", headers=headers, params={"path": "src/app.py"},
    ).json()
    assert "repaired" in repaired["content"]
    assert commands == [
        ["python", "-m", "pytest", "-q"],
        ["python", "-m", "pytest", "-q"],
        ["git", "status", "--short"],
    ]
