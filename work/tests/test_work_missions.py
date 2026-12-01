"""Mission ownership, idempotent Run creation, and canonical Work execution."""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest
from billing_support import paid_auth as _auth
from fastapi import HTTPException
from test_work_core import _artifact_plan, _project, _verified_plan

from app.models import WorkJob, WorkMission, WorkMissionRun
from app.services import work_core, work_missions, work_runner
from scripts.scheduler import run_scheduler_cycle


def test_mission_triggers_one_canonical_verified_work_run(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    created = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Project briefing",
        "objective": "Prepare a verified project summary.",
        "success_criteria": ["A verified summary is available"],
    })
    assert created.status_code == 201, created.text
    mission = created.json()
    assert mission["status"] == "active" and mission["runs"] == []

    path = f"/work/missions/{mission['id']}/runs"
    first = client.post(path, headers=owner, json={"trigger_key": "manual-001"})
    second = client.post(path, headers=owner, json={"trigger_key": "manual-001"})
    assert first.status_code == second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    assert first.json()["checkpoints"] == second.json()["checkpoints"] == 1
    assert len(client.get(f"/work/missions/{mission['id']}", headers=owner).json()["runs"]) == 1
    assert first.json()["status"] == "pending"

    completed = client.post(f"/work/jobs/{first.json()['id']}/run", headers=owner)
    assert completed.status_code == 200 and completed.json()["status"] == "completed"
    assert completed.json()["proof_available"] is True
    mission = client.get(f"/work/missions/{mission['id']}", headers=owner).json()
    assert mission["runs"][0]["job"]["status"] == "completed"
    assert mission["runs"][0]["evaluation"]["status"] == "needs_review"
    assert mission["runs"][0]["evaluation"]["criteria"][0]["status"] == "needs_review"


def test_mission_budget_is_inherited_by_each_work_run(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    created = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Bounded briefing",
        "objective": "Prepare a verified project summary.",
        "success_criteria": [{"type": "run_verified"}],
        "budget": {"max_model_calls": 1, "max_tool_calls": 2},
    })
    assert created.status_code == 201, created.text
    mission = created.json()
    assert mission["budget"]["max_model_calls"] == 1
    run = client.post(f"/work/missions/{mission['id']}/runs", headers=owner,
                      json={"trigger_key": "budget-test"})
    assert run.status_code == 201, run.text
    assert run.json()["budget"]["max_model_calls"] == 1
    assert run.json()["budget"]["max_tool_calls"] == 2


def test_mission_requirements_reach_canonical_planning_and_persisted_run(client, monkeypatch):
    planned_goals = []

    def capture_plan(goal, *args, **kwargs):
        planned_goals.append(goal)
        return _verified_plan(goal, *args, **kwargs)

    monkeypatch.setattr(work_core.planner, "create", capture_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Research pack",
        "objective": "Prepare company research.",
        "success_criteria": [
            "Explain the assumptions in an editable report",
            {"type": "deliverable_kind", "kind": "spreadsheet"},
            {"type": "run_verified"},
        ],
    }).json()
    path = f"/work/missions/{mission['id']}/runs"
    run = client.post(path, headers=owner, json={"trigger_key": "requirements"})
    assert run.status_code == 201, run.text
    goal = run.json()["goal"]
    assert planned_goals == [goal]
    assert "Prepare company research." in goal
    assert "Explain the assumptions in an editable report" in goal
    assert "A spreadsheet Deliverable is attached to verified Run Proof." in goal
    assert "Manual requirements remain subject to human review" in goal
    assert "do not grant additional tool or resource permissions" in goal
    again = client.post(path, headers=owner, json={"trigger_key": "requirements"})
    assert again.json()["id"] == run.json()["id"]
    assert planned_goals == [goal]
    persisted = client.get(f"/work/jobs/{run.json()['id']}", headers=owner)
    assert persisted.json()["goal"] == goal


