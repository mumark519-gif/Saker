"""Saker Care: keeps researching for a project, brings ideas with examples, does them once approved."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from auth_support import _auth
from test_media_editing import FakeModel, _tool

from app.services import agent_loop


def _idea(title, safe, impact="high"):
    return {"title": title, "why": "Competitors that added this saw more sign-ups.",
            "example": "**Before:** Contact us\n**After:** Get a quote in 2 minutes",
            "evidence": [{"title": "Case study", "url": "https://example.com/study"}, {"url": "javascript:alert(1)"}],
            "action": f"Do it: {title}", "impact": impact, "effort": "small", "safe": safe}


STUDY = "https://example.com/study"


def _reading(monkeypatch):
    """Saker opens the study it cites (each idea's source must be a page it read in the check)."""
    monkeypatch.setattr(agent_loop, "read_page", lambda url: (url, "Case study", "Sign-ups rose 18% after… " * 20))
    return _tool("web_fetch", {"url": STUDY}, "read")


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
        [_reading(monkeypatch), _tool("propose_idea", _idea("Add online ordering button to the home page", safe=False), "a")],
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
        [_reading(monkeypatch), _tool("propose_idea", _idea("Rewrite product descriptions", safe=True), "a")],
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


def test_ideas_must_be_new_and_concrete(client, monkeypatch):
    """Saker brings fewer, better ideas: no reworded repeats, no vague advice without a real example."""
    headers, project = _setup(client)
    pid = project["id"]
    client.put(f"/work/care/projects/{pid}", headers=headers, json={"about": "A bakery website with online orders"})
    vague = {**_idea("Improve the website copy", safe=False), "example": "Make it better."}
    model = FakeModel([
        [_reading(monkeypatch), _tool("propose_idea", _idea("Add an online ordering button to the home page", safe=False), "a")],
        [_tool("propose_idea", _idea("Add online-ordering button on the homepage", safe=False), "b")],  # same idea
        [_tool("propose_idea", vague, "c")],  # no real example
        [_tool("propose_idea", _idea("Show opening hours in Google Business Profile", safe=False), "d")],
        [{"type": "text", "text": "Two ideas."}],
    ])
    monkeypatch.setattr(agent_loop, "call_model", model)
    job_id = client.post(f"/work/care/projects/{pid}/run", headers=headers).json()["job_id"]
    assert client.post(f"/work/jobs/{job_id}/run", headers=headers).json()["status"] == "completed"
    assert "already brought before" in str(model.calls[2]["messages"][-1])
    assert "waiting for their OK" in str(model.calls[2]["messages"][-1])
    assert "actual example" in str(model.calls[3]["messages"][-1])
    titles = {i["title"] for i in client.get(f"/work/care/ideas?project_id={pid}", headers=headers).json()}
    assert titles == {"Add an online ordering button to the home page", "Show opening hours in Google Business Profile"}


def test_safe_ideas_never_start_past_the_usage_limit(client, monkeypatch):
    from app.services import work_usage

    headers, project = _setup(client)
    pid = project["id"]
    client.put(f"/work/care/projects/{pid}", headers=headers, json={"about": "An online candle shop", "auto_apply": True})
    job_id = client.post(f"/work/care/projects/{pid}/run", headers=headers).json()["job_id"]

    calls = []

    def blocked(db, username):  # the run starts within the limit; its own work uses up the rest
        calls.append(username)
        if len(calls) > 1:
            raise work_usage.LimitReached("You've reached your usage limit for now.")

    model = FakeModel([
        [_reading(monkeypatch), _tool("propose_idea", _idea("Draft product descriptions for the new range", safe=True), "a")],
        [{"type": "text", "text": "One idea."}],
    ])
    monkeypatch.setattr(agent_loop, "call_model", model)
    monkeypatch.setattr(work_usage, "require_task_available", blocked)
    assert client.post(f"/work/jobs/{job_id}/run", headers=headers).json()["status"] == "completed"
    [idea] = client.get(f"/work/care/ideas?project_id={pid}", headers=headers).json()
    assert idea["status"] == "new" and idea["job_id"] is None and "usage limit" in idea["note"]
    items = client.get("/notifications", headers=headers).json()["notifications"]
    assert any("usage limit" in n["message"] for n in items if n["title"].startswith("Saker has ideas"))


def test_ideas_only_carry_sources_saker_opened(client, monkeypatch):
    """An idea's sources must be pages Saker read in the check, never links from memory or only a search snippet."""
    headers, project = _setup(client)
    pid = project["id"]
    client.put(f"/work/care/projects/{pid}", headers=headers, json={"about": "A bakery website with online orders"})
    made_up = {**_idea("Add a cake-builder page", safe=False), "evidence": [{"url": "https://made-up.example/report"}]}
    unsourced = {**_idea("Offer next-day pickup slots", safe=False), "evidence": []}
    monkeypatch.setattr(agent_loop, "search_web", lambda q, **o: [
        {"title": "Snippet only", "url": "https://snippet.example/post", "content": "Pickup slots…"}])
    from_snippet = {**_idea("Offer next-day pickup slots", safe=False), "evidence": [{"url": "https://snippet.example/post"}]}
    model = FakeModel([
        [_tool("propose_idea", made_up, "a")],  # never opened: refused
        [_tool("propose_idea", unsourced, "b")],  # no source: refused
        [_tool("web_search", {"query": "bakery pickup slots"}, "s"), _tool("propose_idea", from_snippet, "c")],  # snippet only
        [_reading(monkeypatch), _tool("propose_idea", {**made_up, "evidence": [{"url": "http://www.example.com/study/"}]}, "d")],
        [{"type": "text", "text": "One idea."}],
    ])
    monkeypatch.setattr(agent_loop, "call_model", model)
    job_id = client.post(f"/work/care/projects/{pid}/run", headers=headers).json()["job_id"]
    assert client.post(f"/work/jobs/{job_id}/run", headers=headers).json()["status"] == "completed"
    assert "didn't open these" in str(model.calls[1]["messages"][-1]) and "made-up.example" in str(model.calls[1]["messages"][-1])
    assert "1-3 sources you opened" in str(model.calls[2]["messages"][-1])
    assert "snippet.example" in str(model.calls[3]["messages"][-1])
    [idea] = client.get(f"/work/care/ideas?project_id={pid}", headers=headers).json()
    # The same page, spelled differently (http, www., trailing slash), counts as opened.
    assert idea["title"] == "Add a cake-builder page" and idea["evidence"][0]["url"] == "http://www.example.com/study/"


def _run_with(client, headers, pid, monkeypatch, steps):
    model = FakeModel(steps)
    monkeypatch.setattr(agent_loop, "call_model", model)
    job_id = client.post(f"/work/care/projects/{pid}/run", headers=headers).json()["job_id"]
    assert client.post(f"/work/jobs/{job_id}/run", headers=headers).json()["status"] == "completed"
    return model


def test_not_now_with_why_in_one_tap_teaches_the_next_check(client, monkeypatch):
    """"Not now" says why in one tap. "Maybe later" can come back in a month; the other answers steer later ideas."""
    from app.database import SessionLocal
    from app.models import CareIdea

    headers, project = _setup(client)
    pid = project["id"]
    client.put(f"/work/care/projects/{pid}", headers=headers, json={"about": "A bakery website with online orders"})
    _run_with(client, headers, pid, monkeypatch, [
        [_reading(monkeypatch), _tool("propose_idea", _idea("Add a loyalty card page", safe=False), "a")],
        [_tool("propose_idea", _idea("Start a weekly email newsletter", safe=False), "b")],
        [_tool("propose_idea", _idea("Rebuild the menu as a photo gallery", safe=False), "c")],
        [_tool("propose_idea", _idea("Show opening hours on Google", safe=False), "d")],
        [{"type": "text", "text": "Four ideas."}],
    ])
    ideas = {i["title"]: i for i in client.get(f"/work/care/ideas?project_id={pid}", headers=headers).json()}
    url = "/work/care/ideas/{}/dismiss"
    later = client.post(url.format(ideas["Add a loyalty card page"]["id"]), headers=headers, json={"why": "later"}).json()
    assert later["status"] == "later" and later["note"] == "Maybe later"
    much = client.post(url.format(ideas["Start a weekly email newsletter"]["id"]), headers=headers,
                       json={"why": "too_much", "note": "We're two people"}).json()
    assert much["status"] == "dismissed" and much["note"] == "Too much work: We're two people"
    client.post(url.format(ideas["Rebuild the menu as a photo gallery"]["id"]), headers=headers, json={"why": "too_much"})
    client.post(url.format(ideas["Show opening hours on Google"]["id"]), headers=headers, json={"why": "done_already"})
    bad = client.post(url.format(ideas["Add a loyalty card page"]["id"]), headers=headers, json={"why": "later"})
    assert bad.status_code == 409  # already answered
    unknown = client.post("/work/care/ideas/x/dismiss", headers=headers, json={"why": "whatever"})
    assert unknown.status_code == 422

    # The next check hears why: smaller ideas, check what they already have, and "later" isn't back yet.
    model = _run_with(client, headers, pid, monkeypatch, [
        [_reading(monkeypatch), _tool("propose_idea", _idea("Add a loyalty card page", safe=False), "e")],  # too soon
        [{"type": "text", "text": "Nothing new."}],
    ])
    goal = model.calls[0]["messages"][0]["content"]
    assert "too much work: prefer small, quick changes" in goal
    assert "had already done: check their site" in goal
    assert "maybe later on" in goal and "don't bring it again yet" in goal
    assert "they said maybe later" in str(model.calls[1]["messages"][-1])  # the repeat was refused

    # A month on, "maybe later" may come back, freshly researched, and can be done from the list any time.
    with SessionLocal() as db:
        row = db.get(CareIdea, later["id"])
        row.decided_at = datetime.now(timezone.utc) - timedelta(days=31)
        db.commit()
    model = _run_with(client, headers, pid, monkeypatch, [
        [_reading(monkeypatch), _tool("propose_idea", _idea("Add a loyalty card page", safe=False), "f")],
        [{"type": "text", "text": "One idea back."}],
    ])
    assert "bring it back only if it is still worth it" in model.calls[0]["messages"][0]["content"]
    titles = [i["title"] for i in client.get(f"/work/care/ideas?project_id={pid}&status=new", headers=headers).json()]
    assert titles == ["Add a loyalty card page"]
    done_now = client.post(f"/work/care/ideas/{later['id']}/approve", headers=headers)
    assert done_now.status_code == 200 and done_now.json()["job_id"]


SHOP = {"name": "shopify", "tools": [
    {"name": "list_orders", "description": "List orders", "read_only": True, "inputSchema": {"type": "object", "properties": {}}},
    {"name": "update_product", "description": "Change a product", "read_only": False, "inputSchema": {"type": "object", "properties": {}}},
]}


def test_care_reads_their_connected_apps_and_backs_ideas_with_their_own_numbers(client, monkeypatch):
    """A check reads the person's own data (read only) and can cite it; it never changes anything in an app."""
    from app.services import mcp_bridge

    calls = []
    monkeypatch.setattr(mcp_bridge, "enabled", lambda: True)
    monkeypatch.setattr(mcp_bridge, "servers", lambda db, user, **_: [SHOP])
    monkeypatch.setattr(mcp_bridge, "call", lambda db, user, server, tool, args, *, allow_write:
                        calls.append((server, tool, allow_write)) or {"result": {"content": [
                            {"type": "text", "text": "Last 30 days: 212 orders; sourdough 38% of sales, down 12%"}]}})
    headers, project = _setup(client)
    pid = project["id"]
    client.put(f"/work/care/projects/{pid}", headers=headers, json={"about": "A bakery shop on Shopify with online orders"})
    numbers = {**_idea("Bundle sourdough with a weekend box", safe=False),
               "evidence": [{"app": "shopify", "title": "Orders, last 30 days"}]}
    model = FakeModel([
        [_tool("propose_idea", numbers, "a")],  # cites Shopify before reading it: refused
        [_tool("app__shopify__list_orders", {}, "r"), _tool("propose_idea", numbers, "b")],
        [{"type": "text", "text": "One idea from your own sales."}],
    ])
    monkeypatch.setattr(agent_loop, "call_model", model)
    job_id = client.post(f"/work/care/projects/{pid}/run", headers=headers).json()["job_id"]
    assert client.post(f"/work/jobs/{job_id}/run", headers=headers).json()["status"] == "completed"

    brief = model.calls[0]["messages"][0]["content"]
    assert "Shopify (app id \"shopify\")" in brief and "read only" in brief
    offered = model.calls[0]["tools"]
    assert "app__shopify__list_orders" in offered and "app__shopify__update_product" not in offered  # look, never change
    assert "didn't read Shopify" in str(model.calls[1]["messages"][-1])
    assert calls == [("shopify", "list_orders", False)]
    [idea] = client.get(f"/work/care/ideas?project_id={pid}", headers=headers).json()
    assert idea["evidence"] == [{"title": "Orders, last 30 days", "app": "shopify", "app_name": "Shopify",
                                 "excerpt": "Last 30 days: 212 orders; sourdough 38% of sales, down 12%"}]


def test_a_site_care_measures_counts_as_read(client, monkeypatch):
    """The person's own sites, which Care measures every day, back an idea without re-opening them."""
    headers, project = _setup(client)
    pid = project["id"]
    client.put(f"/work/care/projects/{pid}", headers=headers, json={"about": "A bakery website with online orders"})
    from app.database import SessionLocal
    from app.models import CarePlan

    with SessionLocal() as db:
        plan = db.query(CarePlan).filter(CarePlan.project_id == pid).one()
        plan.assets_json = [{"url": "https://bakery.example", "kind": "site"}]
        db.commit()
    own = {**_idea("Show today's bakes on the home page", safe=False), "evidence": [{"title": "Your site", "url": "https://bakery.example"}]}
    _run_with(client, headers, pid, monkeypatch, [[_tool("propose_idea", own, "a")], [{"type": "text", "text": "One."}]])
    [idea] = client.get(f"/work/care/ideas?project_id={pid}", headers=headers).json()
    assert idea["evidence"][0]["url"] == "https://bakery.example"


def _done_idea(pid, *, status="approved", days_ago=8):
    """An idea backed by Shopify numbers whose task finished some days ago."""
    from app.database import SessionLocal
    from app.models import CareIdea, CarePlan, WorkJob

    with SessionLocal() as db:
        plan = db.query(CarePlan).filter(CarePlan.project_id == pid).one()
        job = db.query(WorkJob).filter(WorkJob.project_id == pid).first()
        idea = CareIdea(id=uuid4().hex, plan_id=plan.id, username=plan.username, project_id=pid,
                        title="Bundle sourdough into a weekend box", why="w" * 50, example="e" * 50,
                        evidence_json=[{"title": "Orders, last 30 days", "app": "shopify", "app_name": "Shopify",
                                        "excerpt": "Weekend orders: 41 a week"}],
                        action="Create the weekend box", impact="high", effort="small", safe=status == "auto",
                        status=status, job_id=job.id, created_at=datetime.now(timezone.utc) - timedelta(days=days_ago + 1))
        job.status, job.completed_at = "completed", datetime.now(timezone.utc) - timedelta(days=days_ago)
        db.add(idea)
        db.commit()
        return idea.id


def _shop(monkeypatch, calls):
    from app.services import mcp_bridge

    monkeypatch.setattr(mcp_bridge, "enabled", lambda: True)
    monkeypatch.setattr(mcp_bridge, "servers", lambda db, user, **_: [SHOP])
    monkeypatch.setattr(mcp_bridge, "call", lambda db, user, server, tool, args, *, allow_write:
                        calls.append(tool) or {"result": {"content": [{"type": "text", "text": "Weekend orders: 58 a week"}]}})


def _care_project(client, monkeypatch):
    headers, project = _setup(client)
    pid = project["id"]
    client.put(f"/work/care/projects/{pid}", headers=headers, json={"about": "A bakery shop on Shopify with online orders"})
    # a finished task in the project, standing in for the one that did the idea
    _run_with(client, headers, pid, monkeypatch, [[{"type": "text", "text": "Nothing new."}]])
    return headers, pid


def test_care_measures_done_ideas_with_the_same_app_numbers(client, monkeypatch):
    calls = []
    _shop(monkeypatch, calls)
    headers, pid = _care_project(client, monkeypatch)
    idea_id = _done_idea(pid)
    model = _run_with(client, headers, pid, monkeypatch, [
        [_tool("record_result", {"idea_id": idea_id, "outcome": "better", "changes": [
            {"what": "Weekend orders a week", "before": "41", "after": "58", "better": True}]}, "early")],  # not read yet
        [_tool("app__shopify__list_orders", {}, "r"), _tool("record_result", {"idea_id": idea_id, "outcome": "better", "changes": [
            {"what": "Weekend orders a week", "before": "41", "after": "58", "better": True}]}, "ok")],
        [{"type": "text", "text": "The weekend box worked."}],
    ])
    brief = model.calls[0]["messages"][0]["content"]
    assert f"idea id {idea_id}" in brief and "Weekend orders: 41 a week" in brief
    assert "record_result" in model.calls[0]["tools"]
    assert "Read the numbers in Shopify" in str(model.calls[1]["messages"][-1])
    idea = next(i for i in client.get(f"/work/care/ideas?project_id={pid}", headers=headers).json() if i["id"] == idea_id)
    assert idea["result"]["app"]["outcome"] == "better" and idea["result"]["app"]["app_name"] == "Shopify"
    assert idea["result"]["app"]["changes"] == [{"what": "Weekend orders a week", "before": "41", "after": "58", "better": True}]
    assert idea["status"] == "approved"
    # Measured once: the next check doesn't ask again.
    later = _run_with(client, headers, pid, monkeypatch, [[{"type": "text", "text": "Quiet."}]])
    assert "record_result" not in later.calls[0]["tools"]


def test_an_automatic_change_that_hurt_sales_is_undone(client, monkeypatch):
    calls = []
    _shop(monkeypatch, calls)
    headers, pid = _care_project(client, monkeypatch)
    idea_id = _done_idea(pid, status="auto")
    _run_with(client, headers, pid, monkeypatch, [
        [_tool("app__shopify__list_orders", {}, "r"), _tool("record_result", {"idea_id": idea_id, "outcome": "worse", "changes": [
            {"what": "Weekend orders a week", "before": "41", "after": "30", "better": False}]}, "w")],
        [{"type": "text", "text": "It hurt."}],
        [{"type": "text", "text": "Put it back."}],  # the undo task, if it runs here
    ])
    idea = next(i for i in client.get(f"/work/care/ideas?project_id={pid}", headers=headers).json() if i["id"] == idea_id)
    assert idea["status"] == "rolled_back" and idea["result"]["undo_job_id"]


def test_too_early_asks_again_and_fresh_ideas_wait_a_week(client, monkeypatch):
    calls = []
    _shop(monkeypatch, calls)
    headers, pid = _care_project(client, monkeypatch)
    fresh = _done_idea(pid, days_ago=2)
    model = _run_with(client, headers, pid, monkeypatch, [[{"type": "text", "text": "Quiet."}]])
    assert "record_result" not in model.calls[0]["tools"] and fresh not in model.calls[0]["messages"][0]["content"]
    due = _done_idea(pid, days_ago=9)
    _run_with(client, headers, pid, monkeypatch, [
        [_tool("app__shopify__list_orders", {}, "r"), _tool("record_result", {"idea_id": due, "outcome": "too_early"}, "t")],
        [{"type": "text", "text": "Too soon."}],
    ])
    again = _run_with(client, headers, pid, monkeypatch, [[{"type": "text", "text": "Quiet."}]])
    assert f"idea id {due}" in again.calls[0]["messages"][0]["content"]
