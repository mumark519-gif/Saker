"""Guardians: several per project, real checks of real sites, alerts, and measured results of applied ideas."""
from __future__ import annotations

import http.server
import threading

import pytest
from test_saker_care import _setup

from app.database import SessionLocal
from app.models import CareIdea, Notification, WorkJob
from app.services import care, guardian_checks

PAGES = {"state": "bad", "down": False}
BAD = b"""<html><head></head><body><h1>Rise</h1><h1>Bakery</h1><img src=a.png><img src=b.png alt="Bread">
<a href="/menu">Menu</a><a href="/gone">Old page</a></body></html>"""
GOOD = b"""<html><head><title>Rise Bakery, Lahore</title><meta name=description content="Fresh bread every morning.">
<meta name=viewport content="width=device-width"></head><body><h1>Rise Bakery</h1><img src=a.png alt="Our sourdough">
<a href="/menu">Menu</a></body></html>"""


class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_HEAD(self):
        self.do_GET(body=False)

    def do_GET(self, body=True):
        if PAGES["down"]:
            self.send_response(503)
            self.end_headers()
            return
        if self.path == "/gone":
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        if body:
            self.wfile.write(GOOD if PAGES["state"] == "good" else BAD if self.path == "/" else b"<html><title>Menu</title></html>")


@pytest.fixture()
def site(monkeypatch):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    # The test site lives on this machine; real Guardians only ever reach public addresses.
    monkeypatch.setattr(guardian_checks, "_safe_url", lambda url: url if url.startswith(base) else (_ for _ in ()).throw(
        guardian_checks.HTTPException(422, "Private or reserved network targets are not allowed")))
    PAGES.update(state="bad", down=False)
    yield base
    server.shutdown()


def test_checks_find_real_problems(site):
    result = guardian_checks.check_site(site + "/")
    assert result["up"] and result["status"] == 200 and result["h1"] == 2 and result["images_without_alt"] == 1
    assert result["broken_links"] == [site + "/gone"]
    text = " ".join(result["issues"])
    assert "no page title" in text and "no meta description" in text and "2 main headings" in text and "broken link" in text
    assert guardian_checks.check_site("http://10.0.0.5/admin")["up"] is False  # never internal addresses


def test_guardians_look_after_sites_alert_and_measure_results(client, site):
    headers, project = _setup(client)
    pid = project["id"]
    made = client.post(f"/work/care/projects/{pid}/guardians", headers=headers, json={
        "kind": "website", "assets": [{"url": site + "/", "label": "Shop"}]})
    assert made.status_code == 201, made.text
    guardian = made.json()
    assert guardian["name"] == "Website care" and guardian["last_check"]["sites"][0]["broken_links"]
    growth = client.post(f"/work/care/projects/{pid}/guardians", headers=headers, json={
        "kind": "growth", "about": "A bakery in Lahore that wants more online orders"}).json()
    listed = client.get(f"/work/care/projects/{pid}/guardians", headers=headers).json()["guardians"]
    assert [g["name"] for g in listed] == ["Website care", "Growth care"]
    assert client.post(f"/work/care/guardians/{growth['id']}/check", headers=headers).status_code == 409

    # The site goes down: one alert, right away.
    PAGES["down"] = True
    assert client.post(f"/work/care/guardians/{guardian['id']}/check", headers=headers).json()["last_check"]["sites"][0]["up"] is False
    client.post(f"/work/care/guardians/{guardian['id']}/check", headers=headers)
    with SessionLocal() as db:
        alerts = db.query(Notification).filter(Notification.kind == "care_alert").all()
        assert len(alerts) == 1 and "is down" in alerts[0].message
    PAGES["down"] = False
    client.post(f"/work/care/guardians/{guardian['id']}/check", headers=headers)

    # An idea is approved, its task finishes, the site is better: the next check proves it.
    with SessionLocal() as db:
        idea = CareIdea(id="i" * 32, plan_id=guardian["id"], username=db.get(care.CarePlan, guardian["id"]).username,
                        project_id=pid, title="Fix titles, alt text and the broken link", action="Fix them", status="new",
                        evidence_json=[], created_at=care._now())
        db.add(idea)
        db.commit()
    approved = client.post(f"/work/care/ideas/{'i' * 32}/approve", headers=headers)
    assert approved.status_code == 200, approved.text
    with SessionLocal() as db:
        job = db.get(WorkJob, approved.json()["job_id"])
        job.status = "completed"
        db.commit()
    PAGES["state"] = "good"
    client.post(f"/work/care/guardians/{guardian['id']}/check", headers=headers)
    idea = next(i for i in client.get(f"/work/care/ideas?project_id={pid}", headers=headers).json() if i["id"] == "i" * 32)
    assert idea["result"]["verdict"] == "Better on every measure that changed."
    assert any(c["what"] == "broken links" and c["before"] == 1 and c["after"] == 0 for c in idea["result"]["changes"])

    # Pause, and only the owner can see or change it.
    assert client.patch(f"/work/care/guardians/{guardian['id']}", headers=headers, json={"enabled": False}).json()["enabled"] is False
    stranger, _ = _setup(client)
    assert client.get(f"/work/care/projects/{pid}/guardians", headers=stranger).status_code == 404
    assert client.delete(f"/work/care/guardians/{guardian['id']}", headers=stranger).status_code == 404
    assert client.delete(f"/work/care/guardians/{guardian['id']}", headers=headers).status_code == 204


