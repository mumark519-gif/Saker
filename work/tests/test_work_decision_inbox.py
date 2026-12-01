"""Real Decision discovery, tenant boundaries, pagination and existing review API."""
from datetime import timedelta
from uuid import uuid4

from billing_support import paid_auth as _auth
from test_work_core import _approval_plan, _project

from app.models import WorkApproval, WorkJob, WorkMission, WorkMissionRun
from app.services import work_core


def waiting(client, owner, hub):
    created = client.post("/work/jobs", headers=owner, json={
        "project_id": hub["id"], "goal": "Send a reviewed project update.",
    })
    assert created.status_code == 201, created.text
    run = client.post(f"/work/jobs/{created.json()['id']}/run", headers=owner)
    assert run.status_code == 200 and run.json()["status"] == "waiting_approval", run.text
    return run.json()


def test_inbox_finds_old_run_outside_recent_history_without_executing(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _approval_plan)
    _, owner = _auth(client)
    hub = _project(client, owner)
    run = waiting(client, owner, hub)
    old = db_session.get(WorkJob, run["id"])
    old.updated_at = work_core.now() - timedelta(days=2)
    for index in range(101):
        db_session.add(WorkJob(id=uuid4().hex, username=old.username, project_id=hub["id"],
                               goal=f"History fixture {index}", status="completed", kind="general",
                               created_at=work_core.now(), updated_at=work_core.now()))
    db_session.commit()
    assert run["id"] not in {item["id"] for item in client.get("/work/jobs", headers=owner).json()["jobs"]}
    page = client.get("/work/decisions", headers=owner)
    assert page.status_code == 200, page.text
    entries = page.json()["decisions"]
    assert len(entries) == 1 and entries[0]["job_id"] == run["id"]
    assert entries[0]["decision"] == {
        key: run["approvals"][0][key] for key in entries[0]["decision"]
    }
    assert "input" not in entries[0] and "parameters" not in entries[0]
    unchanged = client.get(f"/work/jobs/{run['id']}", headers=owner).json()
    assert unchanged["status"] == "waiting_approval" and not unchanged["proof_available"]
    assert unchanged["events"] == run["events"]


def test_inbox_paginates_scoped_reviews_and_uses_existing_exact_approval(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _approval_plan)
    _, owner = _auth(client)
    hub = _project(client, owner)
    runs = [waiting(client, owner, hub) for _ in range(3)]
    pages = [client.get(f"/work/decisions?offset={index}&limit=1", headers=owner).json() for index in range(3)]
    assert [page["has_more"] for page in pages] == [True, True, False]
    assert len({page["decisions"][0]["decision"]["id"] for page in pages}) == 3
    assert client.get("/work/decisions?offset=3&limit=1", headers=owner).json()["decisions"] == []
    entry = pages[0]["decisions"][0]
    assert client.post(f"/work/jobs/{entry['job_id']}/steps/{entry['decision']['step_id']}/approve",
                       headers=owner, json={"scope_hash": "0" * 64}).status_code == 409
    approved = client.post(f"/work/jobs/{entry['job_id']}/steps/{entry['decision']['step_id']}/approve",
                           headers=owner, json={"scope_hash": entry["decision"]["scope_hash"]})
    assert approved.status_code == 200, approved.text
    assert entry["job_id"] not in {row["job_id"] for row in client.get("/work/decisions", headers=owner).json()["decisions"]}
    assert client.get(f"/work/jobs/{entry['job_id']}", headers=owner).json()["status"] == "pending"
    _, other = _auth(client)
    assert client.get("/work/decisions", headers=other).json()["decisions"] == []
    assert client.get(f"/work/decisions?project_id={hub['id']}", headers=other).status_code == 404
    assert {row["job_id"] for row in client.get(f"/work/decisions?project_id={hub['id']}", headers=owner).json()["decisions"]} == {run["id"] for run in runs[1:]}
    for query in ("offset=-1", "limit=0", "limit=101"):
        assert client.get(f"/work/decisions?{query}", headers=owner).status_code == 422


def test_expired_review_is_discoverable_and_refresh_does_not_duplicate_it(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _approval_plan)
    _, owner = _auth(client)
    hub = _project(client, owner)
    run = waiting(client, owner, hub)
    approval = db_session.get(WorkApproval, run["approvals"][0]["id"])
    approval.requested_at = work_core.now() - timedelta(hours=2)
    db_session.commit()
    entry = client.get("/work/decisions", headers=owner).json()["decisions"][0]
    response = client.post(f"/work/jobs/{run['id']}/steps/{entry['decision']['step_id']}/refresh-decision",
                           headers=owner, json={"scope_hash": entry["decision"]["scope_hash"]})
    assert response.status_code == 200, response.text
    entries = client.get("/work/decisions", headers=owner).json()["decisions"]
    assert len(entries) == 1
    assert entries[0]["decision"]["id"] != entry["decision"]["id"]
    assert entries[0]["decision"]["status"] == "pending"
    assert client.post(f"/work/jobs/{run['id']}/cancel", headers=owner).status_code == 200
    assert client.get("/work/decisions", headers=owner).json()["decisions"] == []


def test_cancelled_parent_hides_review_and_rejects_approval_before_reconciliation(client, monkeypatch, db_session):
    monkeypatch.setattr(work_core.planner, "create", _approval_plan)
    _, owner = _auth(client)
    hub = _project(client, owner)
    run = waiting(client, owner, hub)
    username = db_session.get(WorkJob, run["id"]).username
    mission = WorkMission(id=uuid4().hex, username=username, project_id=hub["id"],
                          title="Stopped responsibility", objective="Prepare an update", status="cancelled")
    db_session.add(mission)
    db_session.flush()
    db_session.add(WorkMissionRun(id=uuid4().hex, mission_id=mission.id, job_id=run["id"],
                                 username=username, trigger_key="cancel-window"))
    db_session.commit()
    assert client.get("/work/decisions", headers=owner).json()["decisions"] == []
    decision = run["approvals"][0]
    rejected = client.post(f"/work/jobs/{run['id']}/steps/{decision['step_id']}/approve", headers=owner,
                           json={"scope_hash": decision["scope_hash"]})
    assert rejected.status_code == 409, rejected.text
    assert client.get(f"/work/jobs/{run['id']}", headers=owner).json()["status"] == "waiting_approval"
