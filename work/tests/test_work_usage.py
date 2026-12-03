"""Only verified work counts against the monthly task allowance."""
from auth_support import _auth
from test_work_core import _project, _verified_plan

from app.database import SessionLocal
from app.models import WorkJob
from app.services import work_core, work_usage

GOAL = "Prepare a verified project summary."


def _start(client, headers, project_id):
    return client.post("/work/jobs", headers=headers, json={"project_id": project_id, "goal": GOAL})


def test_verified_tasks_count_and_failed_ones_do_not(client, monkeypatch):
    monkeypatch.setattr(work_core.planner, "create", _verified_plan)
    username, headers = _auth(client)
    project = _project(client, headers)
    proven = _start(client, headers, project["id"]).json()
    client.post(f"/work/jobs/{proven['id']}/run", headers=headers)
    failed = _start(client, headers, project["id"]).json()
    with SessionLocal() as db:
        db.get(WorkJob, failed["id"]).status = "failed"
        db.commit()
    usage = client.get("/work/usage", headers=headers).json()
    assert usage["plan"] == "pro" and usage["allowance"] == work_usage.TASK_ALLOWANCE["pro"]
    assert usage["verified"] == 1 and usage["not_charged"] == 1 and usage["in_progress"] == 0
    assert usage["used"] == 1
    assert usage["remaining"] == usage["allowance"] - 1
    assert usage["task_cap"]["max_total_cost_usd"] > 0 and usage["resets_at"]


def test_task_creation_stops_at_the_allowance_with_a_clear_message(client, monkeypatch):
    _, headers = _auth(client)
    project = _project(client, headers)
    monkeypatch.setitem(work_usage.TASK_ALLOWANCE, "pro", 1)
    assert _start(client, headers, project["id"]).status_code == 201  # holds the one slot while running
    blocked = _start(client, headers, project["id"])
    assert blocked.status_code == 402
    assert "verified tasks" in blocked.json()["detail"] and "not counted" in blocked.json()["detail"]


def test_fair_use_cap_limits_endless_unverified_tasks(client, monkeypatch):
    username, headers = _auth(client)
    project = _project(client, headers)
    monkeypatch.setitem(work_usage.TASK_ALLOWANCE, "pro", 2)
    for _ in range(4):
        job = _start(client, headers, project["id"]).json()
        with SessionLocal() as db:
            db.get(WorkJob, job["id"]).status = "failed"
            db.commit()
    response = _start(client, headers, project["id"])
    assert response.status_code == 402 and "support" in response.json()["detail"]


def test_big_tasks_count_by_what_they_used():
    job = WorkJob()
    for cost, units in ((0, 1), (0.05, 1), (0.15, 1), (0.16, 2), (0.45, 3), (0.75, 5), (3.0, 5)):
        job.consumed_json = {"total_cost_usd": cost}
        assert work_usage.task_units(job) == units, cost
    job.consumed_json = None
    assert work_usage.task_units(job) == 1
