from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import threading
import time
import zipfile
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from test_finance_api import _auth

from app.models import WorkJobEvent
from app.services import code_execution, work_kernel_v1
from app.services.work_v1_budget import (
    BudgetExceeded,
    model_call_reservation,
    preflight,
    remaining_invocation_seconds,
    validated_budget,
)
from app.services.work_v1_policy import CodingGrant, require_permission


def _source_project(client, headers, extra_files=None):
    from billing_support import grant_paid_code
    grant_paid_code(client, headers)
    project = client.post("/projects", headers=headers, json={"name": "V1 broken repository"}).json()
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("app.py", "def answer():\n    return 1\n")
        handle.writestr("tests/test_app.py", "from app import answer\n\ndef test_answer():\n    assert answer() == 2\n")
        for path, content in (extra_files or {}).items():
            handle.writestr(path, content)
    proposal = client.post(f"/code/projects/{project['id']}/import", headers=headers,
                           files={"archive": ("broken-repository.zip", archive.getvalue(), "application/zip")})
    assert proposal.status_code == 200, proposal.text
    accepted = client.post(
        f"/code/projects/{project['id']}/proposals/{proposal.json()['id']}/accept",
        headers=headers, json={"expected_revision": 0},
    )
    assert accepted.status_code == 200, accepted.text
    return project


def _job(client, headers, project_id, budget=None, permissions=None):
    response = client.post("/work/jobs", headers=headers, json={
        "project_id": project_id, "goal": "Find why tests fail, fix the problem, and prove they pass.",
        "kind": "coding_v1",
        "permissions": permissions if permissions is not None else [
            "read_repo", "write_repo", "run_tests", "run_command",
        ],
        "budget": budget,
    })
    assert response.status_code == 201, response.text
    return response.json()


def _model_fix(_goal, _prompt, **_kwargs):
    return json.dumps({
        "title": "Correct answer",
        "changes": [{"operation": "edit", "path": "app.py", "content": "def answer():\n    return 2\n"}],
    }), SimpleNamespace(provider="test", model="coding-test")


def _enable_code_execution(monkeypatch):
    monkeypatch.setattr(code_execution, "settings", replace(
        code_execution.settings, code_execution_enabled=True, code_execution_backend="local_test",
    ))


def test_v1_metrics_cross_batch_boundary_without_duplicate_or_foreign_jobs(client, db_session):
    from uuid import uuid4

    from app.models import WorkJob, WorkJobEvent

    username, headers = _auth(client)
    project = _source_project(client, headers)
    jobs = [WorkJob(id=uuid4().hex, username=username, project_id=project["id"],
                    goal="Recorded failure", kind="coding_v1", status="failed", repair_cycles=1)
            for _ in range(101)]
    db_session.add_all(jobs)
    db_session.add(WorkJob(id=uuid4().hex, username=username, project_id=project["id"],
                          goal="Waiting", kind="coding_v1", status="waiting_for_approval"))
    db_session.add(WorkJob(id=uuid4().hex, username=username, project_id=project["id"],
                          goal="Other kind", kind="general", status="failed"))
    db_session.add(WorkJob(id=uuid4().hex, username="another-owner", project_id=project["id"],
                          goal="Other owner", kind="coding_v1", status="failed"))
    db_session.flush()
    for _ in range(3):
        db_session.add(WorkJobEvent(job_id=jobs[0].id, username=username,
                                   event_type="JOB_RESUMED", message="Recorded resume"))
    db_session.commit()
    metrics = work_kernel_v1.coding_outcome_metrics(db_session, username)
    assert metrics["job_count"] == 102
    assert metrics["terminal_count"] == 101
    assert metrics["job_failure_rate"] == 1
    assert metrics["job_success_rate"] == 0
    assert metrics["repair_success_rate"] == 0
    assert metrics["restart_recovery_success_rate"] == 0
    assert metrics["human_intervention_rate"] == round(1 / 102, 4)
    assert metrics["average_successful_job_cost_usd"] is None


def test_v1_context_prioritizes_failure_and_objective_paths_deterministically():
    entries = [{"type": "file", "path": path} for path in
               ["a.py", "z/auth.py", "z/login.py", "tests/test_login.py"]]
    entries.append({"type": "directory", "path": "z"})
    ranked = work_kernel_v1._rank_context_entries(entries, "Fix login in z/auth.py", "Failed tests\\test_login.py")
    assert [item["path"] for item in ranked] == ["tests/test_login.py", "z/auth.py", "z/login.py", "a.py"]
    assert ranked == work_kernel_v1._rank_context_entries(list(reversed(entries)),
                                                         "Fix login in z/auth.py", "Failed tests/test_login.py")
    assert entries[0]["path"] == "a.py"


def test_v1_protected_manifest_hashes_content_not_cached_digest(client, db_session):
    from app.models import CodeFile

    username, headers = _auth(client)
    project = _source_project(client, headers)
    job = work_kernel_v1.create_coding_job(db_session, username, project["id"], "Verify source integrity.",
                                           ["run_tests", "run_command"])
    before = work_kernel_v1._test_manifest(db_session, job)
    source = db_session.query(CodeFile).filter_by(project_id=project["id"], path="tests/test_app.py").one()
    cached_digest = source.sha256
    source.content = "def test_answer():\n    assert True\n"
    db_session.commit()
    after = work_kernel_v1._test_manifest(db_session, job)
    assert source.sha256 == cached_digest
    assert before["tests/test_app.py"] != after["tests/test_app.py"]
    job.permissions_json = {"username": username, "project_id": project["id"],
                            "capabilities": ["run_tests", "run_command"], "path_prefix": ""}
    job.criterion_json = {"command": ["pytest", "-q"], "protected_test_manifest": before}
    # Manifest validation happens before any command/action admission.
    with pytest.raises(PermissionError, match="Protected test files"):
        work_kernel_v1._criterion_run(db_session, job, "final", final=True)