def test_manual_mission_run_is_picked_up_by_background_worker(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Background briefing",
        "objective": "Prepare a verified project summary.",
        "success_criteria": [{"type": "run_verified"}],
    }).json()
    job = client.post(f"/work/missions/{mission['id']}/runs", headers=owner,
                      json={"trigger_key": "manual-background"}).json()
    assert job["status"] == "pending"
    executed = work_core.process_next_work_run(db_session)
    assert executed is not None and executed.id == job["id"]
    assert executed.status == "completed" and executed.proof_json
    assert work_core.process_next_work_run(db_session) is None
    assert client.get(f"/work/missions/{mission['id']}", headers=owner).json()["runs"][0]["evaluation"]["status"] == "met"


def test_deliverable_only_mission_uses_real_planner_artifact_path(client, monkeypatch):
    def generate(_task, prompt, *_args, **_kwargs):
        content = json.dumps({"sheets": [{"title": "Summary", "rows": [["Name"], ["Supplied item"]]}]}) if '"sheets"' in prompt else "The supplied information has been organized."
        return content, SimpleNamespace(provider="test", model="test")

    monkeypatch.setattr(work_core.model_router, "generate_with_meta", generate)
    _, owner = _auth(client)
    project = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Workbook",
        "objective": "Summarize the supplied information.",
        "success_criteria": [{"type": "deliverable_kind", "kind": "spreadsheet"}],
    }).json()
    response = client.post(f"/work/missions/{mission['id']}/runs", headers=owner,
                           json={"trigger_key": "real-plan"})
    assert response.status_code == 201, response.text
    run = client.get(f"/work/jobs/{response.json()['id']}", headers=owner).json()
    assert "Create a downloadable spreadsheet Deliverable." in run["goal"]
    assert any(step["kind"] == "artifact" for step in run["steps"])
    assert run["status"] == "pending" and run["proof_available"] is False
    assert next(step for step in run["steps"] if step["kind"] == "artifact")["input"]["artifact_kind"] == "spreadsheet"
    completed = client.post(f"/work/jobs/{run['id']}/run", headers=owner)
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "completed", completed.text
    assert completed.json()["proof_available"] is True
    assert [item["kind"] for item in completed.json()["artifacts"]] == ["spreadsheet"]
    assert client.get(f"/work/missions/{mission['id']}", headers=owner).json()["runs"][0]["evaluation"]["status"] == "met"


def test_multi_deliverable_mission_executes_typed_steps_and_verifies_both_outputs(client, monkeypatch):
    def two_outputs(goal, *_args, **kwargs):
        assert kwargs["required_artifacts"] == ["report", "spreadsheet"]
        plan = _artifact_plan(goal)
        first = plan.steps[1]
        first.artifact_kind = "report"
        second = type(first)(id="sheet", action="Create spreadsheet", kind="artifact",
                             artifact_kind="spreadsheet", depends_on=[first.id])
        plan.steps[2].depends_on = [second.id]
        plan.steps.insert(2, second)
        return plan

    def generate(_task, prompt, *_args, **_kwargs):
        content = json.dumps({"sheets": [{"title": "Summary", "rows": [["Metric", "Value"], ["Total", 42]]}]}) if '"sheets"' in prompt else "# Report\n\nObserved project summary."
        return content, SimpleNamespace(provider="test", model="test")

    monkeypatch.setattr(work_core.planner, "create", two_outputs)
    monkeypatch.setattr(work_core.model_router, "generate_with_meta", generate)
    _, owner = _auth(client)
    project = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Research and model", "objective": "Prepare project outputs.",
        "success_criteria": [{"type": "deliverable_kind", "kind": kind} for kind in ["report", "spreadsheet"]],
    }).json()
    run = client.post(f"/work/missions/{mission['id']}/runs", headers=owner,
                      json={"trigger_key": "two-outputs"}).json()
    result = client.post(f"/work/jobs/{run['id']}/run", headers=owner).json()
    assert result["status"] == "completed", json.dumps(result, default=str)
    assert result["proof_available"] is True
    assert {item["kind"] for item in result["artifacts"]} == {"report", "spreadsheet"}
    evaluated = client.get(f"/work/missions/{mission['id']}", headers=owner).json()["runs"][0]["evaluation"]
    assert evaluated["status"] == "met"
    assert all(rule["evidence"]["deliverable_id"] for rule in evaluated["criteria"])


