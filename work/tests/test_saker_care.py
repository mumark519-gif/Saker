"""Saker Care: keeps researching for a project, brings ideas with examples, does them once approved."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from auth_support import _auth
from test_media_editing import FakeModel, _tool

from app.services import agent_loop


def _idea(title, safe, impact="high"):
    return {"title": title, "why": "Competitors that added this saw more sign-ups.",
            "example": "**Before:** Contact us\n**After:** Get a quote in 2 minutes",
            "evidence": [{"title": "Case study", "url": "https://example.com/study"}, {"url": "javascript:alert(1)"}],
            "action": f"Do it: {title}", "impact": impact, "effort": "small", "safe": safe}


def _setup(client):
    from billing_support import grant_paid_code

    _, headers = _auth(client)
    grant_paid_code(client, headers)
    project = client.post("/projects", headers=headers, json={"name": "Bakery site", "description": ""}).json()
    return headers, project


def test_care_brings_ideas_and_does_them_once_approved(client, monkeypatch):
    headers, project = _setup(client)
    pid = project["id"]
    assert client.get(f"/work/care/projects/{pid}", headers=headers).json()["enabled"] is False
    short = client.put(f"/work/care/projects/{pid}", headers=headers, json={"about": "site"})
    assert short.status_code == 422
    plan = client.put(f"/work/care/projects/{pid}", headers=headers, json={
        "about": "A local bakery website (bakery.example) and its Instagram page", "goals": "More online orders",
        "cadence": "weekly", "auto_apply": True}).json()
    assert plan["enabled"] and plan["auto_apply"] and plan["next_run_at"]

    model = FakeModel([
        [_tool("propose_idea", _idea("Add online ordering button to the home page", safe=False), "a")],
        [_tool("propose_idea", _idea("Draft a month of Instagram captions", safe=True, impact="medium"), "b")],
        [_tool("propose_idea", _idea("Add online ordering button to the home page", safe=False), "c")],  # repeat refused
        [{"type": "text", "text": "Two ideas this week."}],
        [{"type": "text", "text": "Drafted 30 captions."}],  # the auto-started safe task, if it runs
    ])
    monkeypatch.setattr(agent_loop, "call_model", model)
    started = client.post(f"/work/care/projects/{pid}/run", headers=headers)
    assert started.status_code == 202, started.text
    job = client.post(f"/work/jobs/{started.json()['job_id']}/run", headers=headers).json()
    assert job["status"] == "completed", job.get("error")
    assert "propose_idea" in model.calls[0]["tools"] and "More online orders" in model.calls[0]["messages"][0]["content"]
    assert "already brought" in str(model.calls[3]["messages"][-1])

    ideas = client.get(f"/work/care/ideas?project_id={pid}", headers=headers).json()
    by_title = {i["title"]: i for i in ideas}
    assert len(ideas) == 2
    order = by_title["Add online ordering button to the home page"]
    captions = by_title["Draft a month of Instagram captions"]
    # Only real links are kept as evidence; the safe idea started on its own, the other waits.
    assert order["evidence"] == [{"title": "Case study", "url": "https://example.com/study"}]
    assert order["status"] == "new" and order["job_id"] is None
    assert captions["status"] == "auto" and captions["job_id"]

    items = client.get("/notifications", headers=headers).json()["notifications"]
    assert any("Saker has ideas for Bakery site" in n["title"] for n in items)

    approved = client.post(f"/work/care/ideas/{order['id']}/approve", headers=headers,
                           json={"note": "Use our green brand color"})
    assert approved.status_code == 200, approved.text
    task = client.get(f"/work/jobs/{approved.json()['job_id']}", headers=headers).json()
    assert "Do it: Add online ordering button" in task["goal"] and "green brand color" in task["goal"]
    again = client.post(f"/work/care/ideas/{order['id']}/approve", headers=headers)
    assert again.status_code == 409


def test_auto_apply_is_off_by_default_and_never_for_unsafe_ideas(client, monkeypatch):
    headers, project = _setup(client)
    pid = project["id"]
    client.put(f"/work/care/projects/{pid}", headers=headers, json={"about": "An online store selling candles"})
    model = FakeModel([
        [_tool("propose_idea", _idea("Rewrite product descriptions", safe=True), "a")],
        [{"type": "text", "text": "One idea."}],
    ])
    monkeypatch.setattr(agent_loop, "call_model", model)
    job_id = client.post(f"/work/care/projects/{pid}/run", headers=headers).json()["job_id"]
    client.post(f"/work/jobs/{job_id}/run", headers=headers)
    [idea] = client.get(f"/work/care/ideas?project_id={pid}", headers=headers).json()
    assert idea["status"] == "new" and idea["job_id"] is None  # waits for them even though it's safe
    dismissed = client.post(f"/work/care/ideas/{idea['id']}/dismiss", headers=headers, json={"note": "Not our tone"}).json()
    assert dismissed["status"] == "dismissed" and dismissed["note"] == "Not our tone"


def test_scheduler_starts_due_plans_and_others_cant_see_them(client, monkeypatch):
    from app.database import SessionLocal
    from app.models import CarePlan, WorkJob
    from app.services import care

    headers, project = _setup(client)
    pid = project["id"]
    client.put(f"/work/care/projects/{pid}", headers=headers, json={"about": "A YouTube cooking channel", "cadence": "daily"})
    _, stranger = _auth(client)
    assert client.get(f"/work/care/projects/{pid}", headers=stranger).status_code == 404
    with SessionLocal() as db:
        assert care.run_due(db, datetime.now(timezone.utc)) == 0  # not due yet (first run is a couple of minutes out)
        assert care.run_due(db, datetime.now(timezone.utc) + timedelta(minutes=5)) == 1
        plan = db.query(CarePlan).filter(CarePlan.project_id == pid).one()
        job = db.get(WorkJob, plan.last_job_id)
        assert job.title.startswith("Saker Care") and job.status == "pending"
        nxt = plan.next_run_at if plan.next_run_at.tzinfo else plan.next_run_at.replace(tzinfo=timezone.utc)
        assert nxt > datetime.now(timezone.utc) + timedelta(hours=23)


def test_the_app_reaches_care_through_v1_like_production(client):
    """The Work app calls /api/v1/...; nginx passes /v1/... to the API. Care must answer there."""
    headers, project = _setup(client)
    assert client.get(f"/v1/work/care/projects/{project['id']}", headers=headers).status_code == 200
    assert client.get("/v1/work/care/ideas", headers=headers).status_code == 200
    assert client.get(f"/v1/work/care/projects/{project['id']}/sign-ins", headers=headers).json() == {"sites": []}