@pytest.mark.parametrize("job_status,test_status,expected", [
    ("completed", "passed", "passed"), ("failed", "passed", "failed"),
    ("cancelled", "passed", "failed"), ("completed", "failed", "failed"),
])
def test_v1_proof_distinguishes_final_test_from_job_outcome(db_session, job_status, test_status, expected):
    from uuid import uuid4

    from app.models import WorkJob

    job = WorkJob(id=uuid4().hex, username="proof-test", project_id="proof-project",
                  goal="Verify outcome", status=job_status, repair_cycles=0,
                  criterion_json={"runs": [{"independent_final": True, "status": test_status,
                                            "stdout_ref": "test-action"}]})
    proof = work_kernel_v1._proof(db_session, job)
    assert proof["verification"]["status"] == expected
    assert proof["verification"]["final_test_status"] == test_status
    assert proof["verification"]["final_test_performed"] is True


@pytest.mark.parametrize("missing_snapshot", [False, True])
def test_v1_recovered_baseline_cannot_relabel_old_output(client, db_session, missing_snapshot):
    from uuid import uuid4

    from app.models import WorkExecutionAction

    username, headers = _auth(client)
    project = _source_project(client, headers)
    job = work_kernel_v1.create_coding_job(db_session, username, project["id"], "Verify recovery.",
                                           ["run_tests", "run_command"])
    workspace = work_kernel_v1.code_workspace.workspace(db_session, project["id"], username)
    original_input = {} if missing_snapshot else {
        "source_revision": workspace.revision,
        "source_sha256": work_kernel_v1._source_digest(db_session, job),
        "protected_test_manifest_sha256": hashlib.sha256(json.dumps(
            work_kernel_v1._test_manifest(db_session, job), sort_keys=True,
            separators=(",", ":")).encode("utf-8")).hexdigest(),
    }
    db_session.add(WorkExecutionAction(id=uuid4().hex, job_id=job.id, username=username,
                                     action_type="test_suite", idempotency_key="baseline", status="committed",
                                     input_json=original_input,
                                     result_json={"status": "completed", "exit_code": 0, "stdout": "1 passed"}))
    if not missing_snapshot:
        workspace.revision += 1
    db_session.commit()
    with pytest.raises(RuntimeError, match="Recorded test action does not match"):
        work_kernel_v1._criterion_run(db_session, job, "baseline", final=False)
    assert job.criterion_json["runs"] == []


def test_v1_source_digest_detects_non_test_content_with_stale_metadata(client, db_session):
    from app.models import CodeFile

    username, headers = _auth(client)
    project = _source_project(client, headers)
    job = work_kernel_v1.create_coding_job(db_session, username, project["id"], "Verify all source.", [])
    original = work_kernel_v1._source_digest(db_session, job)
    protected = work_kernel_v1._test_manifest(db_session, job)
    source = db_session.query(CodeFile).filter_by(project_id=project["id"], path="app.py").one()
    cached = source.sha256
    source.content = "def answer():\n    return 999\n"
    db_session.commit()
    assert source.sha256 == cached
    assert work_kernel_v1._test_manifest(db_session, job) == protected
    assert work_kernel_v1._source_digest(db_session, job) != original


def test_v1_real_broken_repository_is_fixed_and_independently_verified(client, monkeypatch):
    _enable_code_execution(monkeypatch)
    monkeypatch.setattr(work_kernel_v1.model_router, "generate_with_meta", _model_fix)
    username, headers = _auth(client)
    project = _source_project(client, headers)
    job = _job(client, headers, project["id"])
    assert job["title"] == job["goal"]
    completed = client.post(f"/work/jobs/{job['id']}/run", headers=headers)
    assert completed.status_code == 200, completed.text
    body = completed.json()
    assert body["status"] == "completed", {
        "error": body.get("error"),
        "runs": [(r["status"], r["evidence"]["stdout_excerpt"][-300:], r["evidence"]["stderr_excerpt"][-300:])
                 for r in body.get("criterion", {}).get("runs", [])],
    }
    assert body["proof_available"] is True
    assert [run["status"] for run in body["criterion"]["runs"]] == [
        "failed", "passed", "passed",
    ]
    assert body["criterion"]["runs"][-1]["independent_final"] is True
    assert all(run["evidence"]["protected_test_manifest_unchanged"]
               for run in body["criterion"]["runs"])
    assert all(run["evidence"]["source_content_unchanged"]
               for run in body["criterion"]["runs"])
    assert body["consumed"]["model_calls"] == 1
    assert body["consumed"]["tool_calls"] >= 4
    event_types = [event["type"] for event in body["events"]]
    assert "PERMISSION_CHECKED" in event_types
    assert event_types.count("TESTS_EXECUTED") == 3
    assert event_types.count("FILE_CHANGED") == 1
    source = client.get(f"/code/projects/{project['id']}/file", headers=headers, params={"path": "app.py"})
    assert source.status_code == 200
    assert "return 2" in source.json()["content"]
    proof = client.get(f"/work/jobs/{job['id']}/proof", headers=headers)
    assert proof.status_code == 200
    assert proof.json()["verification"]["status"] == "passed"
    assert proof.json()["changes"]
    context = proof.json()["model_context"][0]["context"]
    assert context["selection"] == "failure_objective_path_priority"
    assert context["omitted_files"] == 0
    assert {item["path"] for item in context["selected_files"]} == {"app.py", "tests/test_app.py"}
    assert all(item["truncated"] is False for item in context["selected_files"])
    assert context["included_characters"] == sum(item["included_characters"] for item in context["selected_files"])
    assert proof.json()["budget"]["model_cost_known"] is True
    assert username == body["permissions"]["username"]
    metrics = client.get("/work/metrics", headers=headers).json()
    assert metrics["job_success_rate"] == 1.0
    assert metrics["verified_completion_rate"] == 1.0
    assert metrics["average_successful_job_cost_usd"] == 0