def test_real_planner_executes_report_and_workbook_mission(client, monkeypatch):
    def generate(_task, prompt, *_args, **_kwargs):
        content = json.dumps({"sheets": [{"title": "Summary", "rows": [["Item", "Value"], ["Supplied total", 42]]}]}) if '"sheets"' in prompt else "# Summary\n\nThe supplied total is 42."
        return content, SimpleNamespace(provider="test", model="test")

    monkeypatch.setattr(work_core.model_router, "generate_with_meta", generate)
    _, owner = _auth(client)
    project = _project(client, owner)
    created = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Two real planned outputs",
        "objective": "Organize the supplied total of 42 into project outputs.",
        "success_criteria": [{"type": "deliverable_kind", "kind": kind} for kind in ["report", "spreadsheet"]],
    })
    assert created.status_code == 201, created.text
    mission = created.json()
    admitted = client.post(f"/work/missions/{mission['id']}/runs", headers=owner,
                           json={"trigger_key": "real-two-outputs"})
    assert admitted.status_code == 201, admitted.text
    run = admitted.json()
    detail = client.get(f"/work/jobs/{run['id']}", headers=owner).json()
    assert not any(step.get("tool") == "python" for step in detail["steps"])
    completed = client.post(f"/work/jobs/{run['id']}/run", headers=owner)
    assert completed.status_code == 200, completed.text
    result = completed.json()
    assert result["status"] == "completed", json.dumps(result)
    assert result["proof_available"] is True
    assert {artifact["kind"] for artifact in result["artifacts"]} == {"report", "spreadsheet"}
    evaluation = client.get(f"/work/missions/{mission['id']}", headers=owner).json()["runs"][0]["evaluation"]
    assert evaluation["status"] == "met"


def test_workbook_format_does_not_disable_requested_calculations():
    from app.intelligence.classification import classify_task

    assert "python" not in classify_task("Create a downloadable spreadsheet of supplied names.").suggested_tools
    assert "python" in classify_task("Calculate percentages and create a downloadable spreadsheet.").suggested_tools
    assert "python" in classify_task("Analyze the dataset.").suggested_tools
    assert "browser" not in classify_task("Organize supplied names into a downloadable spreadsheet.").suggested_tools
    assert "browser" in classify_task("Organize calendar events and create a downloadable spreadsheet.").suggested_tools
    assert "browser" in classify_task("Click the website task and create a downloadable spreadsheet.").suggested_tools


def test_typed_deliverable_verification_rejects_an_observed_wrong_format():
    step = SimpleNamespace(kind="artifact", capability=None, input_json={"artifact_kind": "spreadsheet"})
    result = {"id": "observed", "kind": "report", "current_version": 1}
    assert work_core._verify_step_result(step, result)["verified"] is False
    result.update(kind="spreadsheet", inspection={"sheets": ["Summary"]})
    assert work_core._verify_step_result(step, result)["verified"] is True