def test_daily_checks_run_from_the_scheduler_without_using_ai(client, site, monkeypatch):
    from app.services import agent_loop

    monkeypatch.setattr(agent_loop, "call_model", lambda **kw: (_ for _ in ()).throw(AssertionError("no AI for checks")))
    headers, project = _setup(client)
    guardian = client.post(f"/work/care/projects/{project['id']}/guardians", headers=headers, json={
        "kind": "website", "assets": [{"url": site + "/"}]}).json()
    with SessionLocal() as db:
        plan = db.get(care.CarePlan, guardian["id"])
        plan.last_check_at = care._now() - care.timedelta(days=2)
        plan.next_run_at = None  # research isn't due; only the check is
        db.commit()
        care.run_due(db)
        assert len(db.get(care.CarePlan, guardian["id"]).checks_json) == 2


def test_search_basics_and_certificates_are_checked(site, monkeypatch):
    monkeypatch.setattr(guardian_checks, "_exists", lambda url: not url.endswith("sitemap.xml"))
    text = " ".join(guardian_checks.check_site(site + "/")["issues"])
    assert "no sitemap.xml" in text and "robots.txt" not in text
    monkeypatch.setattr(guardian_checks, "certificate_days_left", lambda url: 5)
    monkeypatch.setattr(guardian_checks, "_get", lambda url, **kw: (_Resp(), "https://shop.example/", 120.0))
    secure = " ".join(guardian_checks.check_site("https://shop.example/")["issues"])
    assert "certificate expires in 5 days" in secure


class _Resp:
    status_code = 200
    headers = {"content-type": "text/plain"}

    def close(self):
        pass

    def iter_content(self, size):
        yield b"ok"


def test_saker_sets_up_a_guardian_from_chat(client, site, monkeypatch):
    from billing_support import grant_paid_code
    from test_media_editing import _tool

    from app.services import agent_loop

    headers, project = _setup(client)
    grant_paid_code(client, headers)
    turns = [[_tool("start_guardian", {"name": "Maison Noir website", "kind": "website", "urls": [site + "/"],
                                       "about": "A luxury perfume shop's website", "cadence": "weekly"}, "g1")],
             [{"type": "text", "text": "Saker Care is looking after your website now."}]]
    seen = []

    def model(**kw):
        seen.append(kw)
        blocks = turns.pop(0)
        for b in blocks:
            if b["type"] == "text":
                kw["on_text"](b["text"])
        return {"content": blocks, "stop_reason": "end_turn", "input_tokens": 10, "output_tokens": 10}

    monkeypatch.setattr(agent_loop, "call_model", model)
    job = client.post("/work/jobs", headers=headers, json={"project_id": project["id"], "goal": "Keep taking care of my perfume website",
                                                         "engine": "agent"}).json()
    done = client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()
    assert done["status"] == "completed", done.get("error")
    assert "start_guardian" in [t["name"] for t in seen[0]["tools"]]
    told = str(seen[1]["messages"][-1])
    assert 'Saker Care "Maison Noir website" is on' in told and "First check of" in told
    listed = client.get(f"/work/care/projects/{project['id']}/guardians", headers=headers).json()["guardians"]
    assert [g["name"] for g in listed] == ["Maison Noir website"] and listed[0]["last_check"]