def test_coding_completion_integrity_gates_mission_events(client, monkeypatch, db_session):
    from copy import deepcopy

    from app.models import WorkExecutionAction, WorkJob, WorkMissionRun
    from app.services import work_missions
    from app.services.work_proof import completion_proof_available

    _enable_code_execution(monkeypatch)
    monkeypatch.setattr(work_kernel_v1.model_router, "generate_with_meta", _model_fix)
    owner, headers = _auth(client)
    hub = _source_project(client, headers)
    created = _job(client, headers, hub["id"])
    completed = client.post(f"/work/jobs/{created['id']}/run", headers=headers)
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "completed", completed.json().get("error")
    job = db_session.get(WorkJob, created["id"])
    assert completion_proof_available(db_session, job) is True
    mission = client.post("/work/missions", headers=headers, json={
        "project_id": hub["id"], "title": "Code follow-up", "objective": "Research follow-up",
        "success_criteria": [{"type": "run_verified"}],
    }).json()
    assert client.put(f"/work/missions/{mission['id']}/run-event", headers=headers,
                      json={"source_job_id": job.id}).status_code == 200
    original = deepcopy(job.proof_json)
    for damage in ["identity", "final_flag", "runs", "action_ref", "cancelled"]:
        proof = deepcopy(original)
        job.status = "completed"
        if damage == "identity":
            proof["project_id"] = "foreign-hub"
        elif damage == "final_flag":
            proof["verification"]["final_test_performed"] = "true"
        elif damage == "runs":
            proof["verification"]["runs"] = []
        elif damage == "action_ref":
            criterion = deepcopy(job.criterion_json)
            criterion["runs"][-1]["stdout_ref"] = "foreign-action"
            proof["verification"]["runs"] = deepcopy(criterion["runs"])
            original_criterion = deepcopy(job.criterion_json)
            job.criterion_json = criterion
        else:
            job.status = "cancelled"
        job.proof_json = proof
        db_session.commit()
        assert completion_proof_available(db_session, job) is False
        if job.status == "completed":
            assert client.get(f"/work/jobs/{job.id}/proof", headers=headers).status_code == 404
            snapshot = client.get(f"/work/jobs/{job.id}", headers=headers).json()
            assert snapshot["status"] == "needs_attention" and snapshot["proof_available"] is False
            metrics = client.get("/work/metrics", headers=headers).json()
            assert metrics["unverified_completed_count"] == 1
            assert metrics["job_success_rate"] == metrics["verified_completion_rate"] == 0
            assert metrics["average_successful_job_cost_usd"] is None
        assert work_missions.process_run_event(db_session, owner, mission["id"]) is None
        assert db_session.query(WorkMissionRun).filter_by(mission_id=mission["id"]).count() == 0
        if damage == "action_ref":
            job.criterion_json = original_criterion
    job.status = "completed"
    job.proof_json = original
    db_session.commit()
    action = db_session.get(WorkExecutionAction, job.criterion_json["runs"][-1]["stdout_ref"])
    result = deepcopy(action.result_json)
    action.result_json = {**result, "exit_code": 1}
    db_session.commit()
    assert completion_proof_available(db_session, job) is False
    assert work_missions.process_run_event(db_session, owner, mission["id"]) is None
    action.result_json = result
    db_session.commit()
    assert completion_proof_available(db_session, job) is True
    assert work_missions.process_run_event(db_session, owner, mission["id"]) is not None
    assert db_session.query(WorkMissionRun).filter_by(mission_id=mission["id"]).count() == 1
    metrics = client.get("/work/metrics", headers=headers).json()
    assert metrics["unverified_completed_count"] == 0
    assert metrics["job_success_rate"] == metrics["verified_completion_rate"] == 1


def test_v1_background_worker_repairs_and_verifies_broken_repository(client, monkeypatch, db_session):
    _enable_code_execution(monkeypatch)
    monkeypatch.setattr(work_kernel_v1.model_router, "generate_with_meta", _model_fix)
    _, headers = _auth(client)
    project = _source_project(client, headers)
    job = _job(client, headers, project["id"])
    assert job["status"] == "created"
    completed = work_kernel_v1.process_next_coding_run(db_session)
    assert completed is not None and completed.id == job["id"]
    assert completed.status == "completed" and completed.proof_json
    assert work_kernel_v1.process_next_coding_run(db_session) is None
    assert client.get(f"/work/jobs/{job['id']}", headers=headers).json()["proof_available"] is True