def test_simple_mission_real_planner_requires_verification_before_completion(client, monkeypatch):
    monkeypatch.setattr(work_core.model_router, "generate_with_meta", lambda *_args, **_kwargs: (
        "The supplied project context has been summarized.", SimpleNamespace(provider="test", model="test"),
    ))
    _, owner = _auth(client)
    project = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Simple summary", "objective": "Summarize supplied information.",
        "success_criteria": [{"type": "run_verified"}],
    }).json()
    run = client.post(f"/work/missions/{mission['id']}/runs", headers=owner,
                      json={"trigger_key": "simple-verifier"}).json()
    detail = client.get(f"/work/jobs/{run['id']}", headers=owner).json()
    assert any(step["kind"] == "verification" for step in detail["steps"])
    completed = client.post(f"/work/jobs/{run['id']}/run", headers=owner).json()
    assert completed["status"] == "completed", json.dumps(completed)
    assert completed["proof_available"] is True
    assert client.get(f"/work/missions/{mission['id']}", headers=owner).json()["runs"][0]["evaluation"]["status"] == "met"


def test_mission_admission_failure_rolls_back_run_and_link_and_allows_retry(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Atomic admission",
        "objective": "Prepare a verified project summary.",
        "success_criteria": [{"type": "run_verified"}],
    }).json()
    username = db_session.get(WorkMission, mission["id"]).username
    jobs_before = db_session.query(WorkJob).filter_by(username=username).count()
    original_checkpoint = work_missions.checkpoint

    def fail_checkpoint(*_args, **_kwargs):
        raise RuntimeError("Injected checkpoint failure")

    monkeypatch.setattr(work_missions, "checkpoint", fail_checkpoint)
    with pytest.raises(RuntimeError, match="Injected checkpoint failure"):
        work_missions.trigger_run(db_session, username, mission["id"], "retryable")
    assert db_session.query(WorkJob).filter_by(username=username).count() == jobs_before
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission["id"]).count() == 0
    monkeypatch.setattr(work_missions, "checkpoint", original_checkpoint)
    run = work_missions.trigger_run(db_session, username, mission["id"], "retryable")
    assert run.status == "pending"
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission["id"]).count() == 1


def test_mission_evaluation_requires_exact_observed_evidence(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Verified execution",
        "objective": "Prepare a verified project summary.",
        "success_criteria": [
            {"type": "run_verified"},
            {"type": "deliverable_kind", "kind": "spreadsheet"},
        ],
    }).json()
    job = client.post(f"/work/missions/{mission['id']}/runs", headers=owner,
                      json={"trigger_key": "manual-002"}).json()
    pending = client.get(f"/work/missions/{mission['id']}", headers=owner).json()["runs"][0]["evaluation"]
    assert pending["status"] == "pending"
    assert client.post(f"/work/jobs/{job['id']}/run", headers=owner).json()["status"] == "completed"
    evaluated = client.get(f"/work/missions/{mission['id']}", headers=owner).json()["runs"][0]["evaluation"]
    assert evaluated["status"] == "unmet"
    assert evaluated["criteria"][0]["status"] == "met"
    assert evaluated["criteria"][0]["evidence"]["job_id"] == job["id"]
    assert evaluated["criteria"][1]["status"] == "unmet"
    assert evaluated["criteria"][1]["evidence"] is None


def test_mission_verified_run_rule_passes_only_after_proof(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Verify execution",
        "objective": "Prepare a verified project summary.",
        "success_criteria": [{"type": "run_verified"}],
    }).json()
    job = client.post(f"/work/missions/{mission['id']}/runs", headers=owner,
                      json={"trigger_key": "manual-proof"}).json()
    assert client.get(f"/work/missions/{mission['id']}", headers=owner).json()["runs"][0]["evaluation"]["status"] == "pending"
    assert client.post(f"/work/jobs/{job['id']}/run", headers=owner).json()["status"] == "completed"
    assert client.get(f"/work/missions/{mission['id']}", headers=owner).json()["runs"][0]["evaluation"]["status"] == "met"
    persisted = db_session.get(WorkJob, job["id"])
    persisted.proof_json = None
    db_session.commit()
    assert client.get(f"/work/missions/{mission['id']}", headers=owner).json()["runs"][0]["evaluation"]["status"] == "unmet"


