"""Saker Care: when a look for ideas breaks off, the Care page and the project's Care panel say so, with when Saker
tries again and a link to what happened. Desktop and phone, dark and light."""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from playwright.sync_api import expect, sync_playwright
from test_care_not_now import _api, _browser
from test_work_journey import stack  # noqa: F401 - fixture

SHOTS = Path(os.getenv("E2E_SHOTS", "")) if os.getenv("E2E_SHOTS") else None


def _seed(live, state):
    from app.database import SessionLocal
    from app.models import CarePlan, WorkJob

    project = _api(live, "POST", "/projects", {"name": "Bakery site", "description": "Our bakery's website"})
    _api(live, "PUT", f"/work/care/projects/{project['id']}", {"enabled": True, "about": "A local bakery website with online orders",
                                                                "goals": "More online orders"})
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        plan = db.query(CarePlan).filter(CarePlan.project_id == project["id"]).one()
        flags = {"care_plan_id": plan.id, **({"care_retry": 2, "care_gave_up": True} if state == "gave_up" else {})}
        job = WorkJob(id=uuid4().hex, username=plan.username, project_id=plan.project_id, goal="Saker Care check",
                      title="Saker Care · Bakery site", kind="agent", status="failed", plan_json=flags, completed_at=now)
        db.add(job)
        plan.last_job_id, plan.last_run_at = job.id, now
        plan.next_run_at = now + (timedelta(hours=1) if state == "retrying" else timedelta(days=7))
        db.commit()
        return project, job.id


@pytest.mark.parametrize(("viewport", "theme", "state"),
                         [({"width": 1280, "height": 900}, "dark", "retrying"), ({"width": 390, "height": 844}, "light", "gave_up")],
                         ids=["desktop-dark-retrying", "mobile-light-gave-up"])
def test_care_says_when_a_look_for_ideas_broke_off(stack, viewport, theme, state):  # noqa: F811
    mobile = viewport["width"] < 820
    tag = f"{'mobile' if mobile else 'desktop'}-{theme}"
    project, job_id = _seed(stack, state)
    # An hour from now can fall after midnight, so the next try may be "tomorrow at".
    line = (re.compile(r"The last look for ideas didn't finish\. Saker tries again (at|tomorrow at) ") if state == "retrying"
            else re.compile(r"Looking for ideas didn't finish after a few tries\. Saker looks again on "))
    with sync_playwright() as runtime:
        browser = _browser(runtime)
        context = browser.new_context(viewport=viewport, **({"has_touch": True, "is_mobile": True} if mobile else {}))
        context.add_init_script(f"localStorage.setItem('falcon_token', {json.dumps(stack['token'])}); "
                                f"localStorage.setItem('saker_theme', {json.dumps(theme)});")
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(stack["url"] + "/#/care")

        note = page.get_by_role("status").filter(has_text=line)
        expect(note).to_be_visible(timeout=15000)
        link = note.get_by_role("link", name="See what happened")
        expect(link).to_have_attribute("href", f"#/run/{job_id}")
        box = note.bounding_box()
        assert box and box["x"] >= 0 and box["x"] + box["width"] <= viewport["width"] + 1  # nothing cut off on a phone
        if SHOTS:
            SHOTS.mkdir(parents=True, exist_ok=True)
            note.scroll_into_view_if_needed()
            page.screenshot(path=str(SHOTS / f"care-run-note-{tag}.png"))

        # The project's own Care panel says the same, next to Look for ideas.
        page.goto(stack["url"] + "/#/projects")
        page.get_by_text("Our bakery's website").first.click()  # the card (the sidebar also lists the check)
        panel_note = page.get_by_role("status").filter(has_text=line)
        expect(panel_note).to_be_visible(timeout=15000)
        expect(page.get_by_role("button", name="Look for ideas")).to_be_visible()
        if SHOTS:
            panel_note.scroll_into_view_if_needed()
            page.screenshot(path=str(SHOTS / f"care-run-note-panel-{tag}.png"))

        # The link opens the check itself.
        panel_note.get_by_role("link", name="See what happened").click()
        expect(page).to_have_url(re.compile(f"#/run/{job_id}$"))
        assert not errors, errors
        browser.close()
