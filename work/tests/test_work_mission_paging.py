from datetime import datetime, timedelta, timezone
from uuid import uuid4

from billing_support import paid_auth as _auth
from test_work_core import _project, _verified_plan

from app.database import SessionLocal
from app.models import WorkJob, WorkMission, WorkMissionRun
from app.services import work_core, work_missions


def test_mission_pages_reach_older_records_and_preserve_owner_scope(client):
    username, owner = _auth(client)
    project = _project(client, owner)
    with SessionLocal() as db:
        for index in range(105):
            db.add(WorkMission(id=uuid4().hex, username=username, project_id=project["id"],
                               title=f"Mission {index}", objective="Review", status="active",
                               schedule_cron="0 9 * * *" if index == 0 else None,
                               success_criteria_json=[], policy_json={}))
        db.commit()
    first = client.get("/work/missions?limit=100", headers=owner).json()
    second = client.get("/work/missions?offset=100&limit=100", headers=owner).json()
    assert len(first["missions"]) == 100 and first["has_more"] is True
    assert len(second["missions"]) == 5 and second["has_more"] is False
    assert any(row["title"] == "Mission 0" and row["schedule_cron"] for row in second["missions"])
    assert not ({row["id"] for row in first["missions"]} & {row["id"] for row in second["missions"]})
    _, other = _auth(client)
    assert client.get("/work/missions", headers=other).json()["missions"] == []
    assert client.get(f"/work/missions?project_id={project['id']}", headers=other).status_code == 404
    for suffix in ("limit=0", "limit=101", "offset=-1"):
        assert client.get(f"/work/missions?{suffix}", headers=owner).status_code == 422


def test_mission_history_withholds_same_owner_run_from_another_hub(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    username, owner = _auth(client)
    first_hub = _project(client, owner)
    other_hub = _project(client, owner)
    missions = []
    for hub in (first_hub, other_hub):
        response = client.post("/work/missions", headers=owner, json={
            "project_id": hub["id"], "title": "Scoped history",
            "objective": "Prepare a verified project summary.",
            "success_criteria": [{"type": "run_verified"}],
        })
        assert response.status_code == 201, response.text
        missions.append(response.json())
    response = client.post(f"/work/missions/{missions[1]['id']}/runs", headers=owner,
                           json={"trigger_key": "other-hub"})
    assert response.status_code == 201, response.text
    run_id = response.json()["id"]
    # Simulate an invalid imported/stored link, not an authorized runtime action.
    with SessionLocal() as db:
        link = db.query(WorkMissionRun).filter_by(job_id=run_id, username=username).one()
        link.mission_id = missions[0]["id"]
        db.commit()
    detail = client.get(f"/work/missions/{missions[0]['id']}", headers=owner)
    assert detail.status_code == 200
    assert detail.json()["runs"] == []
    job = client.get(f"/work/jobs/{run_id}", headers=owner)
    assert job.status_code == 200
    assert job.json()["mission_id"] is None
    history_path = f"/work/missions/{missions[0]['id']}/runs"
    assert client.get(history_path, headers=owner).json()["runs"] == []
    listed = client.get("/work/missions", headers=owner).json()["missions"]
    assert next(item for item in listed if item["id"] == missions[0]["id"])["runs"] == []
    replay = client.post(f"/work/missions/{missions[0]['id']}/runs", headers=owner,
                         json={"trigger_key": "other-hub"})
    assert replay.status_code == 404
    executed = []
    monkeypatch.setattr(work_missions, "run_job", lambda db, job: executed.append(job.id))
    with SessionLocal() as db:
        assert work_missions.process_next_mission_run(db) is None
    assert executed == []
    with SessionLocal() as db:
        link = db.query(WorkMissionRun).filter_by(job_id=run_id, username=username).one()
        link.mission_id = missions[1]["id"]
        db.commit()
    valid = client.get(f"/work/missions/{missions[1]['id']}", headers=owner).json()
    assert [item["job"]["id"] for item in valid["runs"]] == [run_id]
    job = client.get(f"/work/jobs/{run_id}", headers=owner)
    assert job.status_code == 200
    assert job.json()["mission_id"] == missions[1]["id"]


def test_mission_run_history_pages_are_bounded_and_owner_scoped(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    hub = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": hub["id"], "title": "History pages", "objective": "Review project",
        "success_criteria": [{"type": "run_verified"}],
    }).json()
    path = f"/work/missions/{mission['id']}/runs"
    for index in range(3):
        result = client.post(path, headers=owner, json={"trigger_key": f"manual-{index}"})
        assert result.status_code == 201, result.text
    first = client.get(path + "?limit=2", headers=owner).json()
    second = client.get(path + "?limit=2&offset=2", headers=owner).json()
    assert len(first["runs"]) == 2 and first["has_more"] is True
    assert len(second["runs"]) == 1 and second["has_more"] is False
    assert {row["trigger_key"] for row in first["runs"] + second["runs"]} == {
        "manual-0", "manual-1", "manual-2",
    }
    _, other = _auth(client)
    assert client.get(path, headers=other).status_code == 404
    for query in ("limit=0", "limit=101", "offset=-1"):
        assert client.get(path + "?" + query, headers=owner).status_code == 422


def test_embedded_history_is_bounded_without_hiding_old_outstanding_run(client):
    username, owner = _auth(client)
    hub = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": hub["id"], "title": "Long history", "objective": "Review project",
        "success_criteria": [{"type": "run_verified"}],
    }).json()
    moment = datetime.now(timezone.utc)
    with SessionLocal() as db:
        for index in range(30):
            job_id = uuid4().hex
            db.add(WorkJob(id=job_id, username=username, project_id=hub["id"],
                           goal=f"Run {index}", status="pending" if index == 0 else "cancelled"))
            db.add(WorkMissionRun(id=f"history-{index:03}", mission_id=mission["id"],
                                 job_id=job_id, username=username, trigger_key=f"manual-{index}",
                                 created_at=moment + timedelta(seconds=index)))
        db.commit()
    snapshot = client.get(f"/work/missions/{mission['id']}", headers=owner).json()
    assert len(snapshot["runs"]) == 25
    assert snapshot["runs_has_more"] is True and snapshot["run_count"] == 30
    assert snapshot["outstanding_run_count"] == 1
    assert all(item["job"]["status"] == "cancelled" for item in snapshot["runs"])
    older = client.get(f"/work/missions/{mission['id']}/runs?offset=25", headers=owner).json()
    assert len(older["runs"]) == 5 and older["has_more"] is False
    assert older["runs"][-1]["job"]["status"] == "pending"
    assert all(item["job"]["mission_id"] == mission["id"] for item in older["runs"])
    cancelled = client.post(f"/work/missions/{mission['id']}/state", headers=owner,
                            json={"status": "cancelled"})
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["outstanding_run_count"] == 0
    older = client.get(f"/work/missions/{mission['id']}/runs?offset=25", headers=owner).json()
    assert all(item["job"]["status"] == "cancelled" for item in older["runs"])