def test_mission_pause_and_owner_boundary(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Briefing",
        "objective": "Prepare a verified project summary.",
        "success_criteria": ["Summary verified"],
    }).json()
    mission_id = mission["id"]
    paused = client.post(f"/work/missions/{mission_id}/state", headers=owner, json={"status": "paused"})
    assert paused.status_code == 200 and paused.json()["status"] == "paused"
    denied = client.post(f"/work/missions/{mission_id}/runs", headers=owner, json={"trigger_key": "new"})
    assert denied.status_code == 409
    assert client.post(f"/work/missions/{mission_id}/state", headers=owner,
                       json={"status": "active"}).status_code == 200

    _, outsider = _auth(client)
    assert client.get(f"/work/missions/{mission_id}", headers=outsider).status_code == 404
    assert client.post(f"/work/missions/{mission_id}/runs", headers=outsider,
                       json={"trigger_key": "new"}).status_code == 404
    assert client.get("/work/missions", headers=outsider).json()["missions"] == []


def test_cancelling_mission_cancels_queued_run(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Stop briefing",
        "objective": "Prepare a verified project summary.",
        "success_criteria": [{"type": "run_verified"}],
    }).json()
    job = client.post(f"/work/missions/{mission['id']}/runs", headers=owner,
                      json={"trigger_key": "manual-stop"}).json()
    stopped = client.post(f"/work/missions/{mission['id']}/state", headers=owner,
                          json={"status": "cancelled"})
    assert stopped.status_code == 200
    assert stopped.json()["status"] == "cancelled"
    assert client.get(f"/work/jobs/{job['id']}", headers=owner).json()["status"] == "cancelled"
    assert client.post(f"/work/missions/{mission['id']}/runs", headers=owner,
                       json={"trigger_key": "new-run"}).status_code == 409


def test_cancelled_mission_retry_reconciles_runs_after_interruption(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Recover cancellation",
        "objective": "Prepare a verified project summary.",
        "success_criteria": [{"type": "run_verified"}],
    }).json()
    runs = [client.post(f"/work/missions/{mission['id']}/runs", headers=owner,
                        json={"trigger_key": f"cancel-recovery-{index}"}).json()
            for index in range(3)]
    completed = client.post(f"/work/jobs/{runs[0]['id']}/run", headers=owner)
    assert completed.status_code == 200 and completed.json()["status"] == "completed"
    username = db_session.get(WorkMission, mission["id"]).username
    original_cancel = work_missions.cancel_job
    calls = []

    def interrupted_cancel(db, job):
        calls.append(job.id)
        if len(calls) == 2:
            raise RuntimeError("controlled cancellation interruption")
        return original_cancel(db, job)

    monkeypatch.setattr(work_missions, "cancel_job", interrupted_cancel)
    with pytest.raises(RuntimeError, match="controlled cancellation interruption"):
        work_missions.set_status(db_session, username, mission["id"], "cancelled")
    db_session.rollback()
    db_session.expire_all()
    assert db_session.get(WorkMission, mission["id"]).status == "cancelled"
    assert db_session.get(WorkJob, calls[0]).status == "cancelled"
    assert db_session.get(WorkJob, calls[1]).status == "pending"

    monkeypatch.setattr(work_missions, "cancel_job", original_cancel)
    retry = client.post(f"/work/missions/{mission['id']}/state", headers=owner,
                        json={"status": "cancelled"})
    assert retry.status_code == 200
    assert client.get(f"/work/jobs/{runs[0]['id']}", headers=owner).json()["status"] == "completed"
    snapshots = [client.get(f"/work/jobs/{run['id']}", headers=owner).json() for run in runs[1:]]
    assert all(run["status"] == "cancelled" for run in snapshots)
    assert client.post(f"/work/missions/{mission['id']}/state", headers=owner,
                       json={"status": "cancelled"}).status_code == 200
    repeated = [client.get(f"/work/jobs/{run['id']}", headers=owner).json() for run in runs[1:]]
    assert [run["checkpoints"] for run in repeated] == [run["checkpoints"] for run in snapshots]
    assert client.post(f"/work/missions/{mission['id']}/state", headers=owner,
                       json={"status": "active"}).status_code == 409


