"""Three mandatory Work V1 outcomes with real Docker-backed pytest execution."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from test_finance_api import _auth
from test_work_kernel_v1 import _job, _model_fix, _source_project
from test_work_v1_docker_runtime import _docker_ready

from app.database import SessionLocal
from app.models import WorkExecutionAction, WorkJob
from app.services import code_execution, work_kernel_v1


def _enable_docker(monkeypatch):
    monkeypatch.setattr(code_execution, "settings", replace(
        code_execution.settings, code_execution_enabled=True, code_execution_backend="docker",
        code_execution_image="falcon-code-sandbox:py311",
    ))


@pytest.mark.skipif(not _docker_ready(), reason="Falcon Docker sandbox image/daemon unavailable")
def test_work_v1_docker_acceptance_a_verified_success(client, monkeypatch):
    _enable_docker(monkeypatch)
    monkeypatch.setattr(work_kernel_v1.model_router, "generate_with_meta", _model_fix)
    _, headers = _auth(client)
    project = _source_project(client, headers)
    job = _job(client, headers, project["id"])
    response = client.post(f"/work/jobs/{job['id']}/run", headers=headers)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "completed", result.get("error")
    assert [run["status"] for run in result["criterion"]["runs"]] == ["failed", "passed", "passed"]
    assert result["criterion"]["runs"][-1]["independent_final"] is True
    proof = client.get(f"/work/jobs/{job['id']}/proof", headers=headers).json()
    assert proof["verification"]["status"] == "passed"


@pytest.mark.skipif(not _docker_ready(), reason="Falcon Docker sandbox image/daemon unavailable")
def test_work_v1_docker_acceptance_b_hard_restart(client, db_session, monkeypatch):
    _enable_docker(monkeypatch)
    username, headers = _auth(client)
    project = _source_project(client, headers)
    job = work_kernel_v1.create_coding_job(
        db_session, username, project["id"], "Fix failing tests.",
        ["read_repo", "write_repo", "run_tests", "run_command"],
    )
    root = Path(__file__).resolve().parents[1]
    environment = dict(os.environ)
    environment.update({
        "APP_ENV": "testing", "SECRET_KEY": "test-secret-key-for-testing-only",
        "FALCON_CODE_EXECUTION_ENABLED": "true", "FALCON_CODE_EXECUTION_BACKEND": "docker",
        "FALCON_CODE_EXECUTION_IMAGE": "falcon-code-sandbox:py311",
        "AI_PROVIDER": "falcon", "FALCON_MODEL_BACKEND": "core", "PYTHONPATH": str(root),
    })
    child = subprocess.run(
        [sys.executable, str(Path(__file__).with_name("work_v1_restart_child.py")), job.id],
        cwd=root, env=environment, capture_output=True, text=True, timeout=180, check=False,
    )
    assert child.returncode == 77, (child.returncode, child.stderr[-1000:])
    with SessionLocal() as restarted_db:
        restored = restarted_db.get(WorkJob, job.id)
        assert restored is not None and restored.current_step_id == "apply"
        deadline = time.monotonic() + work_kernel_v1.LEASE_SECONDS + 8
        while True:
            try:
                result = work_kernel_v1.resume_coding_job(restarted_db, restored)
                break
            except HTTPException as exc:
                assert exc.status_code == 409
                assert time.monotonic() < deadline, "crashed runner lease did not expire"
                time.sleep(0.25)
        assert result.status == "completed", {
            "error": result.error,
            "runs": [
                (run["status"], run["evidence"]["stdout_excerpt"][-300:],
                 run["evidence"]["stderr_excerpt"][-300:])
                for run in (result.criterion_json or {}).get("runs", [])
            ],
        }
        assert restarted_db.query(WorkExecutionAction).filter_by(
            job_id=job.id, idempotency_key="apply-0",
        ).count() == 1
    proof = client.get(f"/work/jobs/{job.id}/proof", headers=headers).json()
    assert proof["verification"]["status"] == "passed"


@pytest.mark.skipif(not _docker_ready(), reason="Falcon Docker sandbox image/daemon unavailable")
def test_work_v1_docker_acceptance_c_bounded_unresolved_failure(client, monkeypatch):
    _enable_docker(monkeypatch)
    calls = {"value": 0}

    def ineffective(_goal, _prompt, **_kwargs):
        calls["value"] += 1
        return json.dumps({"title": "Ineffective edit", "changes": [{
            "operation": "edit", "path": "app.py",
            "content": f"# attempt {calls['value']}\ndef answer():\n    return 1\n",
        }]}), SimpleNamespace(provider="test", model="coding-test")

    monkeypatch.setattr(work_kernel_v1.model_router, "generate_with_meta", ineffective)
    _, headers = _auth(client)
    project = _source_project(client, headers)
    job = _job(client, headers, project["id"], budget={"max_repair_cycles": 2})
    response = client.post(f"/work/jobs/{job['id']}/run", headers=headers)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "failed"
    assert result["repair_cycles"] == 2
    assert calls["value"] == 3
    assert result["criterion"]["runs"][-1]["status"] == "failed"
    proof = client.get(f"/work/jobs/{job['id']}/proof", headers=headers).json()
    assert proof["status"] == "failed"