def test_a_weekly_report_arrives(client, site):
    from datetime import timedelta

    headers, project = _setup(client)
    made = client.post(f"/work/care/projects/{project['id']}/guardians", headers=headers,
                       json={"kind": "website", "assets": [{"url": site + "/"}]}).json()
    with SessionLocal() as db:
        plan = db.get(care.CarePlan, made["id"])
        plan.created_at = care._now() - timedelta(days=8)
        db.commit()
    client.post(f"/work/care/guardians/{made['id']}/check", headers=headers)
    client.post(f"/work/care/guardians/{made['id']}/check", headers=headers)  # only one report a week
    with SessionLocal() as db:
        reports = db.query(Notification).filter(Notification.kind == "care_report").all()
        assert len(reports) == 1 and "up now" in reports[0].message and "Still worth fixing" in reports[0].message


RIVAL = {"page": b"<html><title>Crumb Co</title><body><h1>Crumb Co</h1><h2>Plans</h2><p>Basic $9/month, Pro $19/month</p></body></html>"}


class Rival(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(RIVAL["page"])


def test_competitors_are_watched_and_changes_reported_by_email(client, site, monkeypatch):
    from app.models import User
    from app.services import security_service

    rival_server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Rival)
    threading.Thread(target=rival_server.serve_forever, daemon=True).start()
    rival = f"http://127.0.0.1:{rival_server.server_address[1]}/"
    monkeypatch.setattr(guardian_checks, "_safe_url", lambda url: url)
    sent = []
    monkeypatch.setattr(security_service, "send_email", lambda to, subject, body, html=None: sent.append((to, subject, body)) or True)
    try:
        headers, project = _setup(client)
        with SessionLocal() as db:
            for user in db.query(User).all():
                user.email, user.email_verified = user.email or f"{user.username}@example.com", 1
            db.commit()
        made = client.post(f"/work/care/projects/{project['id']}/guardians", headers=headers, json={
            "kind": "website", "assets": [{"url": site + "/"}, {"url": rival, "label": "Crumb Co", "role": "competitor"}]})
        assert made.status_code == 201, made.text
        guardian = made.json()
        first = guardian["last_check"]["competitors"][0]
        assert first["prices"] == ["$9/month", "$19/month"] and first["changes"] == []
        assert [s["url"] for s in guardian["last_check"]["sites"]] == [site + "/"]  # competitors aren't "fixed"

        RIVAL["page"] = (b"<html><title>Crumb Co</title><body><h1>Crumb Co</h1><h2>Plans</h2><h2>Free delivery</h2>"
                         b"<p>Basic $7/month, Pro $19/month</p></body></html>")
        checked = client.post(f"/work/care/guardians/{guardian['id']}/check", headers=headers).json()
        changes = checked["last_check"]["competitors"][0]["changes"]
        assert any("$7/month" in c and "$9/month" in c for c in changes) and any("Free delivery" in c for c in changes)
        assert checked["competitor_moves"][-1]["who"] == "Crumb Co"
        with SessionLocal() as db:
            notes = db.query(Notification).filter(Notification.kind == "care_competitor").all()
            assert len(notes) == 1 and "Crumb Co" in notes[0].title
            plan = db.get(care.CarePlan, guardian["id"])
            goal = care._research_goal(db, plan, db.get(care.Project, plan.project_id))
            assert "Crumb Co" in goal and "$7/month" in goal and rival not in goal.split("Sites and pages it looks after:")[1].split("\n")[0]
        assert any("Crumb Co" in subject for _, subject, _ in sent)

        client.post(f"/work/care/guardians/{guardian['id']}/check", headers=headers)  # nothing new: no second alert
        with SessionLocal() as db:
            assert db.query(Notification).filter(Notification.kind == "care_competitor").count() == 1
    finally:
        RIVAL["page"] = b"<html><title>Crumb Co</title><body><h1>Crumb Co</h1><h2>Plans</h2><p>Basic $9/month, Pro $19/month</p></body></html>"
        rival_server.shutdown()


