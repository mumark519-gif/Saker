"""Only work that does what was asked is charged: reviewer verdict and the person's own answer."""
from datetime import datetime, timedelta, timezone

from auth_support import _auth
from test_work_core import _project, _verified_plan

from app.database import SessionLocal
from app.models import WorkJob
from app.services import outcome_review, work_core

GOAL = "Prepare a verified project summary."


def _run(client, headers, project_id):
    job = client.post("/work/jobs", headers=headers, json={"project_id": project_id, "goal": GOAL}).json()
    return client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()


def test_reviewer_pass_is_charged_and_shown_on_receipt(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = _run(client, headers, project["id"])
    assert job["status"] == "completed"
    assert job["criterion"]["outcome_review"]["status"] == "passed"
    assert client.get("/work/usage", headers=headers).json()["verified"] == 1


def test_reviewer_gaps_are_not_charged(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    verdict = '{"meets_request": false, "missing": ["The summary skips the budget section"], "summary": "Partly done."}'
    monkeypatch.setattr(work_core, "_review_generate", lambda db, job, prompt: (verdict, None))
    _, headers = _auth(client)
    project = _project(client, headers)
    job = _run(client, headers, project["id"])
    review = job["criterion"]["outcome_review"]
    assert job["status"] == "completed" and review["status"] == "gaps"
    assert review["missing"] == ["The summary skips the budget section"]
    usage = client.get("/work/usage", headers=headers).json()
    assert usage["verified"] == 0 and usage["not_charged"] == 1
    # The person can still accept it, and then it counts.
    accepted = client.post(f"/work/jobs/{job['id']}/outcome", headers=headers, json={"accepted": True}).json()
    assert accepted["criterion"]["user_review"]["verdict"] == "accepted"
    assert client.get("/work/usage", headers=headers).json()["verified"] == 1


def test_reviewer_failure_means_no_charge(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)

    def broken(db, job, prompt):
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(work_core, "_review_generate", broken)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = _run(client, headers, project["id"])
    assert job["status"] == "completed"
    assert job["criterion"]["outcome_review"]["status"] == "unavailable"
    assert client.get("/work/usage", headers=headers).json()["verified"] == 0


def test_person_can_reject_within_three_days(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, headers = _auth(client)
    project = _project(client, headers)
    job = _run(client, headers, project["id"])
    res = client.post(f"/work/jobs/{job['id']}/outcome", headers=headers, json={"accepted": False, "note": "Wrong project"})
    assert res.status_code == 200 and res.json()["criterion"]["user_review"]["verdict"] == "rejected"
    assert client.get("/work/usage", headers=headers).json()["verified"] == 0
    with SessionLocal() as db:
        db.get(WorkJob, job["id"]).completed_at = datetime.now(timezone.utc) - timedelta(days=4)
        db.commit()
    late = client.post(f"/work/jobs/{job['id']}/outcome", headers=headers, json={"accepted": True})
    assert late.status_code == 409


def test_unfinished_jobs_cannot_be_accepted(client, monkeypatch):
    _, headers = _auth(client)
    project = _project(client, headers)
    job = client.post("/work/jobs", headers=headers, json={"project_id": project["id"], "goal": GOAL}).json()
    assert client.post(f"/work/jobs/{job['id']}/outcome", headers=headers, json={"accepted": True}).status_code == 409


def test_verdict_parsing_is_strict():
    assert outcome_review._parse('{"meets_request": true, "missing": []}')["meets_request"] is True
    # "true" with listed gaps is treated as not met.
    assert outcome_review._parse('{"meets_request": true, "missing": ["x"]}')["meets_request"] is False
    for bad in ("", "yes", '{"meets_request": "yes"}'):
        try:
            outcome_review._parse(bad)
            raise AssertionError(bad)
        except ValueError:
            pass
