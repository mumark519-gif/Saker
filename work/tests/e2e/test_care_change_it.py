"""Saker Care: "Change it" lets you edit the exact draft Saker will use, and the task that does the idea gets your
version word for word. Runs the built frontend against the real API, on desktop and phone."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright
from test_care_not_now import _browser, _seed
from test_work_journey import stack  # noqa: F401 - fixture

SHOTS = Path(os.getenv("E2E_SHOTS", "")) if os.getenv("E2E_SHOTS") else None
THEIRS = "**After:** Collect 9 stamps and your 10th loaf is on us"


@pytest.mark.parametrize("viewport", [{"width": 1280, "height": 900}, {"width": 390, "height": 844}], ids=["desktop", "mobile"])
def test_change_the_draft_then_do_it(stack, viewport):  # noqa: F811
    from app.database import SessionLocal
    from app.models import CareIdea, WorkJob

    mobile = viewport["width"] < 820
    tag = "mobile" if mobile else "desktop"
    project = _seed(stack)
    with sync_playwright() as runtime:
        browser = _browser(runtime)
        context = browser.new_context(viewport=viewport, **({"has_touch": True, "is_mobile": True} if mobile else {}))
        context.add_init_script(f"localStorage.setItem('falcon_token', {json.dumps(stack['token'])}); localStorage.setItem('saker_theme', 'dark');")
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(stack["url"] + "/#/care")

        change = page.get_by_role("button", name="Change it: Add a loyalty card page")
        expect(change).to_be_visible(timeout=15000)
        change.click()
        draft = page.get_by_label("The version Saker will use")
        expect(draft).to_be_focused()
        expect(draft).to_have_value("**Before:** no page\n**After:** a page with a 10-stamp card")
        # Clearing the draft can't be approved; "Undo my edits" brings Saker's version back.
        draft.fill("")
        expect(page.get_by_role("button", name="Do it with my changes")).to_be_disabled()
        page.get_by_role("button", name="Undo my edits").click()
        expect(draft).to_have_value("**Before:** no page\n**After:** a page with a 10-stamp card")
        draft.fill(THEIRS)
        expect(page.get_by_text("· edited")).to_be_visible()
        page.get_by_label("Anything else to change?").fill("Use our cream and brown colors")
        if SHOTS:
            SHOTS.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(SHOTS / f"care-change-it-{tag}.png"), full_page=True)
        page.get_by_role("button", name="Do it with my changes").click()
        # Done: the idea leaves "Waiting for your OK" (its editor closes with it).
        expect(page.get_by_label("The version Saker will use")).to_have_count(0, timeout=15000)
        expect(page.get_by_role("button", name="Change it: Add a loyalty card page")).to_have_count(0)

        with SessionLocal() as db:
            idea = db.query(CareIdea).filter(CareIdea.project_id == project["id"], CareIdea.title == "Add a loyalty card page").one()
            assert idea.status == "approved" and idea.example == THEIRS
            goal = db.get(WorkJob, idea.job_id).goal
        assert f"<approved>\n{THEIRS}\n</approved>" in goal and "cream and brown" in goal and "10-stamp card" not in goal
        # The other idea is untouched and can still be changed or turned down.
        expect(page.get_by_role("button", name="Change it: Start a weekly email newsletter")).to_be_visible()
        assert not errors, errors
        browser.close()