def _idea_for(client, headers, guardian_id, pid, letter):
    with SessionLocal() as db:
        db.add(CareIdea(id=letter * 32, plan_id=guardian_id, username=db.get(care.CarePlan, guardian_id).username,
                        project_id=pid, title=f"Change {letter}", action="Rewrite the home page", status="new",
                        evidence_json=[], created_at=care._now()))
        db.commit()
    approved = client.post(f"/work/care/ideas/{letter * 32}/approve", headers=headers)
    assert approved.status_code == 200, approved.text
    with SessionLocal() as db:
        db.get(WorkJob, approved.json()["job_id"]).status = "completed"
        db.commit()
    return approved.json()["job_id"]


def test_a_change_that_makes_things_worse_is_undone_and_briefed(client, site):
    from datetime import datetime, timezone

    PAGES["state"] = "good"
    headers, project = _setup(client)
    pid = project["id"]
    guardian = client.post(f"/work/care/projects/{pid}/guardians", headers=headers, json={
        "kind": "website", "assets": [{"url": site + "/", "label": "Shop"}]}).json()

    # One change was applied automatically, one the person approved. Both measured on a good site.
    _idea_for(client, headers, guardian["id"], pid, "a")
    _idea_for(client, headers, guardian["id"], pid, "b")
    with SessionLocal() as db:
        db.get(CareIdea, "a" * 32).status = "auto"
        db.commit()

    # The site gets worse after them.
    PAGES["state"] = "bad"
    client.post(f"/work/care/guardians/{guardian['id']}/check", headers=headers)
    ideas = {i["id"]: i for i in client.get(f"/work/care/ideas?project_id={pid}", headers=headers).json()}
    auto, manual = ideas["a" * 32], ideas["b" * 32]
    # Done automatically: undone automatically, with a task that reverses exactly that change.
    assert auto["status"] == "rolled_back" and auto["result"]["undo_job_id"]
    with SessionLocal() as db:
        undo_job = db.get(WorkJob, auto["result"]["undo_job_id"])
        assert undo_job.title.startswith("Undo") and "Rewrite the home page" in undo_job.goal
        kinds = [n.kind for n in db.query(Notification).filter(Notification.kind == "care_regressed").all()]
        assert len(kinds) == 2
    # Approved by the person: they decide, with one tap.
    assert manual["status"] == "approved" and "undo_job_id" not in manual["result"]
    undone = client.post(f"/work/care/ideas/{'b' * 32}/undo", headers=headers)
    assert undone.status_code == 200, undone.text
    assert undone.json()["status"] == "undone" and undone.json()["job_id"]
    assert client.post(f"/work/care/ideas/{'b' * 32}/undo", headers=headers).status_code == 409
    stranger, _ = _setup(client)
    assert client.post(f"/work/care/ideas/{'a' * 32}/undo", headers=stranger).status_code == 404

    # The morning brief: once a day, only after 8:00 where the person is.
    with SessionLocal() as db:
        early = datetime(2026, 12, 11, 6, 0, tzinfo=timezone.utc)
        assert care.morning_briefs(db, early) == 0
        noon = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
        assert care.morning_briefs(db, noon) >= 1
        assert care.morning_briefs(db, noon) == 0
        mine = [n for n in db.query(Notification).filter(Notification.kind == "care_brief").all()
                if n.username == db.get(care.CarePlan, guardian["id"]).username]
        assert len(mine) == 1 and project["name"] in mine[0].message and "broken link" in mine[0].message


