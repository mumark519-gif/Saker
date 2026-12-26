"""Saker Care: after an approved idea's task ends, the Care page and the project's Care panel say how it went:
done just as approved, done with a difference (and what), or stopped. A difference comes with one tap to make it
match or keep it; a stop with one tap to try again. Desktop and phone, light and dark."""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from playwright.sync_api import expect, sync_playwright
from test_care_not_now import _api, _browser
from test_work_journey import stack  # noqa: F401 - fixture

SHOTS = Path(os.getenv("E2E_SHOTS", "")) if os.getenv("E2E_SHOTS") else None
DIFF = "the theme caps buttons at 32 characters, so it reads “Get a bread quote in 2 min”."


def _seed(live):
    from app.database import SessionLocal
    from app.models import CareIdea, CarePlan, WorkJob

    project = _api(live, "POST", "/projects", {"name": "Bakery site", "description": "Our bakery's website"})
    _api(live, "PUT", f"/work/care/projects/{project['id']}", {"about": "A local bakery website with online orders",
                                                                "goals": "More online orders"})
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        plan = db.query(CarePlan).filter(CarePlan.project_id == project["id"]).one()
        for title, done in [("Clearer order button", {"state": "matches"}),
                            ("Shorter checkout", {"state": "differs", "differs": DIFF}),
                            ("Add opening hours to Google", {"state": "failed"})]:
            job = WorkJob(id=uuid4().hex, username=plan.username, project_id=plan.project_id, goal=f"Do it: {title}",
                          title=title, status="completed" if done["state"] != "failed" else "failed")
            db.add(job)
            db.add(CareIdea(id=uuid4().hex, plan_id=plan.id, username=plan.username, project_id=plan.project_id,
                            title=title, why="Shops that say what happens next get more orders.",
                            example="**After:** Get a fresh-bread quote in 2 minutes",
                            evidence_json=[{"title": "Case study", "url": "https://example.com/study"}],
                            action=f"Do it: {title}", impact="medium", effort="small", safe=False, status="approved",
                            job_id=job.id, decided_at=now, result_json={"done": {**done, "at": now.isoformat()}}))
        db.commit()
    return project


@pytest.mark.parametrize(("viewport", "theme"), [({"width": 1280, "height": 900}, "dark"), ({"width": 390, "height": 844}, "light")],
                         ids=["desktop-dark", "mobile-light"])
def test_care_says_how_each_approved_idea_went(stack, viewport, theme):  # noqa: F811
    mobile = viewport["width"] < 820
    tag = f"{'mobile' if mobile else 'desktop'}-{theme}"
    project = _seed(stack)
    with sync_playwright() as runtime:
        browser = _browser(runtime)
        context = browser.new_context(viewport=viewport, **({"has_touch": True, "is_mobile": True} if mobile else {}))
        context.add_init_script(f"localStorage.setItem('falcon_token', {json.dumps(stack['token'])}); "
                                f"localStorage.setItem('saker_theme', {json.dumps(theme)});")
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(stack["url"] + "/#/care")

        done = page.get_by_role("region", name="What Saker did")
        expect(done.get_by_text("Done just as you approved it")).to_be_visible(timeout=15000)
        expect(done.get_by_text(f"Done with a difference: {DIFF}")).to_be_visible()
        expect(done.get_by_text("Saker stopped before it was done.")).to_be_visible()
        expect(done.get_by_role("button", name="Make it match: Shorter checkout")).to_be_visible()
        expect(done.get_by_role("button", name="Try again: Add opening hours to Google")).to_be_visible()
        if SHOTS:
            SHOTS.mkdir(parents=True, exist_ok=True)
            done.scroll_into_view_if_needed()
            page.screenshot(path=str(SHOTS / f"care-done-{tag}.png"), full_page=True)

        # The project's own Care panel shows the same lines under its earlier ideas.
        page.goto(stack["url"] + "/#/projects")
        page.get_by_text(project["name"]).first.click()
        page.get_by_role("button", name="Show earlier ideas and results (3)").click()
        expect(page.get_by_text("Done just as you approved it")).to_be_visible()
        expect(page.get_by_text(f"Done with a difference: {DIFF}")).to_be_visible()
        expect(page.get_by_role("button", name="Make it match: Shorter checkout")).to_be_visible()
        if SHOTS:
            page.get_by_text("Done just as you approved it").scroll_into_view_if_needed()
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOTS / f"care-done-panel-{tag}.png"), full_page=True)

        # Keeping the difference settles it: no more buttons, and the line says it was kept.
        page.get_by_role("button", name="Keep it as it is: Shorter checkout").click()
        expect(page.get_by_text(f"Done with a difference you kept: {DIFF}")).to_be_visible()
        expect(page.get_by_role("button", name="Make it match: Shorter checkout")).to_have_count(0)

        # Trying again starts the same approved change as a new task and opens it.
        page.get_by_role("button", name="Try again: Add opening hours to Google").click()
        page.wait_for_url(re.compile(r"#/run/[0-9a-f]{32}$"), timeout=15000)
        assert not errors, errors
        browser.close()