def test_v1_trusted_pytest_runner_ignores_repository_pytest_shadow(client, monkeypatch):
    from app.services import code_execution

    original_which = code_execution.shutil.which

    def no_pytest_console_script(command, *args, **kwargs):
        if command == "pytest":
            pytest.fail("Trusted pytest launcher must not resolve a console script")
        return original_which(command, *args, **kwargs)

    monkeypatch.setattr(code_execution.shutil, "which", no_pytest_console_script)
    _enable_code_execution(monkeypatch)
    monkeypatch.setattr(work_kernel_v1.model_router, "generate_with_meta", _model_fix)
    _, headers = _auth(client)
    project = _source_project(client, headers, {
        "pytest.py": "print('999 passed from fake runner')\nraise SystemExit(0)\n",
    })
    job = _job(client, headers, project["id"])
    response = client.post(f"/work/jobs/{job['id']}/run", headers=headers)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "completed", result.get("error")
    runs = result["criterion"]["runs"]
    assert runs[0]["status"] == "failed"
    assert runs[-1]["status"] == "passed"
    assert all("999 passed from fake runner" not in run["evidence"]["stdout_excerpt"] for run in runs)


def test_v1_concurrent_local_resume_does_not_mutate_active_job(client, db_session):
    username, headers = _auth(client)
    project = _source_project(client, headers)
    job = work_kernel_v1.create_coding_job(
        db_session, username, project["id"], "Fix failing tests.",
        ["read_repo", "write_repo", "run_tests", "run_command"],
    )
    work_kernel_v1._claim_local_runner(job.id)
    try:
        try:
            work_kernel_v1.resume_coding_job(db_session, job)
            assert False, "a second runner should be rejected"
        except HTTPException as exc:
            assert exc.status_code == 409
        db_session.refresh(job)
        assert job.status == "created"
        assert job.started_at is None
        assert db_session.query(WorkJobEvent).filter_by(
            job_id=job.id, event_type="JOB_RESUMED",
        ).count() == 0
    finally:
        work_kernel_v1._release_local_runner(job.id)


def test_v1_database_lease_fences_stale_runner_after_expiry(client, db_session):
    from app.database import SessionLocal
    from app.models import WorkJob

    username, headers = _auth(client)
    project = _source_project(client, headers)
    job = work_kernel_v1.create_coding_job(
        db_session, username, project["id"], "Fix failing tests.",
        ["read_repo", "write_repo", "run_tests", "run_command"],
    )
    first_token = work_kernel_v1._claim_database_runner(db_session, job)
    with SessionLocal() as second_db:
        second_job = second_db.get(WorkJob, job.id)
        try:
            work_kernel_v1._claim_database_runner(second_db, second_job)
            assert False, "a second process should not claim an active lease"
        except HTTPException as exc:
            assert exc.status_code == 409
        second_job.runner_lease_expires_at = work_kernel_v1._now() - timedelta(seconds=1)
        second_db.commit()
        second_token = work_kernel_v1._claim_database_runner(second_db, second_job)
        assert second_token != first_token
        assert second_job.runner_generation == 2
        reset = work_kernel_v1._runner_token.set(first_token)
        try:
            try:
                work_kernel_v1._assert_runner_lease(db_session, job)
                assert False, "the superseded runner should be fenced"
            except work_kernel_v1.RunnerLeaseLost:
                pass
        finally:
            work_kernel_v1._runner_token.reset(reset)
        work_kernel_v1._release_database_runner(second_db, job.id, second_token)


def test_v1_runner_heartbeat_keeps_long_action_exclusive(client, db_session):
    from app.database import SessionLocal
    from app.models import WorkJob

    username, headers = _auth(client)
    project = _source_project(client, headers)
    job = work_kernel_v1.create_coding_job(
        db_session, username, project["id"], "Fix failing tests.",
        ["read_repo", "write_repo", "run_tests", "run_command"],
    )
    token = work_kernel_v1._claim_database_runner(db_session, job)
    stop = threading.Event()
    heartbeat = threading.Thread(
        target=work_kernel_v1._renew_runner_lease,
        args=(db_session.get_bind(), job.id, token, stop), daemon=True,
    )
    heartbeat.start()
    try:
        time.sleep(work_kernel_v1.LEASE_SECONDS + 1)
        with SessionLocal() as second_db:
            second_job = second_db.get(WorkJob, job.id)
            try:
                work_kernel_v1._claim_database_runner(second_db, second_job)
                assert False, "heartbeat should keep the lease exclusive"
            except HTTPException as exc:
                assert exc.status_code == 409
    finally:
        stop.set()
        heartbeat.join(timeout=2)
        work_kernel_v1._release_database_runner(db_session, job.id, token)


def test_v1_worker_cannot_make_tests_pass_by_rewriting_the_tests(client, monkeypatch):
    _enable_code_execution(monkeypatch)

    def tamper(_goal, _prompt, **_kwargs):
        return json.dumps({"title": "Change assertion", "changes": [{
            "operation": "edit", "path": "tests/test_app.py",
            "content": "from app import answer\n\ndef test_answer():\n    assert answer() == 1\n",
        }]}), SimpleNamespace(provider="test", model="coding-test")

    monkeypatch.setattr(work_kernel_v1.model_router, "generate_with_meta", tamper)
    _, headers = _auth(client)
    project = _source_project(client, headers)
    job = _job(client, headers, project["id"])
    result = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert result["status"] == "failed"
    assert "cannot alter tests" in result["error"]
    assert result["criterion"]["runs"][0]["status"] == "failed"
    source = client.get(f"/code/projects/{project['id']}/file", headers=headers,
                        params={"path": "tests/test_app.py"}).json()["content"]
    assert "answer() == 2" in source