def test_hourly_uptime_tells_you_when_a_site_goes_down_and_comes_back(client, site, monkeypatch):
    from app.services import agent_loop

    monkeypatch.setattr(agent_loop, "call_model", lambda **kw: (_ for _ in ()).throw(AssertionError("no AI for uptime")))
    headers, project = _setup(client)
    guardian = client.post(f"/work/care/projects/{project['id']}/guardians", headers=headers, json={
        "kind": "website", "assets": [{"url": site + "/", "label": "Shop"}, {"url": site + "/menu", "label": "Rival", "role": "competitor"}]}).json()
    with SessionLocal() as db:
        now = care._now()
        assert care.uptime_due(db, now) == 1  # only your own site, not competitors
        assert care.uptime_due(db, now + care.timedelta(minutes=10)) == 0  # not again within the hour
        PAGES["down"] = True
        later = now + care.timedelta(hours=1)
        assert care.uptime_due(db, later) == 1
        alerts = db.query(Notification).filter(Notification.kind == "care_alert")
        assert alerts.count() == 0  # one failed look could be a blip: nobody is told yet
        assert care.uptime_due(db, later + care.timedelta(minutes=2)) == 0
        assert care.uptime_due(db, later + care.timedelta(minutes=care.CONFIRM_AFTER_MINUTES)) == 1
        down = alerts.order_by(Notification.created_at.desc()).first()
        assert down.title == "Shop is down"
        assert "app behind it isn't running" in down.message and "Restart or redeploy" in down.message
        asset = db.get(care.CarePlan, guardian["id"]).assets_json[0]
        assert asset["up"] is False and asset["down_since"] == later.isoformat() and "Restart" in asset["todo"]
        # While down, Saker looks every few minutes so "it's back" arrives quickly.
        back = later + care.timedelta(minutes=care.CONFIRM_AFTER_MINUTES + care.DOWN_EVERY_MINUTES)
        PAGES["down"] = False
        assert care.uptime_due(db, back) == 1
        titles = [n.title for n in alerts.order_by(Notification.created_at).all()]
        assert titles[-2:] == ["Shop is down", "Shop is back up"]
        asset = db.get(care.CarePlan, guardian["id"]).assets_json[0]
        assert asset["up"] is True and not {"down_since", "why", "todo", "suspect_since"} & set(asset)

    # The dashboard: what Care looks after across projects, up or down, and ideas waiting.
    view = client.get("/work/care/overview", headers=headers).json()
    assert view["summary"] == {"guardians": 1, "sites": 1, "down": 0, "waiting": 0, "renewals_due": 0}
    assert view["guardians"][0]["uptime"][0]["why"] is None
    assert view["guardians"][0]["project_name"] == project["name"] and view["guardians"][0]["uptime"][0]["label"] == "Shop"
    stranger, _ = _setup(client)
    assert client.get("/work/care/overview", headers=stranger).json()["guardians"] == []


def test_lighthouse_scores_and_vitals_become_plain_problems(monkeypatch):
    from fastapi import HTTPException

    from app.services import guardian_checks

    def only_public(url):
        if "169.254" in url:
            raise HTTPException(400, "Private address")
        return url

    monkeypatch.setattr(guardian_checks, "_safe_url", only_public)

    class Response:
        status_code = 200

        def json(self):
            return {"lighthouseResult": {
                "categories": {"performance": {"score": 0.41}, "accessibility": {"score": 0.72}, "best-practices": {"score": 0.9},
                               "seo": {"score": 0.95}},
                "audits": {"largest-contentful-paint": {"numericValue": 5300.4}, "cumulative-layout-shift": {"numericValue": 0.31},
                           "total-blocking-time": {"numericValue": 640}, "first-contentful-paint": {"numericValue": 2100},
                           "unused-javascript": {"title": "Reduce unused JavaScript", "details": {"type": "opportunity", "overallSavingsMs": 1800}},
                           "offscreen-images": {"title": "Defer offscreen images", "details": {"type": "opportunity", "overallSavingsMs": 400}}}}}

    asked = {}

    def get(url, params, timeout):
        asked["params"] = params
        return Response()

    scores = guardian_checks.lighthouse("https://example.com/", get=get)
    assert ("strategy", "mobile") in asked["params"] and ("category", "seo") in asked["params"]
    assert scores["performance"] == 41 and scores["accessibility"] == 72 and scores["seo"] == 95 and scores["lcp_ms"] == 5300.4
    assert scores["top_fixes"][0] == "Reduce unused JavaScript (saves about 1.8 s)"
    problems = " ".join(guardian_checks.lighthouse_issues(scores))
    assert "41/100 for speed" in problems and "5.3 s" in problems and "jumps around" in problems and "72/100 for accessibility" in problems
    assert "SEO" not in problems
    assert guardian_checks.lighthouse("http://169.254.169.254/", get=get) is None

    before = {"sites": [{"up": True, "lighthouse": {"performance": 41}}]}
    after = {"sites": [{"up": True, "lighthouse": {"performance": 78}}]}
    change = guardian_checks.compare(before, after)
    assert {"what": "Lighthouse speed points short of 100", "before": 59.0, "after": 22.0, "better": True} in change["changes"]


