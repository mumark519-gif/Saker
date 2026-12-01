from copy import deepcopy

from billing_support import paid_auth as _auth
from test_work_core import _project, _verified_plan

from app.models import WorkJob, WorkStep
from app.services import work_core


def completed_run(client, owner, hub):
    created = client.post("/work/jobs", headers=owner, json={
        "project_id": hub["id"], "goal": "Prepare a verified project summary.",
    })
    assert created.status_code == 201, created.text
    completed = client.post(f"/work/jobs/{created.json()['id']}/run", headers=owner)
    assert completed.status_code == 200 and completed.json()["proof_available"], completed.text
    return completed.json()


def test_proof_library_paging_ownership_and_existing_receipt(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    hub = _project(client, owner)
    runs = [completed_run(client, owner, hub) for _ in range(3)]
    pages = [client.get(f"/work/proof?offset={index}&limit=1", headers=owner).json() for index in range(3)]
    assert [page["has_more"] for page in pages] == [True, True, False]
    assert {page["proof"][0]["job_id"] for page in pages} == {run["id"] for run in runs}
    assert all(page["inspected"] == 1 and page["withheld"] == 0 for page in pages)
    for entry in [page["proof"][0] for page in pages]:
        receipt = client.get(f"/work/jobs/{entry['job_id']}/proof", headers=owner)
        assert receipt.status_code == 200 and receipt.json()["job_id"] == entry["job_id"]
        assert "verification" not in entry and "steps" not in entry
    _, other = _auth(client)
    assert client.get("/work/proof", headers=other).json()["proof"] == []
    assert client.get(f"/work/proof?project_id={hub['id']}", headers=other).status_code == 404
    for query in ("offset=-1", "limit=0", "limit=101"):
        assert client.get(f"/work/proof?{query}", headers=owner).status_code == 422


def test_invalid_receipt_is_withheld_without_mutation_and_paging_can_continue(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    hub = _project(client, owner)
    valid = completed_run(client, owner, hub)
    damaged = completed_run(client, owner, hub)
    job = db_session.get(WorkJob, damaged["id"])
    proof = deepcopy(job.proof_json)
    proof["steps"][0]["observation_ids"] = ["not-owned-evidence"]
    job.proof_json = proof
    db_session.commit()
    first = client.get("/work/proof?limit=1", headers=owner)
    assert first.status_code == 200, first.text
    assert first.json() == {"proof": [], "offset": 0, "limit": 1, "inspected": 1, "withheld": 1, "has_more": True}
    second = client.get("/work/proof?limit=1&offset=1", headers=owner).json()
    assert second["proof"][0]["job_id"] == valid["id"]
    db_session.refresh(job)
    assert job.status == "completed" and job.proof_json == proof
    assert client.get(f"/work/jobs/{job.id}/proof", headers=owner).status_code == 404


def test_step_verification_damage_withholds_completion_without_mutation(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    hub = _project(client, owner)
    run = completed_run(client, owner, hub)
    step = db_session.query(WorkStep).filter_by(job_id=run["id"]).first()
    original = deepcopy(step.verification_json)
    for damaged in ({**original, "verified": False},
                    {**original, "observation_id": "not-owned-evidence"}, None):
        step.verification_json = damaged
        db_session.commit()
        detail = client.get(f"/work/jobs/{run['id']}", headers=owner)
        assert detail.status_code == 200
        assert detail.json()["status"] == "needs_attention"
        assert detail.json()["proof_available"] is False
        assert detail.json()["result"] == run["result"]
        assert client.get(f"/work/jobs/{run['id']}/proof", headers=owner).status_code == 404
        assert client.get("/work/proof", headers=owner).json()["proof"] == []
        db_session.refresh(step)
        assert step.verification_json == damaged and step.status == "completed"
    step.verification_json = original
    db_session.commit()
    assert client.get(f"/work/jobs/{run['id']}/proof", headers=owner).status_code == 200
