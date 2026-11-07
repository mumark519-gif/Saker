"""HTTP dispatch must not execute long Work Runs outside trusted tests."""
from dataclasses import replace

import pytest
from billing_support import paid_auth as _auth
from test_work_core import _project, _verified_plan
from test_work_kernel_v1 import _enable_code_execution, _job, _model_fix, _source_project

from app.api import work as work_api
from app.models import WorkJob, WorkStep
from app.services import work_core, work_kernel_v1, work_runner


def _background(monkeypatch, environment):
    # Even an accidentally enabled development/production inline flag cannot
    # move long execution back into the request.
    monkeypatch.setattr(work_api, "settings", replace(
        work_api.settings, env=environment, inline_task_execution=True,
    ))
    def forbidden(*args, **kwargs):
        pytest.fail("The HTTP request executed a long Run inline")
    monkeypatch.setattr(work_api, "run_job", forbidden)
    monkeypatch.setattr(work_api, "run_coding_job", forbidden)


@pytest.mark.parametrize("environment", ["development", "production"])
def test_general_start_and_resume_dispatch_to_existing_worker(client, monkeypatch, db_session, environment):
    _background(monkeypatch, environment)
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Prepare a verified summary.",
    }).json()
    endpoint = f"/work/jobs/{job['id']}"
    queued = client.post(endpoint + "/run", headers=headers)
    assert queued.status_code == 200, queued.text
    assert queued.json()["status"] == "pending"
    assert not queued.json()["proof_available"]
    row = db_session.get(WorkJob, job["id"])
    assert row.started_at is None
    steps = db_session.query(WorkStep).filter_by(job_id=row.id).all()
    assert steps and all(step.attempts == 0 and step.status == "pending" for step in steps)
    assert "JOB_QUEUED" in [event["type"] for event in queued.json()["events"]]
    paused = client.post(endpoint + "/pause", headers=headers)
    assert paused.json()["status"] == "paused"
    resumed = client.post(endpoint + "/resume", headers=headers)
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["status"] == "pending"
    db_session.refresh(row)
    assert row.started_at is None
    completed = work_core.process_next_work_run(db_session)
    assert completed.id == row.id and completed.status == "completed", completed.error
    assert completed.proof_json
    assert work_core.process_next_work_run(db_session) is None
    assert client.post(endpoint + "/resume", headers=headers).status_code == 409


def test_coding_queued_resume_preserves_phase_and_worker_verifies(client, monkeypatch, db_session):
    _background(monkeypatch, "production")
    _enable_code_execution(monkeypatch)
    monkeypatch.setattr(work_kernel_v1.model_router, "generate_with_meta", _model_fix)
    _, headers = _auth(client)
    project = _source_project(client, headers)
    job = _job(client, headers, project["id"])
    endpoint = f"/work/jobs/{job['id']}"
    queued = client.post(endpoint + "/run", headers=headers)
    assert queued.status_code == 200, queued.text
    assert queued.json()["status"] == "created"
    assert not queued.json()["proof_available"]
    assert client.post(endpoint + "/pause", headers=headers).json()["status"] == "paused"
    resumed = client.post(endpoint + "/resume", headers=headers)
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["status"] == "pending"
    row = db_session.get(WorkJob, job["id"])
    assert row.started_at is None
    assert row.current_step_id == "inspect"
    completed = work_kernel_v1.process_next_coding_run(db_session)
    assert completed.id == row.id and completed.status == "completed", completed.error
    assert completed.proof_json["verification"]["status"] == "passed"
    assert work_kernel_v1.process_next_coding_run(db_session) is None


@pytest.mark.parametrize("coding", [False, True])
def test_dispatch_cannot_take_over_live_worker(client, monkeypatch, db_session, coding):
    _background(monkeypatch, "production")
    _, headers = _auth(client)
    project = _project(client, headers)
    job = (_job(client, headers, project["id"]) if coding else
           client.post("/work/jobs", headers=headers, json={
               "project_id": project["id"], "goal": "Prepare a verified summary.",
           }).json())
    row = db_session.get(WorkJob, job["id"])
    token = work_runner.claim(db_session, row, states={row.status})
    try:
        for action in ("run", "resume"):
            response = client.post(f"/work/jobs/{row.id}/{action}", headers=headers)
            assert response.status_code == 409, response.text
        db_session.refresh(row)
        assert row.status == job["status"] and row.started_at is None
    finally:
        work_runner.release(db_session, row.id, token)
