"""Finance workspace reads canonical Work without creating another task."""
from billing_support import paid_auth
from test_finance_api import _auth
from test_finance_workflow import _provider

from app.database import SessionLocal
from app.finance import data
from app.finance.workflow import FINANCE_WORKFLOW
from app.models import AgentTask, WorkStep
from app.services import work_core


def test_finance_api_projects_work_and_preserves_legacy_history(client, monkeypatch):
    monkeypatch.setattr(data, "create_finance_data_provider", _provider)
    username, headers = paid_auth(client)
    project = client.post("/projects", headers=headers, json={"name": "Finance projection"}).json()
    response = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Selected valuation",
        "finance": {"primary_symbol": "NVDA", "artifacts": {"spreadsheet": True, "memo": True}},
    })
    assert response.status_code == 201, response.text
    job_id = response.json()["id"]
    queued = client.get(f"/finance/runs/{job_id}", headers=headers)
    assert queued.status_code == 200
    assert queued.json()["work_job_id"] == job_id
    assert queued.json()["output"] is None and queued.json()["events"]
    with SessionLocal() as worker:
        assert worker.query(AgentTask).count() == 0
        assert work_core.process_next_work_run(worker).status == "completed"
        worker.add(AgentTask(id="legacy-finance-history", username=username, goal="Historical analysis",
                             status="completed", input_json={"workflow": FINANCE_WORKFLOW}, output_json={"legacy": True}))
        worker.commit()
    completed = client.get(f"/finance/runs/{job_id}", headers=headers).json()
    assert completed["status"] == "completed" and completed["proof_available"]
    assert completed["output"]["primary_symbol"] == "NVDA"
    assert len(completed["output"]["artifacts"]) == 2
    for artifact in completed["output"]["artifacts"]:
        download = client.get(artifact["download"], headers=headers)
        assert download.status_code == 200, download.text
        assert download.content
    listed = client.get("/finance/runs", headers=headers).json()
    assert {row["id"] for row in listed} == {job_id, "legacy-finance-history"}
    assert client.get("/finance/runs?offset=1", headers=headers).json() == listed[1:]
    legacy = client.get("/finance/runs/legacy-finance-history", headers=headers).json()
    assert legacy["output"] == {"legacy": True}
    with SessionLocal() as db:
        source = db.query(WorkStep).filter_by(job_id=job_id, capability="finance").one()
        source.result_json = {**source.result_json, "primary_symbol": "AMD"}
        db.commit()
    damaged = client.get(f"/finance/runs/{job_id}", headers=headers).json()
    assert damaged["status"] == "needs_attention" and damaged["output"] is None
    assert not damaged["proof_available"]


def test_finance_projection_does_not_expose_other_owners_or_general_work(client):
    _, owner = paid_auth(client)
    project = client.post("/projects", headers=owner, json={"name": "Owned finance"}).json()
    finance = client.post("/work/jobs", headers=owner, json={
        "project_id": project["id"], "goal": "Selected valuation", "finance": {"primary_symbol": "NVDA"},
    }).json()
    general = client.post("/work/jobs", headers=owner, json={
        "project_id": project["id"], "goal": "Explain the saved project instructions",
    }).json()
    assert client.get(f"/finance/runs/{general['id']}", headers=owner).status_code == 404
    _, stranger = _auth(client)
    assert client.get(f"/finance/runs/{finance['id']}", headers=stranger).status_code == 404
    assert client.get("/finance/runs", headers=stranger).json() == []


def test_finance_create_and_revision_use_work_with_personal_project(client, monkeypatch):
    from app.models import Project, WorkJob

    monkeypatch.setattr(data, "create_finance_data_provider", _provider)
    _, headers = paid_auth(client)
    body = {"primary_symbol": "nvda", "comparison_symbols": ["amd", "AMD"],
            "artifacts": {"spreadsheet": False, "memo": False}}
    created = client.post("/finance/runs", headers=headers, json=body)
    assert created.status_code == 200, created.text
    original = created.json()
    assert original["work_job_id"] == original["id"] and original["output"] is None
    with SessionLocal() as worker:
        assert worker.query(AgentTask).count() == 0
        assert worker.get(Project, original["project_id"]).context_json["purpose"] == "personal_finance"
        assert work_core.process_next_work_run(worker).status == "completed"
    revised = client.post("/finance/runs", headers=headers, json={
        **body, "revision_of": original["id"], "assumptions": {"discount_rate": 0.12},
    })
    assert revised.status_code == 200, revised.text
    revision = revised.json()
    assert revision["revision_of"] == original["id"] and revision["project_id"] == original["project_id"]
    with SessionLocal() as worker:
        assert worker.query(AgentTask).count() == 0
        assert worker.query(Project).count() == 1
        assert worker.get(WorkJob, revision["id"]).plan_json["revision_of"] == original["id"]
        assert work_core.process_next_work_run(worker).status == "completed"
    result = client.get(f"/finance/runs/{revision['id']}", headers=headers).json()
    assert result["proof_available"] and result["output"]["assumptions"]["discount_rate"] == 0.12
    previous = client.get(f"/finance/runs/{original['id']}", headers=headers).json()
    assert previous["proof_available"]
    assert any(event["type"] == "revision_created" and event["payload"]["revision_run_id"] == revision["id"]
               for event in previous["events"])
    assert client.post("/finance/runs", headers=headers, json={
        **body, "primary_symbol": "AMD", "revision_of": original["id"],
    }).status_code == 422


def test_finance_admission_denies_free_invalid_and_foreign_project_without_jobs(client, monkeypatch):
    from app.models import WorkJob

    monkeypatch.setattr(data, "create_finance_data_provider", lambda: (_ for _ in ()).throw(AssertionError("Admission called provider")))
    _, free = _auth(client)
    assert client.post("/finance/runs", headers=free, json={"primary_symbol": "NVDA"}).status_code == 403
    _, paid = paid_auth(client)
    assert client.post("/finance/runs", headers=paid, json={"primary_symbol": "../../private"}).status_code == 422
    assert client.post("/finance/runs", headers=paid, json={"primary_symbol": "NVDA", "project_id": "foreign"}).status_code == 404
    with SessionLocal() as db:
        assert db.query(WorkJob).count() == db.query(AgentTask).count() == 0


def test_finance_revision_checkpoint_failure_does_not_admit_job_or_lineage(client, monkeypatch):
    import pytest

    from app.models import AgentTaskEvent, WorkJob

    username, headers = paid_auth(client)
    with SessionLocal() as db:
        db.add(AgentTask(id="legacy-revision-source", username=username, goal="Historical analysis", status="completed",
                         input_json={"workflow": FINANCE_WORKFLOW, "primary_symbol": "NVDA"}))
        db.commit()
    monkeypatch.setattr(work_core, "checkpoint", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("checkpoint unavailable")))
    with pytest.raises(RuntimeError, match="checkpoint unavailable"):
        client.post("/finance/runs", headers=headers, json={"primary_symbol": "NVDA", "revision_of": "legacy-revision-source"})
    with SessionLocal() as db:
        assert db.query(WorkJob).count() == 0
        assert db.query(AgentTask).count() == 1
        assert db.query(AgentTaskEvent).count() == 0
