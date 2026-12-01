"""Explicit paused/revision-scoped deadline policy changes preserve Work history."""
from billing_support import paid_auth as _auth
from test_work_core import _project, _verified_plan

from app.services import work_core


def test_deadline_change_requires_pause_revision_owner_and_explicit_resume(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    _, owner = _auth(client)
    hub = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": hub["id"], "title": "Governed deadline", "objective": "Inspect owned data",
        "success_criteria": [{"type": "run_verified"}], "deadline_at": "2030-01-02T09:00:00Z",
        "budget": {"max_tool_calls": 2},
    }).json()
    path = f"/work/missions/{mission['id']}"
    admitted = client.post(path + "/runs", headers=owner, json={"trigger_key": "before-edit"}).json()
    body = {"expected_updated_at": mission["updated_at"], "deadline_at": "2030-01-03T09:00:00+05:00"}
    assert client.put(path + "/schedule", headers=owner, json=body).status_code == 409
    paused = client.post(path + "/state", headers=owner, json={"status": "paused"}).json()
    assert client.put(path + "/schedule", headers=owner, json=body).status_code == 409
    body["expected_updated_at"] = paused["updated_at"]
    _, other = _auth(client)
    assert client.put(path + "/schedule", headers=other, json=body).status_code == 404
    for value in ["2030-01-02T09:00:00", "2000-01-01T00:00:00Z"]:
        assert client.put(path + "/schedule", headers=owner, json={**body, "deadline_at": value}).status_code == 422
    edited = client.put(path + "/schedule", headers=owner, json=body)
    assert edited.status_code == 200, edited.text
    current = edited.json()
    assert current["deadline_at"] == "2030-01-03T04:00:00+00:00" and current["status"] == "paused"
    assert current["next_run_at"] is None and current["budget"] == paused["budget"]
    assert current["runs"][0]["job"]["id"] == admitted["id"]
    assert client.put(path + "/schedule", headers=owner, json=body).status_code == 409
    legacy = client.put(path + "/schedule", headers=owner, json={"expected_updated_at": current["updated_at"]}).json()
    assert legacy["deadline_at"] == current["deadline_at"]
    cleared = client.put(path + "/schedule", headers=owner, json={
        "expected_updated_at": legacy["updated_at"], "deadline_at": None,
    }).json()
    assert cleared["deadline_at"] is None and cleared["status"] == "paused"
    resumed = client.post(path + "/state", headers=owner, json={"status": "active"}).json()
    assert resumed["status"] == "active" and resumed["run_count"] == 1


def test_deadline_revision_cannot_move_cutoff_before_new_scheduled_time(client):
    _, owner = _auth(client)
    hub = _project(client, owner)
    mission = client.post("/work/missions", headers=owner, json={
        "project_id": hub["id"], "title": "Deadline schedule", "objective": "Inspect data",
        "success_criteria": [{"type": "run_verified"}], "run_once_at": "2030-01-02T09:00:00Z",
        "deadline_at": "2030-01-03T09:00:00Z",
    }).json()
    path = f"/work/missions/{mission['id']}"
    paused = client.post(path + "/state", headers=owner, json={"status": "paused"}).json()
    rejected = client.put(path + "/schedule", headers=owner, json={
        "expected_updated_at": paused["updated_at"], "run_once_at": paused["run_once_at"],
        "deadline_at": "2030-01-02T09:00:00Z",
    })
    assert rejected.status_code == 422 and "precede" in rejected.text
    current = client.get(path, headers=owner).json()
    assert current["deadline_at"] == paused["deadline_at"] and current["updated_at"] == paused["updated_at"]
