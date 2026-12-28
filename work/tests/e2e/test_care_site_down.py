"""Saker Care: when a site it looks after is down, the Care page says why in plain words and what to do about it.
Desktop and phone, dark and light."""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright
from test_care_not_now import _api, _browser
from test_work_journey import stack  # noqa: F401 - fixture

SHOTS = Path(os.getenv("E2E_SHOTS", "")) if os.getenv("E2E_SHOTS") else None


def _seed(live):
    from sqlalchemy.orm.attributes import flag_modified

    from app.database import SessionLocal
    from app.models import CarePlan
    from app.services import care

    project = _api(live, "POST", "/projects", {"name": "Bakery site", "description": "Our bakery's website"})
    guardian = _api(live, "POST", f"/work/care/projects/{project['id']}/guardians", {
        "kind": "website", "assets": [{"url": "https://bakery-shop.example/", "label": "Bakery shop"},
                                      {"url": "https://bakery-shop.example/order", "label": "Online orders"}]})
    now = datetime.now(timezone.utc)
    why, todo = care._CAUSES["gateway"]
    with SessionLocal() as db:
        plan = db.get(CarePlan, guardian["id"])
        assets = [dict(a) for a in plan.assets_json]
        assets[0].update({"up": False, "down_since": (now - timedelta(minutes=25)).isoformat(), "pinged_at": now.isoformat(),
                          "cause": "gateway", "why": why, "todo": todo})
        assets[1].update({"up": True, "ms": 420, "pinged_at": now.isoformat()})
        plan.assets_json = assets
        flag_modified(plan, "assets_json")
        db.commit()
    return why, todo


@pytest.mark.parametrize(("viewport", "theme"), [({"width": 1280, "height": 900}, "dark"), ({"width": 390, "height": 844}, "light")],
                         ids=["desktop-dark", "mobile-light"])
def test_care_page_says_why_a_site_is_down(stack, viewport, theme):  # noqa: F811
    mobile = viewport["width"] < 820
    why, todo = _seed(stack)
    with sync_playwright() as runtime:
        browser = _browser(runtime)
        context = browser.new_context(viewport=viewport, **({"has_touch": True, "is_mobile": True} if mobile else {}))
        context.add_init_script(f"localStorage.setItem('falcon_token', {json.dumps(stack['token'])}); "
                                f"localStorage.setItem('saker_theme', {json.dumps(theme)});")
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(stack["url"] + "/#/care")

        note = page.get_by_role("status").filter(has_text=why[1:])
        expect(note.first).to_be_visible(timeout=15000)
        expect(note.first).to_contain_text("What to do: " + todo)
        expect(page.get_by_label("Down").first).to_be_visible()
        box = note.first.bounding_box()
        assert box and box["x"] >= 0 and box["x"] + box["width"] <= viewport["width"] + 1  # nothing cut off on a phone
        if SHOTS:
            SHOTS.mkdir(parents=True, exist_ok=True)
            note.first.scroll_into_view_if_needed()
            page.screenshot(path=str(SHOTS / f"care-site-down-{'mobile' if mobile else 'desktop'}-{theme}.png"))
        assert not errors, errors
        browser.close()