def test_hard_cancellation_death_fences_and_worker_recovers_remaining_run(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Hard-stop recovery",
        "objective": "Prepare a verified project summary.",
        "success_criteria": [{"type": "run_verified"}],
    }).json()
    runs = [client.post(f"/work/missions/{mission['id']}/runs", headers=owner,
                        json={"trigger_key": f"hard-stop-{index}"}).json()
            for index in range(2)]
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "PYTHONPATH": str(root), "PYTHON_DOTENV_DISABLED": "1"}
    child = subprocess.run(
        [sys.executable, str(Path(__file__).with_name("mission_cancel_restart_child.py")), mission["id"]],
        cwd=root, env=env, capture_output=True, text=True, timeout=90, check=False,
    )
    assert child.returncode == 77, (child.returncode, child.stderr[-1000:])
    db_session.expire_all()
    assert db_session.get(WorkMission, mission["id"]).status == "cancelled"
    statuses = [db_session.get(WorkJob, run["id"]).status for run in runs]
    assert sorted(statuses) == ["cancelled", "pending"]
    pending = next(db_session.get(WorkJob, run["id"]) for run in runs
                   if db_session.get(WorkJob, run["id"]).status == "pending")
    with pytest.raises(HTTPException) as rejected:
        work_runner.claim(db_session, pending)
    assert rejected.value.status_code == 409
    from scripts.worker import run_worker_cycle
    cycle = run_worker_cycle()
    assert cycle.progressed and not cycle.errors
    restored = [client.get(f"/work/jobs/{run['id']}", headers=owner).json() for run in runs]
    assert all(run["status"] == "cancelled" and not run["proof_available"] for run in restored)
    assert all(not any(event["type"] == "JOB_COMPLETED" for event in run["events"]) for run in restored)
    assert not run_worker_cycle().progressed


def test_cancelled_parent_fences_current_worker_before_reconciliation(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Fence active worker",
        "objective": "Prepare a verified project summary.", "success_criteria": [{"type": "run_verified"}],
    }).json()
    run = client.post(f"/work/missions/{mission['id']}/runs", headers=owner,
                      json={"trigger_key": "active-fence"}).json()
    job = db_session.get(WorkJob, run["id"])
    token = work_runner.claim(db_session, job)
    parent = db_session.get(WorkMission, mission["id"])
    parent.status = "cancelled"
    db_session.commit()
    with pytest.raises(work_runner.RunnerLeaseLost):
        work_runner.assert_owned(db_session, job, token)
    assert work_missions.reconcile_cancelled_run(db_session).status == "cancelled"
    work_runner.release(db_session, job.id, token)


def test_cancelled_parent_cannot_accept_late_tool_completion(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    entered, release = Event(), Event()

    def slow_result(*args):
        entered.set()
        assert release.wait(15), "Test did not release the tool"
        return {"answer": "late output"}, "reasoning", "Controlled late output"

    monkeypatch.setattr(work_core, "_run_internal", slow_result)
    _, owner = _auth(client)
    project = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Late result fence",
        "objective": "Prepare a verified project summary.", "success_criteria": [{"type": "run_verified"}],
    }).json()
    run = client.post(f"/work/missions/{mission['id']}/runs", headers=owner,
                      json={"trigger_key": "late-output"}).json()
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(client.post, f"/work/jobs/{run['id']}/run", headers=owner)
        try:
            assert entered.wait(15), "Worker did not enter its tool"
            parent = db_session.get(WorkMission, mission["id"])
            parent.status = "cancelled"  # Durable pre-reconciliation crash window.
            db_session.commit()
        finally:
            release.set()
        result = running.result(timeout=15)
    assert result.status_code == 200, result.text
    restored = client.get(f"/work/jobs/{run['id']}", headers=owner).json()
    assert not restored["proof_available"]
    assert not any(event["type"] in {"STEP_VERIFIED", "JOB_COMPLETED"} for event in restored["events"])
    assert work_missions.reconcile_cancelled_run(db_session).status == "cancelled"


