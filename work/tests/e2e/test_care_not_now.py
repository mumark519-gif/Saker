"""Saker Care: "Not now" asks why in one tap, on the Care page and in a project, and "Maybe later" ideas can be done
any time from the project's earlier ideas. Runs the built frontend against the real API."""
from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path
from uuid import uuid4

import pytest
from playwright.sync_api import expect, sync_playwright
from test_work_journey import stack  # noqa: F401 - fixture

SHOTS = Path(os.getenv("E2E_SHOTS", "")) if os.getenv("E2E_SHOTS") else None


def _api(stack, method, path, body=None):  # noqa: F811
    request = urllib.request.Request(stack["url"] + "/api/v1" + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None)
    request.add_header("Authorization", f"Bearer {stack['token']}")
    request.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read() or b"null")


def _seed(stack):  # noqa: F811
    """A project with Care on and two ideas waiting, as if a check had just brought them."""
    from app.database import SessionLocal
    from app.models import CareIdea, CarePlan

    project = _api(stack, "POST", "/projects", {"name": "Bakery site", "description": "Our bakery's website"})
    _api(stack, "PUT", f"/work/care/projects/{project['id']}", {"about": "A local bakery website with online orders",
                                                                "goals": "More online orders"})
    with SessionLocal() as db:
        plan = db.query(CarePlan).filter(CarePlan.project_id == project["id"]).one()
        for title, why in [("Add a loyalty card page", "Regulars who collect stamps order 20% more often."),
                           ("Start a weekly email newsletter", "Bakeries that email their specials see more repeat orders.")]:
            db.add(CareIdea(id=uuid4().hex, plan_id=plan.id, username=plan.username, project_id=plan.project_id, title=title,
                            why=why, example="**Before:** no page\n**After:** a page with a 10-stamp card",
                            evidence_json=[{"title": "Case study", "url": "https://example.com/study"}],
                            action=f"Do it: {title}", impact="medium", effort="small", safe=False, status="new"))
        db.commit()
    return project


def _browser(runtime):
    local_chrome = os.getenv("E2E_CHROME_PATH")
    if not local_chrome and not Path(runtime.chromium.executable_path).is_file():
        pytest.skip("BLOCKED BY EXTERNAL DEPENDENCY: install Playwright Chromium")
    return runtime.chromium.launch(**({"executable_path": local_chrome, "args": ["--no-sandbox"]} if local_chrome else {}))


@pytest.mark.parametrize("viewport", [{"width": 1280, "height": 900}, {"width": 390, "height": 844}], ids=["desktop", "mobile"])
def test_not_now_asks_why_in_one_tap(stack, viewport):  # noqa: F811
    from app.database import SessionLocal
    from app.models import CareIdea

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

        # The Care page: "Not now" opens the reasons; keyboard works; "Maybe later" takes the idea off the list.
        not_now = page.get_by_role("button", name="Not now: Add a loyalty card page")
        expect(not_now).to_be_visible(timeout=15000)
        not_now.click()
        menu = page.get_by_role("menu", name="Why not now?")
        expect(menu).to_be_visible()
        expect(menu.get_by_role("menuitem")).to_have_count(4)
        if SHOTS:
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOTS / f"care-not-now-{tag}.png"))
        box = menu.bounding_box()
        assert box and box["x"] >= 0 and box["x"] + box["width"] <= viewport["width"], f"menu off screen: {box}"
        page.keyboard.press("Escape")
        expect(menu).to_have_count(0)
        not_now.click()
        menu.get_by_role("menuitem", name="Maybe later").click()
        expect(page.get_by_role("button", name="Not now: Add a loyalty card page")).to_have_count(0, timeout=5000)

        # In the project: the other idea, "Too much work"; then the earlier ideas show why, and "Do it now".
        page.goto(stack["url"] + "/#/projects")
        page.get_by_text("Bakery site").first.click()
        other = page.get_by_role("button", name="Not now: Start a weekly email newsletter")
        expect(other).to_be_visible(timeout=15000)
        other.click()
        page.get_by_role("menu", name="Why not now?").get_by_role("menuitem", name="Too much work").click()
        expect(other).to_have_count(0, timeout=5000)
        page.get_by_role("button", name="Show earlier ideas and results (2)").click()
        expect(page.get_by_text("Maybe later", exact=True).first).to_be_visible()
        expect(page.get_by_text("Too much work", exact=True)).to_be_visible()
        expect(page.get_by_role("button", name="Do it now")).to_have_count(2)
        if SHOTS:
            page.get_by_role("button", name="Do it now").first.scroll_into_view_if_needed()
            page.screenshot(path=str(SHOTS / f"care-earlier-{tag}.png"))

        with SessionLocal() as db:
            rows = {i.title: i for i in db.query(CareIdea).filter(CareIdea.project_id == project["id"]).all()}
            assert rows["Add a loyalty card page"].status == "later"
            assert rows["Start a weekly email newsletter"].status == "dismissed"
            assert rows["Start a weekly email newsletter"].note == "Too much work"
        assert not errors, errors
        browser.close()