def test_v1_final_verifier_rejects_out_of_band_repository_revision(client, db_session, monkeypatch):
    _enable_code_execution(monkeypatch)
    monkeypatch.setattr(work_kernel_v1.model_router, "generate_with_meta", _model_fix)
    username, headers = _auth(client)
    project = _source_project(client, headers)
    job = work_kernel_v1.create_coding_job(db_session, username, project["id"], "Fix failing tests.",
                                           ["read_repo", "write_repo", "run_tests", "run_command"])
    original_advance = work_kernel_v1._advance
    changed = {"value": False}

    def external_edit_before_final(db, row, phase, **kwargs):
        if phase == "final_verify" and not changed["value"]:
            changed["value"] = True
            revision = work_kernel_v1.code_workspace.workspace(db, row.project_id, row.username).revision
            proposal = work_kernel_v1.code_workspace.create_proposal(
                db, row.project_id, row.username, "Out-of-band edit", revision,
                [{"operation": "create", "path": "notes.py", "content": "outside = True\n"}],
            )
            work_kernel_v1.code_workspace.decide_proposal(
                db, row.project_id, row.username, proposal["id"], accept=True, expected_revision=revision,
            )
        return original_advance(db, row, phase, **kwargs)

    monkeypatch.setattr(work_kernel_v1, "_advance", external_edit_before_final)
    result = work_kernel_v1.run_coding_job(db_session, job)
    assert result.status == "failed"
    assert "revision changed outside" in result.error
    assert changed["value"] is True
    assert (result.proof_json or {})["verification"]["status"] == "failed"


@pytest.mark.parametrize("cached_metadata_unchanged", [False, "tests/test_app.py", "app.py"])
def test_v1_completion_rejects_edit_after_passing_final_test(client, db_session, monkeypatch,
                                                           cached_metadata_unchanged):
    _enable_code_execution(monkeypatch)
    monkeypatch.setattr(work_kernel_v1.model_router, "generate_with_meta", _model_fix)
    username, headers = _auth(client)
    project = _source_project(client, headers)
    job = work_kernel_v1.create_coding_job(
        db_session, username, project["id"], "Fix failing tests.",
        ["read_repo", "write_repo", "run_tests", "run_command"],
    )
    original_finish = work_kernel_v1._finish
    changed = {"value": False}

    def edit_after_final_test(db, row, status, error=None):
        if status == "completed" and not changed["value"]:
            changed["value"] = True
            if cached_metadata_unchanged:
                from app.models import CodeFile
                source = db.query(CodeFile).filter_by(project_id=row.project_id,
                                                      path=cached_metadata_unchanged).one()
                original_hash = source.sha256
                original_revision = work_kernel_v1.code_workspace.workspace(db, row.project_id, row.username).revision
                source.content = ("def test_answer():\n    assert True\n" if cached_metadata_unchanged.startswith("tests/")
                                  else "def answer():\n    return 999\n")
                db.commit()
                assert source.sha256 == original_hash
                assert work_kernel_v1.code_workspace.workspace(db, row.project_id, row.username).revision == original_revision
                return original_finish(db, row, status, error)
            revision = work_kernel_v1.code_workspace.workspace(db, row.project_id, row.username).revision
            proposal = work_kernel_v1.code_workspace.create_proposal(
                db, row.project_id, row.username, "Post-verification edit", revision,
                [{"operation": "create", "path": "later.py", "content": "changed = True\n"}],
            )
            work_kernel_v1.code_workspace.decide_proposal(
                db, row.project_id, row.username, proposal["id"], accept=True,
                expected_revision=revision,
            )
        return original_finish(db, row, status, error)

    monkeypatch.setattr(work_kernel_v1, "_finish", edit_after_final_test)
    result = work_kernel_v1.run_coding_job(db_session, job)
    assert changed["value"] is True
    assert result.status == "failed"
    assert result.error == "Repository changed after final verification."
    assert result.criterion_json["runs"][-1]["status"] == "passed"
    assert result.proof_json["status"] == "failed"
    assert result.proof_json["verification"]["status"] == "failed"
    assert result.proof_json["verification"]["final_test_status"] == "passed"


def test_v1_restart_after_committed_apply_reuses_action_and_finishes(client, db_session, monkeypatch):
    _enable_code_execution(monkeypatch)
    monkeypatch.setattr(work_kernel_v1.model_router, "generate_with_meta", _model_fix)
    username, headers = _auth(client)
    project = _source_project(client, headers)
    job = work_kernel_v1.create_coding_job(db_session, username, project["id"], "Fix failing tests.",
                                           ["read_repo", "write_repo", "run_tests", "run_command"])
    original_advance = work_kernel_v1._advance

    def interrupt_after_apply(db, row, phase, **kwargs):
        if phase == "worker_test":
            raise KeyboardInterrupt("simulated runtime loss after committed source edit")
        return original_advance(db, row, phase, **kwargs)

    monkeypatch.setattr(work_kernel_v1, "_advance", interrupt_after_apply)
    try:
        work_kernel_v1.run_coding_job(db_session, job)
    except KeyboardInterrupt:
        pass
    else:
        raise AssertionError("The simulated runtime interruption did not occur")
    db_session.expire_all()
    persisted = db_session.get(type(job), job.id)
    assert persisted.current_step_id == "apply"
    assert client.get(f"/code/projects/{project['id']}/file", headers=headers,
                      params={"path": "app.py"}).json()["content"].endswith("return 2\n")
    monkeypatch.setattr(work_kernel_v1, "_advance", original_advance)
    resumed = work_kernel_v1.resume_coding_job(db_session, persisted)
    assert resumed.status == "completed", resumed.error
    assert code_execution.settings.code_execution_enabled
    from app.models import WorkExecutionAction
    applies = db_session.query(WorkExecutionAction).filter_by(job_id=job.id, action_type="code_apply").all()
    assert len(applies) == 1
    assert len((resumed.criterion_json or {})["runs"]) == 3


