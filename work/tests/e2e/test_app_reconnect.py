"""A connected app whose sign-in expired mid-task: Saker stops before using it, shows a Reconnect card, and the card
confirms when the app is connected again. Runs the built frontend against the real API and worker."""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright
from test_work_journey import stack  # noqa: F401 - fixture

SHOTS = Path(os.getenv("E2E_SHOTS", "")) if os.getenv("E2E_SHOTS") else None
LINEAR = {"name": "linear", "tools": [{"name": "list_issues", "description": "List issues", "read_only": True,
                                       "inputSchema": {"type": "object", "properties": {}}}]}


class _Model:
    def __init__(self):
        self.turn = 0
        self.seen: list[str] = []

    def __call__(self, *, system, messages, tools, model, max_tokens, on_text, tool_choice=None):
        self.turn += 1
        last = messages[-1]["content"]
        self.seen.append(last if isinstance(last, str) else "")
        if self.turn == 1:
            block = {"type": "tool_use", "id": "a1", "name": "app__linear__list_issues", "input": {}}
        elif self.turn == 2:
            block = {"type": "text", "text": "Linear needs you to sign in again before I can read your issues."}
            on_text(block["text"])
        else:
            block = {"type": "text", "text": "You have 3 open issues this week."}
            on_text(block["text"])
        return {"content": [block], "stop_reason": "tool_use" if block["type"] == "tool_use" else "end_turn",
                "input_tokens": 10, "output_tokens": 10, "cost_usd": 0.0}


@pytest.fixture
def expired_app(monkeypatch):
    from app.database import SessionLocal
    from app.services import agent_loop, mcp_bridge

    state = {"connected": True}
    monkeypatch.setattr(mcp_bridge, "enabled", lambda: True)
    monkeypatch.setattr(mcp_bridge, "servers", lambda db, user, **_: [LINEAR] if state["connected"] else [])

    def expired(*_a, **_k):
        state["connected"] = False  # Saker Code marks the server as needing sign-in
        raise mcp_bridge.McpSignInNeeded("linear")

    monkeypatch.setattr(mcp_bridge, "call", expired)
    state["model"] = _Model()
    monkeypatch.setattr(agent_loop, "call_model", state["model"])
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            try:
                with SessionLocal() as db:
                    agent_loop.process_next(db)
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.2)

    threading.Thread(target=loop, daemon=True).start()
    yield state
    stop.set()


def _browser(runtime):
    local_chrome = os.getenv("E2E_CHROME_PATH")
    if not local_chrome and not Path(runtime.chromium.executable_path).is_file():
        pytest.skip("BLOCKED BY EXTERNAL DEPENDENCY: install Playwright Chromium")
    return runtime.chromium.launch(**({"executable_path": local_chrome, "args": ["--no-sandbox"]} if local_chrome else {}))


@pytest.mark.parametrize("viewport", [{"width": 1280, "height": 900}, {"width": 390, "height": 844}], ids=["desktop", "mobile"])
def test_expired_app_sign_in_offers_reconnect(stack, expired_app, viewport):  # noqa: F811
    mobile = viewport["width"] < 820
    tag = "mobile" if mobile else "desktop"
    with sync_playwright() as runtime:
        browser = _browser(runtime)
        context = browser.new_context(viewport=viewport, **({"has_touch": True, "is_mobile": True} if mobile else {}))
        context.add_init_script(f"localStorage.setItem('falcon_token', {json.dumps(stack['token'])}); localStorage.setItem('saker_theme', 'dark');")
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(stack["url"] + "/")
        box = page.get_by_label("Describe the task")
        expect(box).to_be_visible(timeout=15000)
        box.fill("What's open in Linear this week?")
        page.get_by_role("button", name="Start").click()

        card = page.get_by_role("group", name="Reconnect Linear")
        expect(card).to_be_visible(timeout=20000)
        expect(card).to_contain_text("sign-in expired")
        expect(card).to_contain_text("Nothing was changed")
        expect(page.get_by_text("Linear needs you to sign in again before I can read your issues.")).to_be_visible(timeout=15000)
        if SHOTS:
            page.wait_for_timeout(300)
            card.scroll_into_view_if_needed()
            page.screenshot(path=str(SHOTS / f"reconnect-{tag}.png"))

        # Reconnect opens Saker Code's sign-in in a new tab; this task stays where it is.
        with context.expect_page() as opened:
            card.get_by_role("button", name="Reconnect").click()
        signin = opened.value
        expect(card).to_contain_text("Sign in on the tab that opened", timeout=10000)
        expect(card.get_by_role("button", name="Open again")).to_be_visible()

        # Signed in there; coming back to this tab, the card checks and says so.
        expired_app["connected"] = True
        signin.close()
        page.bring_to_front()
        page.evaluate("window.dispatchEvent(new Event('focus'))")
        expect(card).to_contain_text("Linear is connected again", timeout=10000)
        if SHOTS:
            page.wait_for_timeout(300)
            page.screenshot(path=str(SHOTS / f"reconnect-done-{tag}.png"))

        # One tap and Saker carries on where it stopped; the button doesn't come back.
        card.get_by_role("button", name="Continue").click()
        expect(page.get_by_text("You have 3 open issues this week.")).to_be_visible(timeout=20000)
        assert any("Linear is connected now" in said for said in expired_app["model"].seen), expired_app["model"].seen
        expect(card.get_by_role("button", name="Continue")).to_have_count(0)
        assert not errors, errors
        browser.close()
