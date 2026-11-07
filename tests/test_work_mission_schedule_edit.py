from billing_support import paid_auth as _auth
from test_work_core import _project, _verified_plan

from app.services import work_core


def test_schedule_edit_requires_pause_revision_and_explicit_resume(client):
    _, owner = _auth(client)
    project = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Routine", "objective": "Review owned data",
        "success_criteria": [{"type": "run_verified"}], "schedule_cron": "0 9 * * *",
        "max_scheduled_runs": 3,
    }).json()
    path = f"/work/missions/{mission['id']}"
    body = {"schedule_cron": "0 10 * * *", "max_scheduled_runs": 4,
            "expected_updated_at": mission["updated_at"]}
    assert client.put(f"{path}/schedule", headers=owner, json=body).status_code == 409
    paused = client.post(f"{path}/state", headers=owner, json={"status": "paused"}).json()
    assert client.put(f"{path}/schedule", headers=owner, json=body).status_code == 409
    body["expected_updated_at"] = paused["updated_at"]
    bad = client.put(f"{path}/schedule", headers=owner, json={**body, "schedule_cron": "bad"})
    assert bad.status_code == 422
    assert client.get(path, headers=owner).json()["schedule_cron"] == "0 9 * * *"
    _, other = _auth(client)
    assert client.put(f"{path}/schedule", headers=other, json=body).status_code == 404
    edited = client.put(f"{path}/schedule", headers=owner, json=body)
    assert edited.status_code == 200, edited.text
    edited = edited.json()
    assert edited["status"] == "paused" and edited["next_run_at"] is None
    assert edited["schedule_cron"] == "0 10 * * *" and edited["max_scheduled_runs"] == 4
    assert client.put(f"{path}/schedule", headers=owner, json=body).status_code == 409
    resumed = client.post(f"{path}/state", headers=owner, json={"status": "active"}).json()
    assert resumed["next_run_at"] and resumed["status"] == "active" and resumed["runs"] == []
    paused = client.post(f"{path}/state", headers=owner, json={"status": "paused"}).json()
    clear = client.put(f"{path}/schedule", headers=owner, json={
        "schedule_cron": None, "max_scheduled_runs": None, "expected_updated_at": paused["updated_at"],
    }).json()
    assert clear["schedule_cron"] is None and clear["max_scheduled_runs"] is None
    cancelled = client.post(f"{path}/state", headers=owner, json={"status": "cancelled"}).json()
    assert client.put(f"{path}/schedule", headers=owner, json={**body, "expected_updated_at": cancelled["updated_at"]}).status_code == 409


def test_schedule_edit_preserves_cumulative_runs_and_other_policies(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    project = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": project["id"], "title": "Capped Routine", "objective": "Review owned data",
        "success_criteria": [{"type": "run_verified"}], "schedule_cron": "0 9 * * *", "max_scheduled_runs": 3,
    }).json()
    path = f"/work/missions/{mission['id']}"
    job = client.post(f"{path}/runs", headers=owner, json={"trigger_key": "schedule:recorded"}).json()
    paused = client.post(f"{path}/state", headers=owner, json={"status": "paused"}).json()
    body = {"schedule_cron": "0 11 * * *", "max_scheduled_runs": 1, "expected_updated_at": paused["updated_at"]}
    assert client.put(f"{path}/schedule", headers=owner, json=body).status_code == 422
    before = client.get(path, headers=owner).json()
    edited = client.put(f"{path}/schedule", headers=owner, json={**body, "max_scheduled_runs": 2}).json()
    assert edited["runs"][0]["job"]["id"] == job["id"]
    assert edited["budget"] == before["budget"]
    assert edited["success_criteria"] == before["success_criteria"]
    assert edited["status"] == "paused" and edited["max_scheduled_runs"] == 2
