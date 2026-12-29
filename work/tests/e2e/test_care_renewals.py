"""Saker Care: under each site, when its domain and certificate run out; a close one asks for a renewal and says where.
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

    project = _api(live, "POST", "/projects", {"name": "Bakery site", "description": "Our bakery's website"})
    guardian = _api(live, "POST", f"/work/care/projects/{project['id']}/guardians", {
        "kind": "website", "assets": [{"url": "https://bakery-shop.example/", "label": "Bakery shop"},
                                      {"url": "https://orders.example/", "label": "Online orders"}]})
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        plan = db.get(CarePlan, guardian["id"])
        assets = [dict(a) for a in plan.assets_json]
        assets[0].update({"up": True, "ms": 380, "pinged_at": now.isoformat(), "renewals": {
            "checked_at": now.isoformat(), "certificate_days": 64,
            "domain": {"domain": "bakery-shop.example", "days": 6, "registrar": "Namecheap",
                       "expires": (now + timedelta(days=6, hours=2)).isoformat()}}})
        assets[1].update({"up": True, "ms": 410, "pinged_at": now.isoformat(), "renewals": {
            "checked_at": now.isoformat(), "certificate_days": 71,
            "domain": {"domain": "orders.example", "days": 300, "registrar": None,
                       "expires": (now + timedelta(days=300, hours=2)).isoformat()}}})
        plan.assets_json = assets
        flag_modified(plan, "assets_json")
        db.commit()


@pytest.mark.parametrize(("viewport", "theme"), [({"width": 1280, "height": 900}, "dark"), ({"width": 390, "height": 844}, "light")],
                         ids=["desktop-dark", "mobile-light"])
def test_care_page_shows_renewals_and_asks_for_a_close_one(stack, viewport, theme):  # noqa: F811
    mobile = viewport["width"] < 820
    _seed(stack)
    with sync_playwright() as runtime:
        browser = _browser(runtime)
        context = browser.new_context(viewport=viewport, **({"has_touch": True, "is_mobile": True} if mobile else {}))
        context.add_init_script(f"localStorage.setItem('falcon_token', {json.dumps(stack['token'])}); "
                                f"localStorage.setItem('saker_theme', {json.dumps(theme)});")
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(stack["url"] + "/#/care")

        ask = page.get_by_role("status").filter(has_text="bakery-shop.example expires in 6 days")
        expect(ask.first).to_be_visible(timeout=15000)
        expect(ask.first).to_contain_text("renew it at Namecheap and turn on auto-renew")
        expect(page.get_by_text("Certificate good for 64 days")).to_be_visible()
        expect(page.get_by_text("2 sites checked every hour · 1 renewal due")).to_be_visible()
        expect(page.get_by_text("orders.example registered until")).to_be_visible()
        box = ask.first.bounding_box()
        assert box and box["x"] >= 0 and box["x"] + box["width"] <= viewport["width"] + 1  # nothing cut off on a phone
        if SHOTS:
            SHOTS.mkdir(parents=True, exist_ok=True)
            ask.first.scroll_into_view_if_needed()
            page.screenshot(path=str(SHOTS / f"care-renewals-{'mobile' if mobile else 'desktop'}-{theme}.png"))
        assert not errors, errors
        browser.close()
