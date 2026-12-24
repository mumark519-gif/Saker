"""The Connections page says exactly what Google lets Saker do, offers Reconnect only when it helps, and a reply shows what
it answers before it's sent. Runs the built frontend against the real API."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright
from test_care_not_now import _api, _browser
from test_work_journey import stack  # noqa: F401 - fixture

SHOTS = Path(os.getenv("E2E_SHOTS", "")) if os.getenv("E2E_SHOTS") else None
OLD = ["calendar.create", "calendar.list", "drive.search", "gmail.send"]
BASE = [*OLD, "drive.read"]
FULL = [*BASE, "gmail.read", "gmail.search"]


@pytest.mark.parametrize("theme", ["dark", "light"])
@pytest.mark.parametrize("viewport", [{"width": 1280, "height": 900}, {"width": 390, "height": 844}], ids=["desktop", "mobile"])
def test_connections_tell_the_truth_and_replies_show_what_they_answer(stack, viewport, theme, monkeypatch):  # noqa: F811
    from app.services import agent_loop, google_connector, google_reading

    now = {"connected": True, "capabilities": OLD, "available": FULL}
    monkeypatch.setattr(google_connector, "status", lambda db, user, **_: {
        "connector": "google_workspace", "name": "Google Workspace", "configured": True, "account": "amna@example.com",
        "connected_at": "2026-12-01T10:00:00+00:00", **now})
    mobile = viewport["width"] < 820
    tag = f"{'mobile' if mobile else 'desktop'}-{theme}"
    with sync_playwright() as runtime:
        browser = _browser(runtime)
        context = browser.new_context(viewport=viewport, **({"has_touch": True, "is_mobile": True} if mobile else {}))
        context.add_init_script(f"localStorage.setItem('falcon_token', {json.dumps(stack['token'])}); localStorage.setItem('saker_theme', '{theme}');")
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(stack["url"] + "/#/connections")
        email = page.get_by_role("listitem").filter(has_text="Read your email")
        expect(email).to_contain_text("Off", timeout=15000)
        expect(page.get_by_role("button", name="Reconnect Google")).to_be_visible()
        if SHOTS:
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOTS / f"google-reconnect-{tag}.png"))

        now.update(capabilities=FULL)
        page.reload()
        expect(email).to_contain_text("Allowed", timeout=15000)
        expect(page.get_by_role("button", name="Reconnect Google")).to_have_count(0)

        now.update(capabilities=BASE, available=BASE)  # this server doesn't have inbox access: no button that can't work
        page.reload()
        expect(email).to_contain_text("Not available yet", timeout=15000)
        expect(page.get_by_role("button", name="Reconnect Google")).to_have_count(0)

        now.update(capabilities=FULL, available=FULL)
        monkeypatch.setattr(google_reading, "reply_context", lambda db, user, mid, **_: {
            "thread_id": "t", "in_reply_to": "<a@b>", "references": "<a@b>", "subject": "Oven quote", "from": "Ali <ali@example.com>"})
        monkeypatch.setattr(agent_loop, "call_model", lambda **_: {
            "content": [{"type": "tool_use", "id": "r1", "name": "send_email", "input": {
                "to": ["ali@example.com"], "cc": ["sara@example.com"], "subject": "x", "reply_to": "msg-1",
                "body": "Hi Ali,\n\nFriday at 3pm works for us. Please bring the final quote.\n\nAmna"}}],
            "stop_reason": "tool_use", "input_tokens": 10, "output_tokens": 10})
        project = _api(stack, "POST", "/projects", {"name": "Shop", "description": ""})
        job = _api(stack, "POST", "/work/jobs", {"project_id": project["id"], "goal": "Answer Ali about the oven", "engine": "agent"})
        _api(stack, "POST", f"/work/jobs/{job['id']}/run", {})
        page.goto(stack["url"] + f"/#/run/{job['id']}")
        page.reload()
        expect(page.get_by_text("Ali <ali@example.com>: Oven quote")).to_be_visible(timeout=15000)
        expect(page.get_by_text("Re: Oven quote", exact=True)).to_be_visible()
        expect(page.get_by_text("sara@example.com")).to_be_visible()
        if SHOTS:
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOTS / f"reply-{tag}.png"))

        # Approving fails: the reason stays, even though the page keeps refreshing the task in the background.
        page.route("**/agent/decision", lambda route: route.fulfill(status=503, content_type="application/json",
                                                                     body=json.dumps({"detail": "Google isn't answering. Try again in a moment."})))
        page.get_by_role("button", name="Approve").click()
        failed = page.get_by_role("alert").filter(has_text="Google isn't answering")
        expect(failed).to_be_visible(timeout=5000)
        page.wait_for_timeout(5000)
        expect(failed).to_be_visible()
        assert not errors, errors
        browser.close()