def test_project_deletion_removes_mission_and_its_run(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Temporary briefing",
        "objective": "Prepare a verified project summary.",
        "success_criteria": ["Summary verified"],
    }).json()
    job = client.post(f"/work/missions/{mission['id']}/runs", headers=owner,
                      json={"trigger_key": "manual-001"}).json()
    assert client.delete(f"/projects/{project['id']}", headers=owner).status_code == 200
    assert client.get(f"/work/missions/{mission['id']}", headers=owner).status_code == 404
    assert client.get(f"/work/jobs/{job['id']}", headers=owner).status_code == 404


def test_mission_rejects_inline_credentials_before_persistence(client):
    _, owner = _auth(client)
    project = _project(client, owner)
    response = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Temporary briefing",
        "objective": "Use password=not-for-storage to prepare a report.",
        "success_criteria": ["Summary verified"],
    })
    assert response.status_code == 422
    assert client.get("/work/missions", headers=owner).json()["missions"] == []


def test_scheduled_mission_coalesces_triggers_and_uses_canonical_worker(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    created = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Recurring verification",
        "objective": "Prepare a verified project summary.",
        "success_criteria": [{"type": "run_verified"}],
        "schedule_cron": "*/15 * * * *", "max_scheduled_runs": 2,
    })
    assert created.status_code == 201, created.text
    mission_id = created.json()["id"]
    due = datetime(2026, 9, 28, 12, 0, tzinfo=timezone.utc)
    row = db_session.get(WorkMission, mission_id)
    row.next_run_at = due
    db_session.commit()

    assert run_scheduler_cycle(db_session, due) == []
    first = client.get(f"/work/missions/{mission_id}", headers=owner).json()
    assert len(first["runs"]) == 1
    assert first["runs"][0]["job"]["status"] == "pending"
    assert first["runs"][0]["trigger_key"].startswith("schedule:")
    assert run_scheduler_cycle(db_session, due) == []
    assert len(client.get(f"/work/missions/{mission_id}", headers=owner).json()["runs"]) == 1

    executed = work_missions.process_next_scheduled_run(db_session)
    assert executed is not None and executed.status == "completed" and executed.proof_json
    assert work_missions.process_next_scheduled_run(db_session) is None
    next_due = db_session.get(WorkMission, mission_id).next_run_at
    assert run_scheduler_cycle(db_session, next_due) == []
    second = client.get(f"/work/missions/{mission_id}", headers=owner).json()
    assert len(second["runs"]) == 2
    assert second["runs"][0]["job"]["id"] != second["runs"][1]["job"]["id"]
    assert work_missions.process_next_scheduled_run(db_session).status == "completed"
    exhausted = client.get(f"/work/missions/{mission_id}", headers=owner).json()
    assert exhausted["status"] == "paused"
    assert exhausted["next_run_at"] is None
    assert len(exhausted["runs"]) == 2
    assert client.post(f"/work/missions/{mission_id}/state", headers=owner,
                       json={"status": "active"}).status_code == 409


def test_scheduled_mission_requires_finite_cap_and_valid_schedule(client):
    _, owner = _auth(client)
    project = _project(client, owner)
    base = {
        "project_id": project["id"], "title": "Recurring verification",
        "objective": "Prepare a verified project summary.",
        "success_criteria": [{"type": "run_verified"}],
    }
    assert client.post("/work/missions", headers=owner, json={
        **base, "schedule_cron": "0 9 * * *",
    }).status_code == 422
    assert client.post("/work/missions", headers=owner, json={
        **base, "schedule_cron": "not a schedule", "max_scheduled_runs": 2,
    }).status_code == 422