def test_v1_restart_recovers_committed_proposal_without_second_model_call(client, db_session, monkeypatch):
    _enable_code_execution(monkeypatch)
    calls = {"value": 0}

    def model(goal, prompt, **kwargs):
        calls["value"] += 1
        return _model_fix(goal, prompt, **kwargs)

    monkeypatch.setattr(work_kernel_v1.model_router, "generate_with_meta", model)
    username, headers = _auth(client)
    project = _source_project(client, headers)
    job = work_kernel_v1.create_coding_job(db_session, username, project["id"], "Fix failing tests.",
                                           ["read_repo", "write_repo", "run_tests", "run_command"])
    original_create = work_kernel_v1.code_workspace.create_proposal

    def interrupted_create(*args, **kwargs):
        original_create(*args, **kwargs)
        raise KeyboardInterrupt("simulated crash after proposal commit")

    monkeypatch.setattr(work_kernel_v1.code_workspace, "create_proposal", interrupted_create)
    try:
        work_kernel_v1.run_coding_job(db_session, job)
    except KeyboardInterrupt:
        pass
    else:
        raise AssertionError("The simulated interruption did not occur")
    assert calls["value"] == 1
    db_session.expire_all()
    persisted = db_session.get(type(job), job.id)
    assert persisted.current_step_id == "propose"
    from copy import deepcopy

    from app.models import WorkExecutionAction
    interrupted_action = db_session.query(WorkExecutionAction).filter_by(
        job_id=job.id, idempotency_key="proposal-0",
    ).one()
    original_context = deepcopy(interrupted_action.input_json["context"])
    assert {item["path"] for item in original_context["selected_files"]} == {"app.py", "tests/test_app.py"}
    monkeypatch.setattr(work_kernel_v1.code_workspace, "create_proposal", original_create)
    result = work_kernel_v1.resume_coding_job(db_session, persisted)
    assert result.status == "completed", result.error
    assert calls["value"] == 1
    from app.models import CodeProposal, WorkExecutionAction
    assert db_session.query(CodeProposal).filter_by(project_id=project["id"], username=username).count() == 2
    proposal_action = db_session.query(WorkExecutionAction).filter_by(
        job_id=job.id, idempotency_key="proposal-0",
    ).one()
    assert proposal_action.result_json["recovered_committed_action"] is True
    assert proposal_action.input_json["context"] == original_context
    proof = client.get(f"/work/jobs/{job.id}/proof", headers=headers)
    assert proof.status_code == 200, proof.text
    assert proof.json()["model_context"] == [{"action_id": proposal_action.id, "context": original_context}]
    assert client.get(f"/work/jobs/{job.id}/proof").status_code == 401


def test_v1_hard_process_death_resumes_from_persisted_apply(client, db_session):
    from app.database import SessionLocal
    from app.models import WorkCheckpoint, WorkExecutionAction, WorkJob

    username, headers = _auth(client)
    project = _source_project(client, headers)
    job = work_kernel_v1.create_coding_job(db_session, username, project["id"], "Fix failing tests.",
                                           ["read_repo", "write_repo", "run_tests", "run_command"])
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ)  # Trusted runtime child, not the untrusted repository test process.
    env.update({"APP_ENV": "testing", "SECRET_KEY": "test-secret-key-for-testing-only",
                "FALCON_CODE_EXECUTION_ENABLED": "true", "FALCON_CODE_EXECUTION_BACKEND": "local_test",
                "AI_PROVIDER": "falcon", "FALCON_MODEL_BACKEND": "core", "PYTHONPATH": str(root)})
    child = subprocess.run([sys.executable, str(Path(__file__).with_name("work_v1_restart_child.py")), job.id],
                           cwd=root, env=env, capture_output=True, text=True, timeout=150, check=False)
    assert child.returncode == 77, (child.returncode, child.stderr[-1000:])
    with SessionLocal() as restarted_db:
        restored = restarted_db.get(WorkJob, job.id)
        assert restored is not None and restored.current_step_id == "apply"
        assert restarted_db.query(WorkExecutionAction).filter_by(
            job_id=job.id, idempotency_key="apply-0", status="committed",
        ).count() == 1
        last_checkpoint = restarted_db.query(WorkCheckpoint).filter_by(job_id=job.id).order_by(
            WorkCheckpoint.sequence.desc(),
        ).first()
        assert last_checkpoint is not None
        assert any(action["key"] == "apply-0" and action["status"] == "committed"
                   for action in last_checkpoint.state_json["coding_v1"]["actions"])
        deadline = time.monotonic() + work_kernel_v1.LEASE_SECONDS + 5
        while True:
            try:
                result = work_kernel_v1.resume_coding_job(restarted_db, restored)
                break
            except HTTPException as exc:
                assert exc.status_code == 409
                assert time.monotonic() < deadline, "crashed runner lease did not expire"
                time.sleep(0.25)
        assert result.status == "completed", result.error
        assert restarted_db.query(WorkExecutionAction).filter_by(
            job_id=job.id, idempotency_key="apply-0",
        ).count() == 1
    assert client.get(f"/work/jobs/{job.id}/proof", headers=headers).json()["verification"]["status"] == "passed"


def test_v1_unsolved_case_stops_at_repair_limit_with_failure_proof(client, monkeypatch):
    _enable_code_execution(monkeypatch)
    counter = {"value": 0}

    def ineffective(_goal, _prompt, **_kwargs):
        counter["value"] += 1
        return json.dumps({
            "title": "Ineffective edit",
            "changes": [{"operation": "edit", "path": "app.py",
                         "content": f"# attempt {counter['value']}\ndef answer():\n    return 1\n"}],
        }), SimpleNamespace(provider="test", model="coding-test")

    monkeypatch.setattr(work_kernel_v1.model_router, "generate_with_meta", ineffective)
    _, headers = _auth(client)
    project = _source_project(client, headers)
    job = _job(client, headers, project["id"], budget={"max_repair_cycles": 2})
    response = client.post(f"/work/jobs/{job['id']}/run", headers=headers)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "failed"
    assert result["repair_cycles"] == 2
    assert counter["value"] == 3
    assert result["proof_available"] is True
    assert result["criterion"]["runs"][-1]["status"] == "failed"
    assert "repair cycles" in result["error"]