def test_an_automatic_change_that_finishes_fast_is_still_measured_and_undone(client, site):
    """The task of a safe idea can finish before the next daily check: its 'before' is taken when it starts."""
    PAGES["state"] = "good"
    headers, project = _setup(client)
    pid = project["id"]
    guardian = client.post(f"/work/care/projects/{pid}/guardians", headers=headers, json={
        "kind": "website", "assets": [{"url": site + "/", "label": "Shop"}]}).json()
    with SessionLocal() as db:
        idea = CareIdea(id="f" * 32, plan_id=guardian["id"], username=db.get(care.CarePlan, guardian["id"]).username,
                        project_id=pid, title="Tidy the home page", action="Rewrite the home page", status="new",
                        evidence_json=[], safe=True, created_at=care._now())
        db.add(idea)
        db.flush()
        job = care._apply(db, idea, note=None, status="auto")
        assert idea.baseline_json and idea.baseline_json["sites"][0]["up"]
        job.status = "completed"  # done before any new check ran
        db.commit()
    PAGES["state"] = "bad"
    client.post(f"/work/care/guardians/{guardian['id']}/check", headers=headers)
    ideas = {i["id"]: i for i in client.get(f"/work/care/ideas?project_id={pid}", headers=headers).json()}
    assert ideas["f" * 32]["status"] == "rolled_back" and ideas["f" * 32]["result"]["undo_job_id"]


def test_uptime_blip_is_never_reported_and_long_outages_get_one_reminder(client, site, monkeypatch):
    headers, project = _setup(client)
    guardian = client.post(f"/work/care/projects/{project['id']}/guardians", headers=headers, json={
        "kind": "website", "assets": [{"url": site + "/", "label": "Shop"}]}).json()
    alerts = lambda db: [n.title for n in db.query(Notification).filter(Notification.kind == "care_alert")  # noqa: E731
                         .order_by(Notification.created_at).all() if n.title.startswith("Shop")]
    with SessionLocal() as db:
        now = care._now()
        PAGES["down"] = True
        care.uptime_due(db, now)
        PAGES["down"] = False
        care.uptime_due(db, now + care.timedelta(minutes=care.CONFIRM_AFTER_MINUTES))
        asset = db.get(care.CarePlan, guardian["id"]).assets_json[0]
        assert alerts(db) == [] and asset["up"] is True and "suspect_since" not in asset

        PAGES["down"] = True
        start = now + care.timedelta(hours=2)
        care.uptime_due(db, start)
        care.uptime_due(db, start + care.timedelta(minutes=care.CONFIRM_AFTER_MINUTES))
        day = start + care.timedelta(hours=care.STILL_DOWN_HOURS, minutes=care.CONFIRM_AFTER_MINUTES)
        care.uptime_due(db, day)
        care.uptime_due(db, day + care.timedelta(hours=1))
        assert alerts(db) == ["Shop is down", "Shop is still down"]  # one reminder, not one an hour
    view = client.get("/work/care/overview", headers=headers).json()
    site_view = view["guardians"][0]["uptime"][0]
    assert view["summary"]["down"] == 1 and site_view["why"] and site_view["todo"]


def test_uptime_names_the_cause_in_plain_words(monkeypatch):
    import requests
    from fastapi import HTTPException

    from app.services import guardian_checks

    def fails(exc):
        monkeypatch.setattr(guardian_checks, "_get", lambda url, timeout=12: (_ for _ in ()).throw(exc))
        return care._ping("https://shop.example")

    assert fails(HTTPException(422, "The target host could not be resolved"))[2] == "dns"
    assert fails(requests.exceptions.Timeout())[2] == "timeout"
    assert fails(requests.exceptions.ConnectionError("Connection refused"))[2] == "refused"
    monkeypatch.setattr(guardian_checks, "certificate_days_left", lambda url: -3)
    assert fails(requests.exceptions.SSLError("certificate verify failed"))[2] == "expired"
    monkeypatch.setattr(guardian_checks, "certificate_days_left", lambda url: 40)
    assert fails(requests.exceptions.SSLError("hostname mismatch"))[2] == "certificate"
    assert care._diagnose_status(502) == "gateway" and care._diagnose_status(500) == "server"
    assert care._diagnose_status(404) == "gone" and care._diagnose_status(403) is None  # a bot wall is not "down"
    for why, todo in care._CAUSES.values():
        assert why and not why.endswith(".") and todo.endswith(".")
