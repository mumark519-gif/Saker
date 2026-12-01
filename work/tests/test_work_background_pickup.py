"""General Work and Mission Runs share one durable background pickup."""

from billing_support import paid_auth as _auth
from test_work_core import _project, _verified_plan

from app.services import work_core


def test_general_work_job_executes_without_inline_run_endpoint(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    created = client.post("/work/jobs", headers=owner, json={
        "project_id": project["id"], "goal": "Prepare a verified project summary.",
    })
    assert created.status_code == 201, created.text
    job = created.json()
    assert job["status"] == "pending"
    executed = work_core.process_next_work_run(db_session)
    assert executed is not None and executed.id == job["id"]
    assert executed.status == "completed" and executed.proof_json
    assert work_core.process_next_work_run(db_session) is None
    assert client.get(f"/work/jobs/{job['id']}", headers=owner).json()["status"] == "completed"