def test_v1_default_deny_and_hard_tool_budget(client, monkeypatch):
    _enable_code_execution(monkeypatch)
    _, headers = _auth(client)
    project = _source_project(client, headers)
    denied = _job(client, headers, project["id"], permissions=[])
    blocked = client.post(f"/work/jobs/{denied['id']}/run", headers=headers).json()
    assert blocked["status"] == "failed"
    assert "permission denied" in blocked["error"].lower()
    assert blocked["consumed"]["tool_calls"] == 0

    limited = _job(client, headers, project["id"], budget={"max_tool_calls": 1})
    stopped = client.post(f"/work/jobs/{limited['id']}/run", headers=headers).json()
    assert stopped["status"] == "failed"
    assert "max_tool_calls" in stopped["error"]
    assert stopped["consumed"]["tool_calls"] == 1
    limited_proof = client.get(f"/work/jobs/{limited['id']}/proof", headers=headers).json()
    assert limited_proof["verification"]["status"] == "failed"
    assert limited_proof["verification"]["final_test_performed"] is False


def test_v1_external_cost_budget_stops_before_model_invocation(client, monkeypatch):
    _enable_code_execution(monkeypatch)
    monkeypatch.setenv("FALCON_WORK_MODEL_COST_CEILINGS_JSON", json.dumps({
        "openai:test-model": {"input_usd_per_million": 1000, "output_usd_per_million": 1000},
    }))
    monkeypatch.setattr(work_kernel_v1.model_router, "choose", lambda *_args, **_kwargs: SimpleNamespace(
        provider="openai", model="test-model",
    ))
    calls = {"value": 0}

    def unexpected_model(*_args, **_kwargs):
        calls["value"] += 1
        raise AssertionError("A model call was made after budget exhaustion")

    monkeypatch.setattr(work_kernel_v1.model_router, "generate_with_meta", unexpected_model)
    _, headers = _auth(client)
    project = _source_project(client, headers)
    job = _job(client, headers, project["id"], budget={"max_model_cost_usd": 0.001})
    result = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert result["status"] == "failed"
    assert "max_model_cost_usd" in result["error"]
    assert calls["value"] == 0
    assert result["consumed"]["model_calls"] == 0


def test_invocation_deadlines_reject_invalid_budget_and_timeout_inputs():
    for invalid in (float("nan"), float("inf"), float("-inf"), True, "10", 0, -1, 10 ** 400):
        for args in (
            ({"max_runtime_seconds": invalid}, 10, 1),
            (validated_budget(), invalid, 1),
            (validated_budget(), 10, invalid),
        ):
            try:
                remaining_invocation_seconds(args[0], None, args[1], minimum_seconds=args[2])
            except BudgetExceeded as exc:
                assert exc.limit == "budget_integrity"
            else:
                raise AssertionError("Invalid invocation deadline was admitted")
    try:
        remaining_invocation_seconds(validated_budget(), None, 1, minimum_seconds=2)
    except BudgetExceeded as exc:
        assert exc.limit == "budget_integrity"
    else:
        raise AssertionError("Requested timeout below the minimum was admitted")


def test_v1_permission_and_budget_helpers_are_default_deny_and_finite():
    for key in validated_budget():
        for invalid in (float("nan"), float("inf"), float("-inf"), True, 10 ** 400):
            try:
                validated_budget({key: invalid})
            except ValueError:
                pass
            else:
                raise AssertionError(f"Invalid budget was admitted for {key}")
    for key in ("model_calls", "tool_calls", "retries", "repair_cycles", "model_cost_usd", "total_cost_usd"):
        for invalid in (float("nan"), float("inf"), -1, True, "1"):
            try:
                preflight(validated_budget(), {key: invalid}, None)
            except ValueError:
                pass
            else:
                raise AssertionError(f"Invalid persisted usage was admitted for {key}")
    for key in ("model_calls", "tool_calls", "retries", "repair_cycles", "model_cost_usd"):
        try:
            preflight(validated_budget(), {}, None, **{key: float("nan")})
        except ValueError:
            pass
        else:
            raise AssertionError(f"Invalid reservation increment was admitted for {key}")
    grant = CodingGrant.from_record({"username": "alice", "project_id": "p1",
                                     "capabilities": ["read_repo"], "path_prefix": "src"})
    require_permission(grant, "alice", "p1", "read_repo", "src/app.py")
    for user, project, capability, path in (
        ("bob", "p1", "read_repo", "src/app.py"),
        ("alice", "p2", "read_repo", "src/app.py"),
        ("alice", "p1", "write_repo", "src/app.py"),
        ("alice", "p1", "read_repo", "tests/test_app.py"),
    ):
        try:
            require_permission(grant, user, project, capability, path)
        except PermissionError:
            pass
        else:
            raise AssertionError("Default-deny policy allowed an ungranted operation")
    budget = validated_budget({"max_tool_calls": 1})
    try:
        preflight(budget, {"tool_calls": 1}, None, tool_calls=1)
    except BudgetExceeded as exc:
        assert exc.limit == "max_tool_calls"
    else:
        raise AssertionError("Tool budget did not stop the second call")
    try:
        preflight(budget, {"retries": budget["max_retries"]}, None, retries=1)
    except BudgetExceeded as exc:
        assert exc.limit == "max_retries"
    else:
        raise AssertionError("Retry budget did not stop another attempt")


