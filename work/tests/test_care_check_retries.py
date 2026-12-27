"""Saker Care: a look for ideas that breaks off isn't lost. A failed one is tried again 1 and then 4 hours later
(not a whole week later), ideas it already found are still announced, and after three failed tries the person hears
about it and it waits for its usual day. When the usage limit stops one halfway, it picks up again once the limit resets.
The Care page shows which of these happened and when it runs again."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from test_media_editing import FakeModel, _tool
from test_saker_care import _setup

from app.services import agent_loop, care


def _utc(value):
    return value if value is None or value.tzinfo else value.replace(tzinfo=timezone.utc)


@pytest.fixture
def plan(client):
    from app.database import SessionLocal
    from app.models import CarePlan

    headers, project = _setup(client)
    saved = client.put(f"/work/care/projects/{project['id']}", headers=headers, json={
        "enabled": True, "about": "A local bakery website with online orders", "goals": "More online orders",
        "cadence": "weekly"})
    assert saved.status_code == 200, saved.text
    with SessionLocal() as db:
        plan_id = db.query(CarePlan).filter(CarePlan.project_id == project["id"]).one().id
    return {"headers": headers, "project": project, "id": plan_id}


def _broken_model(*_a, **_k):
    raise RuntimeError("Anthropic is overloaded")


def _start(plan_id):
    from app.database import SessionLocal
    from app.models import CarePlan

    with SessionLocal() as db:
        job = care.start_run(db, db.get(CarePlan, plan_id))
        return job.id, dict(job.plan_json or {})


def _plan(plan_id):
    from app.database import SessionLocal
    from app.models import CarePlan

    with SessionLocal() as db:
        row = db.get(CarePlan, plan_id)
        db.expunge(row)
        return row


def _last_run(client, plan):
    return client.get(f"/work/care/projects/{plan['project']['id']}", headers=plan["headers"]).json()["last_run"]


def _notes(client, plan, kind):
    return [n for n in client.get("/notifications", headers=plan["headers"]).json()["notifications"] if n.get("kind") == kind]


def test_a_failed_look_for_ideas_is_tried_again_soon_then_you_hear(client, monkeypatch, plan):
    monkeypatch.setattr(agent_loop, "call_model", _broken_model)
    first, flags = _start(plan["id"])
    assert "care_retry" not in flags
    usual = _utc(_plan(plan["id"]).next_run_at)  # a week from now
    agent_loop._run_safely(first)

    assert client.get(f"/work/jobs/{first}", headers=plan["headers"]).json()["status"] == "failed"
    soon = _utc(_plan(plan["id"]).next_run_at) - datetime.now(timezone.utc)
    assert timedelta(minutes=55) < soon < timedelta(minutes=65)  # tried again in an hour, not next week
    run = _last_run(client, plan)
    assert run["state"] == "retrying" and run["job_id"] == first and run["next_at"]
    assert _notes(client, plan, "care_check_failed") == []  # a quiet retry: nothing to bother them with yet

    second, flags = _start(plan["id"])
    assert flags["care_retry"] == 1
    agent_loop._run_safely(second)
    soon = _utc(_plan(plan["id"]).next_run_at) - datetime.now(timezone.utc)
    assert timedelta(hours=3, minutes=55) < soon < timedelta(hours=4, minutes=5)

    third, flags = _start(plan["id"])
    assert flags["care_retry"] == 2
    agent_loop._run_safely(third)
    # Three tries: it waits for its usual day, and the person hears (it reaches their phone too).
    assert _utc(_plan(plan["id"]).next_run_at) - datetime.now(timezone.utc) > timedelta(days=6)
    assert _last_run(client, plan)["state"] == "gave_up"
    (note,) = _notes(client, plan, "care_check_failed")
    assert note["title"] == f"Saker Care couldn't finish for {plan['project']['name']}"
    assert note["message"].startswith("Saker tried 3 times and couldn't finish looking for ideas.")
    assert "tap Look for ideas" in note["message"]
    from app.services.phone_messages import IMPORTANT
    assert "care_check_failed" in IMPORTANT
    assert _utc(_plan(plan["id"]).next_run_at) >= usual - timedelta(minutes=5)

    # The next regular look starts afresh, with its own retries.
    _, flags = _start(plan["id"])
    assert "care_retry" not in flags


def test_ideas_found_before_it_broke_off_are_still_announced(client, monkeypatch, plan):
    from app.database import SessionLocal
    from app.models import CareIdea

    monkeypatch.setattr(agent_loop, "call_model", _broken_model)
    job_id, _ = _start(plan["id"])
    with SessionLocal() as db:
        db.add(CareIdea(id=uuid4().hex, plan_id=plan["id"], username=_plan(plan["id"]).username,
                        project_id=plan["project"]["id"], title="Clearer order button", source_job_id=job_id,
                        why="Shops that say what happens next on the button get more orders.", example="Order warm bread",
                        evidence_json=[], action="Change the button", impact="high", effort="small", safe=False, status="new"))
        db.commit()
    agent_loop._run_safely(job_id)
    (note,) = _notes(client, plan, "care_ideas")
    assert note["message"].startswith("1 idea waiting for your OK")


def test_the_usage_limit_pauses_it_and_it_picks_up_after_the_reset(client, monkeypatch, plan):
    from app.services import work_usage

    reset = datetime.now(timezone.utc) + timedelta(hours=2)
    monkeypatch.setattr(agent_loop, "call_model", FakeModel([[_tool("web_search", {"query": "bakery order buttons"}, "tu_1")]]))
    monkeypatch.setattr(work_usage, "report", lambda *a, **k: {
        "blocked": "session", "session": {"resets_at": reset.isoformat()}, "message": "You've reached your 5-hour limit."})
    job_id, _ = _start(plan["id"])
    agent_loop._run_safely(job_id)

    assert client.get(f"/work/jobs/{job_id}", headers=plan["headers"]).json()["status"] == "completed"
    again = _utc(_plan(plan["id"]).next_run_at)
    assert abs((again - (reset + timedelta(minutes=10))).total_seconds()) < 5  # right after the reset, not next week
    run = _last_run(client, plan)
    assert run["state"] == "limited" and run["job_id"] == job_id
    assert _notes(client, plan, "care_check_failed") == []


def test_only_the_latest_look_moves_the_schedule(client, plan):
    from app.database import SessionLocal
    from app.models import CarePlan, WorkJob

    old, _ = _start(plan["id"])
    _start(plan["id"])
    before = _plan(plan["id"]).next_run_at
    with SessionLocal() as db:
        care.after_check_ended(db, db.get(WorkJob, old), failed=True)
        db.commit()
        assert db.get(CarePlan, plan["id"]).next_run_at == before


def test_a_finished_look_shows_no_note(client, monkeypatch, plan):
    monkeypatch.setattr(agent_loop, "call_model", FakeModel([[{"type": "text", "text": "Nothing worth bringing this time."}]]))
    job_id, _ = _start(plan["id"])
    agent_loop._run_safely(job_id)
    assert _last_run(client, plan) is None
