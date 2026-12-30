"""Saker Care: when a site is down, one tap ("Fix it with Saker") starts a task that already knows the site, why it's
down, for how long and where to look first, and asks before any live change. One fix at a time; when it ends and the
site is still down, the card says so and offers another try; when the site comes back, the alert credits the fix."""
from __future__ import annotations

from test_guardians import PAGES, site  # noqa: F401 - the local test site fixture
from test_media_editing import FakeModel
from test_saker_care import _setup

from app.database import SessionLocal
from app.models import Notification
from app.services import agent_loop, care


def _down_site(client, site):  # noqa: F811
    headers, project = _setup(client)
    guardian = client.post(f"/work/care/projects/{project['id']}/guardians", headers=headers, json={
        "kind": "website", "assets": [{"url": site + "/", "label": "Shop"}]}).json()
    PAGES["down"] = True
    with SessionLocal() as db:
        now = care._now() + care.timedelta(hours=2)
        care.uptime_due(db, now)
        care.uptime_due(db, now + care.timedelta(minutes=care.CONFIRM_AFTER_MINUTES))
    return headers, project, guardian


def _uptime(client, headers):
    return client.get("/work/care/overview", headers=headers).json()["guardians"][0]["uptime"][0]


def test_fix_it_starts_one_task_that_knows_why_the_site_is_down(client, site, monkeypatch):  # noqa: F811
    headers, project, guardian = _down_site(client, site)
    before = _uptime(client, headers)
    assert before["up"] is False and before["fix"] is None
    with SessionLocal() as db:
        alert = db.query(Notification).filter(Notification.kind == "care_alert", Notification.title == "Shop is down").one()
        assert "Fix it with Saker" in alert.message

    r = client.post(f"/work/care/guardians/{guardian['id']}/fix", headers=headers, json={"url": site + "/"})
    assert r.status_code == 200, r.text
    assert r.json()["started"] is True
    job_id = r.json()["job_id"]
    job = client.get(f"/work/jobs/{job_id}", headers=headers).json()
    assert job["title"] == "Fix Shop"
    goal = job["goal"]
    assert site in goal and "app behind it isn't running" in goal          # what Care found
    assert "start-up logs" in goal                                        # where to look first for this cause
    assert "wait for their OK" in goal and "open the site again" in goal  # asks before live changes, checks after
    assert _uptime(client, headers)["fix"]["state"] == "working"

    # A second tap while it runs opens the same task instead of starting another.
    again = client.post(f"/work/care/guardians/{guardian['id']}/fix", headers=headers, json={"url": site + "/"})
    assert again.json() == {"job_id": job_id, "started": False}

    # It ends but the site is still down: the card says so and offers another try, which starts a new task.
    monkeypatch.setattr(agent_loop, "call_model", FakeModel([[{"type": "text", "text": "The host's plan ran out. Renew it in Billing."}]]))
    ran = client.post(f"/work/jobs/{job_id}/run", headers=headers).json()
    assert ran["status"] == "completed", ran.get("error")
    assert _uptime(client, headers)["fix"] == {"job_id": job_id, "state": "done", "started_at": _uptime(client, headers)["fix"]["started_at"]}
    retry = client.post(f"/work/care/guardians/{guardian['id']}/fix", headers=headers, json={"url": site + "/"}).json()
    assert retry["started"] is True and retry["job_id"] != job_id

    # Back up: the alert credits Saker's fix, and the fix is cleared from the site.
    PAGES["down"] = False
    with SessionLocal() as db:
        care.uptime_due(db, care._now() + care.timedelta(hours=5))
        back = db.query(Notification).filter(Notification.title == "Shop is back up").one()
        assert back.message.endswith("after Saker's fix.")
    after = _uptime(client, headers)
    assert after["up"] is True and after["fix"] is None


def test_fix_it_only_for_your_own_down_sites(client, site):  # noqa: F811
    headers, project, guardian = _down_site(client, site)
    gid = guardian["id"]
    assert client.post(f"/work/care/guardians/{gid}/fix", headers=headers, json={"url": "https://other.example/"}).status_code == 404
    stranger, _ = _setup(client)
    assert client.post(f"/work/care/guardians/{gid}/fix", headers=stranger, json={"url": site + "/"}).status_code == 404
    assert client.post(f"/work/care/guardians/{gid}/fix", headers=headers, json={"url": ""}).status_code == 422
    PAGES["down"] = False
    with SessionLocal() as db:
        care.uptime_due(db, care._now() + care.timedelta(hours=5))
    up = client.post(f"/work/care/guardians/{gid}/fix", headers=headers, json={"url": site + "/"})
    assert up.status_code == 409 and "answering now" in up.json()["detail"]


def test_fix_it_waits_when_the_usage_limit_is_reached(client, site, monkeypatch):  # noqa: F811
    from app.services import work_usage

    headers, project, guardian = _down_site(client, site)

    def limit_reached(db, username, *a, **kw):
        raise work_usage.LimitReached("You've used this week's Saker time. It resets on Monday.")

    monkeypatch.setattr(work_usage, "require_task_available", limit_reached)
    from app.enterprise.billing import service as billing
    monkeypatch.setattr(billing, "require_feature", limit_reached)
    r = client.post(f"/work/care/guardians/{guardian['id']}/fix", headers=headers, json={"url": site + "/"})
    assert r.status_code == 429 and "resets on Monday" in r.json()["detail"]
    assert _uptime(client, headers)["fix"] is None


def test_each_cause_has_a_first_place_to_look():
    assert set(care._FIRST_LOOK) == set(care._CAUSES)