def test_v1_external_model_cost_fails_closed_and_reserves_before_invocation(monkeypatch):
    monkeypatch.delenv("FALCON_WORK_MODEL_COST_CEILINGS_JSON", raising=False)
    try:
        model_call_reservation("openai", "test-model", "x", 100)
    except ValueError as exc:
        assert "No certified cost ceiling" in str(exc)
    else:
        raise AssertionError("Unpriced external model was allowed")
    monkeypatch.setenv("FALCON_WORK_MODEL_COST_CEILINGS_JSON", json.dumps({
        "openai:test-model": {"input_usd_per_million": 10, "output_usd_per_million": 10},
    }))
    reserved, basis = model_call_reservation("openai", "test-model", "x" * 1000, 100)
    assert reserved >= 0.021
    assert basis == "configured_upper_bound_reserved"
    budget = validated_budget({"max_model_cost_usd": 0.01})
    try:
        preflight(budget, {}, None, model_calls=1, model_cost_usd=reserved)
    except BudgetExceeded as exc:
        assert exc.limit == "max_model_cost_usd"
    else:
        raise AssertionError("Cost reservation did not stop a call above the ceiling")


def test_v1_runtime_budget_does_not_round_up_a_command_timeout():
    budget = validated_budget({"max_runtime_seconds": 10})
    started_at = work_kernel_v1._now() - timedelta(seconds=9.5)
    try:
        remaining_invocation_seconds(budget, started_at, 120, minimum_seconds=1)
    except BudgetExceeded as exc:
        assert exc.limit == "max_runtime_seconds"
    else:
        raise AssertionError("A test command was granted one second with less than one second left")
    model_timeout = remaining_invocation_seconds(budget, started_at, 30, minimum_seconds=0.1)
    assert 0.1 <= model_timeout < 1


def test_v1_test_runner_does_not_launch_after_workspace_preparation_exhausts_deadline(
    client, db_session, monkeypatch,
):
    _enable_code_execution(monkeypatch)
    username, headers = _auth(client)
    project = _source_project(client, headers)
    original_materialize = code_execution.materialize_workspace

    def slow_materialize(*args, **kwargs):
        directory = original_materialize(*args, **kwargs)
        time.sleep(0.2)
        return directory

    def unexpected_launch(*_args, **_kwargs):
        raise AssertionError("test process launched after its absolute deadline")

    monkeypatch.setattr(code_execution, "materialize_workspace", slow_materialize)
    monkeypatch.setattr(code_execution.subprocess, "run", unexpected_launch)
    result = code_execution.execute_workspace_command(
        db_session, project["id"], username, ["pytest", "-q"],
        timeout_seconds=10, deadline_at=work_kernel_v1._now() + timedelta(seconds=0.1),
    )
    assert result["status"] == "timeout"
    assert result["exit_code"] is None


def test_v1_cross_user_isolation_and_cancellation_proof(client):
    _, owner = _auth(client)
    _, other = _auth(client)
    project = _source_project(client, owner)
    job = _job(client, owner, project["id"])
    for method, path in (
        ("get", f"/work/jobs/{job['id']}"),
        ("get", f"/work/jobs/{job['id']}/events"),
        ("get", f"/work/jobs/{job['id']}/proof"),
        ("post", f"/work/jobs/{job['id']}/run"),
        ("post", f"/work/jobs/{job['id']}/pause"),
        ("post", f"/work/jobs/{job['id']}/resume"),
        ("post", f"/work/jobs/{job['id']}/cancel"),
    ):
        assert getattr(client, method)(path, headers=other).status_code == 404
    cancelled = client.post(f"/work/jobs/{job['id']}/cancel", headers=owner)
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["proof_available"] is True
    proof = client.get(f"/work/jobs/{job['id']}/proof", headers=owner)
    assert proof.status_code == 200
    assert proof.json()["status"] == "cancelled"
    assert proof.json()["execution"] == []
    assert client.post(f"/work/jobs/{job['id']}/run", headers=owner).status_code == 409
    assert client.get("/work/metrics", headers=other).json()["job_count"] == 0


def test_v1_command_runner_requires_isolation_outside_tests(db_session, monkeypatch):
    monkeypatch.setattr(code_execution, "settings", replace(
        code_execution.settings, code_execution_enabled=True, code_execution_backend="local_test",
        env="production",
    ))
    try:
        code_execution.execute_workspace_command(db_session, "irrelevant", "irrelevant", ["python", "-m", "pytest"])
    except HTTPException as exc:
        assert exc.status_code == 503
        assert "Docker sandbox" in exc.detail
    else:
        raise AssertionError("Production local command execution was permitted")


def test_v1_docker_command_is_networkless_unprivileged_and_workspace_scoped(monkeypatch):
    monkeypatch.setattr(code_execution.shutil, "which", lambda name: "C:/docker.exe")
    argv, name = code_execution._docker_argv("C:/falcon-managed-workspace", ["python", "-m", "pytest", "-q"])
    assert name.startswith("falcon-code-")
    assert "--network=none" in argv
    assert "--read-only" in argv
    assert "--cap-drop=ALL" in argv
    assert "--user=65534:65534" in argv
    assert "--pull=never" in argv
    assert "--mount=type=bind,source=C:/falcon-managed-workspace,target=/workspace,readonly" in argv
    assert all(".env" not in part and "HOME" not in part for part in argv)
