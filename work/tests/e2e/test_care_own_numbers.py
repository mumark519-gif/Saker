"""Saker Care ideas backed by the person's own numbers (read from a connected app in the check) show that plainly
next to the pages Saker read, on the Care page and in the project. Runs the built frontend against the real API."""
from __future__ import annotations

import json
import os
from pathlib import Path
from uuid import uuid4

import pytest
from playwright.sync_api import expect, sync_playwright
from test_care_not_now import _api, _browser
from test_work_journey import stack  # noqa: F401 - fixture

SHOTS = Path(os.getenv("E2E_SHOTS", "")) if os.getenv("E2E_SHOTS") else None


def _seed(live):
    from app.database import SessionLocal
    from app.models import CareIdea, CarePlan

    project = _api(live, "POST", "/projects", {"name": "Bakery shop", "description": "Our bakery's online shop"})
    _api(live, "PUT", f"/work/care/projects/{project['id']}", {"about": "A bakery shop on Shopify with online orders",
                                                                "goals": "More online orders"})
    with SessionLocal() as db:
        plan = db.query(CarePlan).filter(CarePlan.project_id == project["id"]).one()
        db.add(CareIdea(id=uuid4().hex, plan_id=plan.id, username=plan.username, project_id=plan.project_id,
                        title="Bundle sourdough into a weekend box",
                        why="Sourdough is 38% of your sales but fell 12% this month, while weekend orders grew. "
                            "Bakeries that bundle a best-seller into a weekend box lift average order value.",
                        example="**Weekend box, $24:** a sourdough loaf, 4 croissants and a jar of jam",
                        evidence_json=[{"title": "Orders, last 30 days", "app": "shopify", "app_name": "Shopify"},
                                       {"title": "Bundling lifts order value", "url": "https://example.com/bundles"}],
                        action="Create the Weekend box product in Shopify as a draft", impact="high", effort="small",
                        safe=False, status="new"))
        db.commit()
    return project


@pytest.mark.parametrize("viewport", [{"width": 1280, "height": 900}, {"width": 390, "height": 844}], ids=["desktop", "mobile"])
def test_ideas_show_their_own_numbers_as_evidence(stack, viewport):  # noqa: F811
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

        page.goto(stack["url"] + "/#/projects")
        page.get_by_text(project["name"]).first.click()
        sources = page.get_by_role("list", name="Why it works")
        expect(sources).to_be_visible(timeout=15000)
        expect(sources).to_contain_text("Your Shopify: Orders, last 30 days")
        expect(sources.get_by_role("link", name="Bundling lifts order value")).to_be_visible()
        expect(sources.get_by_role("link")).to_have_count(1)  # their own numbers aren't a link to somewhere else
        if SHOTS:
            sources.scroll_into_view_if_needed()
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOTS / f"care-own-numbers-{tag}.png"))
        assert not errors, errors
        browser.close()
