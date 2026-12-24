"""Every Saker Work screen opens on desktop and phone: no crash, no failed request, no error or placeholder text, no
sideways scrolling, and no control without a name. Settings only lists what this server has."""
from __future__ import annotations

import json
import re

import pytest
from playwright.sync_api import expect, sync_playwright
from test_care_not_now import _browser, _seed
from test_work_journey import stack  # noqa: F401 - fixture

SCREENS = ["", "today", "runs", "projects", "care", "automations", "artifacts", "scheduled", "files", "plan", "proof",
           *(f"customize/{t}" for t in ("connectors", "skills", "plugins", "servers")),
           *(f"settings/{s}" for s in ("general", "personalization", "memory", "appearance", "notifications", "security",
                                       "connections", "chrome", "computer", "billing", "usage", "privacy"))]
UNNAMED = """[...document.querySelectorAll('button,a[href],input:not([type=hidden]),select,textarea')].filter(e => e.offsetParent
  && !(e.innerText||'').trim() && !e.getAttribute('aria-label') && !e.getAttribute('aria-labelledby') && !e.title
  && !(e.labels && e.labels.length) && !e.placeholder).map(e => e.outerHTML.slice(0, 120))"""
PLACEHOLDER = re.compile(r"\bundefined\b|\bNaN\b|\[object Object\]|Invalid Date|coming soon|lorem ipsum", re.I)


@pytest.mark.parametrize("viewport", [{"width": 1280, "height": 900}, {"width": 390, "height": 844}], ids=["desktop", "mobile"])
def test_every_screen_opens_cleanly(stack, viewport):  # noqa: F811
    _seed(stack)
    mobile = viewport["width"] < 820
    problems: list[str] = []
    with sync_playwright() as runtime:
        browser = _browser(runtime)
        context = browser.new_context(viewport=viewport, **({"has_touch": True, "is_mobile": True} if mobile else {}))
        context.add_init_script(f"localStorage.setItem('falcon_token', {json.dumps(stack['token'])});")
        page = context.new_page()
        now = {"screen": "home"}
        page.on("pageerror", lambda e: problems.append(f"{now['screen']}: crashed: {e}"))
        page.on("response", lambda r: r.status >= 400 and problems.append(f"{now['screen']}: {r.status} {r.url}"))
        for screen in SCREENS:
            now["screen"] = screen or "home"
            page.goto(stack["url"] + "/#/" + screen)
            page.reload()
            expect(page.locator("h1, h2.fw-settings-title, textarea").filter(visible=True).first).to_be_visible(timeout=15000)
            page.wait_for_timeout(500)
            if page.evaluate("document.documentElement.scrollWidth > innerWidth + 1"):
                problems.append(f"{now['screen']}: scrolls sideways")
            problems += [f"{now['screen']}: no name: {x}" for x in page.evaluate(UNNAMED)]
            if found := PLACEHOLDER.search(page.evaluate("document.body.innerText")):
                problems.append(f"{now['screen']}: shows {found.group(0)!r}")
        # Slack and texts aren't set up on this server, so Settings doesn't offer them.
        page.goto(stack["url"] + "/#/settings/notifications")
        expect(page.get_by_text("In-app notifications")).to_be_visible()
        expect(page.get_by_role("link", name="Slack")).to_have_count(0)
        expect(page.get_by_text("WhatsApp and text messages")).to_have_count(0)
        browser.close()
    assert not problems, "\n".join(problems)
