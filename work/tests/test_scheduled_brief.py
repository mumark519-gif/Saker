"""Scheduled tasks (the morning brief, week ahead...) tell the person when they finish, with the start of the answer."""
from __future__ import annotations

from auth_support import _auth
from test_agent_loop import FakeModel, _project, _text

from app.database import SessionLocal
from app.models import Notification
from app.services import agent_loop


def test_a_scheduled_run_finishing_notifies_with_the_brief(client, monkeypatch):
    _, headers = _auth(client)
    project = _project(client, headers)
    made = client.post("/work/missions", headers=headers, json={
        "project_id": project["id"], "title": "Morning brief", "objective": "Write my morning brief.",
        "success_criteria": ["Saker finishes the task"], "engine": "agent", "schedule_cron": "0 8 * * *",
        "max_scheduled_runs": 100, "time_zone": "Asia/Karachi"})
    assert made.status_code == 201, made.text
    run = client.post(f"/work/missions/{made.json()['id']}/runs", headers=headers, json={"trigger_key": "manual:1"})
    assert run.status_code == 201, run.text
    monkeypatch.setattr(agent_loop, "call_model", FakeModel([[_text("Today: 10:00 call with Ali. Needs your reply: the landlord (draft ready).")]]))
    done = client.post(f"/work/jobs/{run.json()['id']}/run", headers=headers).json()
    assert done["status"] == "completed", done.get("error")
    with SessionLocal() as db:
        notes = db.query(Notification).filter(Notification.kind == "scheduled_done", Notification.work_job_id == done["id"]).all()
    assert len(notes) == 1 and notes[0].title == "Morning brief" and notes[0].message.startswith("Today: 10:00 call with Ali.")

    # A task the person started themselves doesn't send this (they're watching it).
    monkeypatch.setattr(agent_loop, "call_model", FakeModel([[_text("Hi")]]))
    job = client.post("/work/jobs", headers=headers, json={"project_id": project["id"], "goal": "Say hi", "engine": "agent"}).json()
    client.post(f"/work/jobs/{job['id']}/run", headers=headers)
    with SessionLocal() as db:
        assert db.query(Notification).filter(Notification.kind == "scheduled_done", Notification.work_job_id == job["id"]).count() == 0
