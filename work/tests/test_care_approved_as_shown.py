"""Saker Care: what you approve is what gets done. The example you saw (or your own edit of it) goes to the task
word for word, the task checks the live result against it, and your edits teach the next check your voice."""
from __future__ import annotations

from uuid import uuid4

from test_saker_care import _setup

DRAFT = "**Before:** Contact us\n**After:** Get a fresh-bread quote in 2 minutes"
THEIRS = "**After:** Order warm bread for tomorrow morning, no account needed"


def _seed(client, *, safe=False, auto=False):
    from app.database import SessionLocal
    from app.models import CareIdea, CarePlan

    headers, project = _setup(client)
    client.put(f"/work/care/projects/{project['id']}", headers=headers, json={
        "about": "A local bakery website with online orders", "goals": "More online orders", "auto_apply": auto})
    with SessionLocal() as db:
        plan = db.query(CarePlan).filter(CarePlan.project_id == project["id"]).one()
        idea = CareIdea(id=uuid4().hex, plan_id=plan.id, username=plan.username, project_id=plan.project_id,
                        title="Clearer order button", why="Shops that say what happens next on the button get more orders.",
                        example=DRAFT, evidence_json=[{"title": "Study", "url": "https://example.com/study"}],
                        action="Change the home page order button text", impact="high", effort="small", safe=safe,
                        status="new")
        db.add(idea)
        db.commit()
        return headers, project, idea.id, plan.id


def _goal(client, headers, job_id):
    return client.get(f"/work/jobs/{job_id}", headers=headers).json()["goal"]


def test_the_approved_example_goes_to_the_task_word_for_word(client):
    headers, _, idea_id, _ = _seed(client)
    done = client.post(f"/work/care/ideas/{idea_id}/approve", headers=headers)
    assert done.status_code == 200, done.text
    goal = _goal(client, headers, done.json()["job_id"])
    assert goal.startswith("Change the home page order button text")
    assert f"<approved>\n{DRAFT}\n</approved>" in goal and "what the person saw and approved" in goal
    assert "Don't rewrite, shorten or restyle it" in goal
    assert "compare it with what was approved" in goal and "Matches what you approved." in goal
    assert done.json()["note"] is None


def test_your_edit_is_what_gets_done_and_teaches_the_next_check(client):
    from app.database import SessionLocal
    from app.models import CarePlan, Project
    from app.services import care

    headers, project, idea_id, plan_id = _seed(client)
    done = client.post(f"/work/care/ideas/{idea_id}/approve", headers=headers,
                       json={"example": f"  {THEIRS}  ", "note": "Keep our green button"})
    assert done.status_code == 200, done.text
    idea = done.json()
    assert idea["example"] == THEIRS and idea["status"] == "approved"
    assert idea["note"] == f"{care.EDITED_NOTE} Keep our green button"
    goal = _goal(client, headers, idea["job_id"])
    assert f"<approved>\n{THEIRS}\n</approved>" in goal and "the person's own edited version" in goal
    assert "fresh-bread quote" not in goal and "Keep our green button" in goal

    with SessionLocal() as db:
        brief = care._research_goal(db, db.get(CarePlan, plan_id), db.get(Project, project["id"]))
    assert "They rewrote your drafts before approving them" in brief and "Order warm bread for tomorrow morning" in brief
    assert "they rewrote your example before approving it" in brief and "You edited" not in brief


def test_an_unchanged_or_empty_edit(client):
    headers, _, idea_id, _ = _seed(client)
    empty = client.post(f"/work/care/ideas/{idea_id}/approve", headers=headers, json={"example": "   "})
    assert empty.status_code == 422 and "can't be empty" in empty.json()["detail"]
    too_long = client.post(f"/work/care/ideas/{idea_id}/approve", headers=headers, json={"example": "x" * 8001})
    assert too_long.status_code == 422
    same = client.post(f"/work/care/ideas/{idea_id}/approve", headers=headers, json={"example": DRAFT + "\n"})
    assert same.status_code == 200 and same.json()["note"] is None  # the same text isn't an edit


def test_ideas_done_automatically_also_follow_the_example(client, monkeypatch):
    from app.database import SessionLocal
    from app.models import CarePlan, WorkJob
    from app.services import agent_loop, care

    headers, project = _setup(client)
    client.put(f"/work/care/projects/{project['id']}", headers=headers, json={
        "about": "A local bakery website with online orders", "auto_apply": True})
    with SessionLocal() as db:
        plan = db.query(CarePlan).filter(CarePlan.project_id == project["id"]).one()
        check = agent_loop.create(db, plan.username, plan.project_id, "Care check", persist=False)
        check.plan_json = {**check.plan_json, "care_plan_id": plan.id}
        monkeypatch.setattr(care, "_checked_evidence", lambda job, plan, items: [{"title": "Study", "url": "https://example.com/s"}])
        monkeypatch.setattr(care, "_usage_left", lambda db, username: True)
        idea = care.propose(db, check, {"title": "Clearer order button", "why": "Shops that say what happens next get more orders.",
                                        "example": DRAFT, "action": "Change the button text", "safe": True,
                                        "evidence": [{"url": "https://example.com/s"}]})
        assert idea.status == "auto"
        task = db.get(WorkJob, idea.job_id) or next(o for o in db.new if isinstance(o, WorkJob) and o.id == idea.job_id)
        assert f"<approved>\n{DRAFT}\n</approved>" in task.goal
