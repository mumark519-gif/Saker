"""Click-through of the real Work app: every menu, dialog, copy button and shortcut behaves like a polished app.

Runs the built frontend against the real API and worker (scripted model). Each check is independent; all problems are
reported together."""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright
from test_work_journey import stack  # noqa: F401 - fixture

ANSWER = ("Three good options, from **$3.00 to $3.50** each:\n\n| Tool | Price |\n|---|---|\n| Alpha | $3.00 |\n| Beta | $3.50 |\n\n"
          "```python\nprint('hello')\n```\n\nPick Alpha if you want the cheapest.")


class _Answer:
    def __call__(self, *, system, messages, tools, model, max_tokens, on_text, tool_choice=None):
        time.sleep(0.6)
        on_text(ANSWER)
        return {"content": [{"type": "text", "text": ANSWER}], "stop_reason": "end_turn", "input_tokens": 10, "output_tokens": 10, "cost_usd": 0.0}


@pytest.fixture
def answering_worker(monkeypatch):
    from app.database import SessionLocal
    from app.services import agent_loop

    monkeypatch.setattr(agent_loop, "call_model", _Answer())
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
    yield
    stop.set()


def _browser(runtime):
    local_chrome = os.getenv("E2E_CHROME_PATH")
    if not local_chrome and not Path(runtime.chromium.executable_path).is_file():
        pytest.skip("BLOCKED BY EXTERNAL DEPENDENCY: install Playwright Chromium")
    return runtime.chromium.launch(**({"executable_path": local_chrome, "args": ["--no-sandbox"]} if local_chrome else {}))


@pytest.mark.parametrize("viewport", [{"width": 1280, "height": 900}, {"width": 390, "height": 844}], ids=["desktop", "mobile"])
def test_every_interaction_feels_finished(stack, answering_worker, viewport, tmp_path):  # noqa: F811
    problems: list[str] = []
    mobile = viewport["width"] < 820

    def check(name, fn):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - collect every problem
            detail = " | ".join(str(exc).splitlines()[:12])[:900]
            problems.append(f"{name}: {detail}")
            page.screenshot(path=str(tmp_path / f"{len(problems)}.png"))

    with sync_playwright() as runtime:
        browser = _browser(runtime)
        # Phones are touch devices: tap like a person would.
        context = browser.new_context(viewport=viewport, **({"has_touch": True, "is_mobile": True} if mobile else {}))
        context.grant_permissions(["clipboard-read", "clipboard-write"])
        context.add_init_script(f"localStorage.setItem('falcon_token', {json.dumps(stack['token'])}); localStorage.setItem('saker_theme', 'dark');")
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("response", lambda r: r.status >= 400 and r.status != 401 and errors.append(f"{r.status} {r.url}"))
        page.goto(stack["url"] + "/")
        expect(page.get_by_label("Describe the task")).to_be_visible(timeout=15000)

        def menus_close_with_escape_and_outside_click():
            for name in ["Add files, photos and more", "On its own"]:
                button = page.get_by_role("button", name=name, exact=True)
                button.click()
                expect(page.get_by_role("menu").first).to_be_visible()
                page.keyboard.press("Escape")
                expect(page.get_by_role("menu")).to_have_count(0)
                button.click()
                expect(page.get_by_role("menu").first).to_be_visible()
                page.mouse.click(5, viewport["height"] - 5) if not mobile else page.get_by_role("heading", level=1).click()
                expect(page.get_by_role("menu")).to_have_count(0)
        check("composer menus", menus_close_with_escape_and_outside_click)

        def palette():
            page.keyboard.press("Control+k")
            dialog = page.get_by_role("dialog", name="Search and commands")
            expect(dialog).to_be_visible()
            page.keyboard.press("Escape")
            expect(dialog).to_have_count(0)
        check("command palette", palette)

        def starts_instantly():
            page.get_by_label("Describe the task").fill("Compare three note apps under $5")
            page.get_by_role("button", name="Start").click()
            expect(page.get_by_text("Compare three note apps under $5").first).to_be_visible(timeout=600)
            expect(page.get_by_text("Thinking…").first).to_be_visible(timeout=1500)
        check("task starts instantly", starts_instantly)

        def answer_renders():
            expect(page.get_by_text("Pick Alpha if you want the cheapest.")).to_be_visible(timeout=20000)
            assert page.locator(".sk-turn-saker math").count() == 0, "prices rendered as math"
            expect(page.get_by_role("cell", name="Beta")).to_be_visible()
        check("answer renders", answer_renders)

        def copy_answer():
            bar = page.get_by_role("toolbar", name="Answer actions").last
            bar.get_by_role("button", name="Copy", exact=True).click()
            expect(bar.get_by_role("button", name="Copied")).to_be_visible()
            text = page.evaluate("navigator.clipboard.readText()")
            assert "Pick Alpha" in text, text[:80]
        check("copy answer", copy_answer)

        def copy_code():
            page.locator("[data-copy-code]").first.click()
            text = page.evaluate("navigator.clipboard.readText()")
            assert text.strip() == "print('hello')", text
        check("copy code block", copy_code)

        def rate():
            up = page.get_by_role("button", name="Good answer")
            up.click()
            expect(up).to_have_attribute("aria-pressed", "true")
            up.click()
            expect(up).to_have_attribute("aria-pressed", "false")
        check("rate answer", rate)

        def open_nav():
            if mobile:
                if page.get_by_role("button", name="Close navigation").count():
                    return
                page.get_by_role("button", name="Open navigation").click()
                expect(page.get_by_role("button", name="Close navigation")).to_be_attached()
                page.wait_for_timeout(450)  # the drawer slides in

        # In the phone drawer Playwright's "stable" check misfires (JS shows nothing moves), so taps there skip it.
        def chat_menu():
            open_nav()


            more = page.get_by_role("button", name="More for Compare three note apps under $5")
            more.click(force=mobile)
            expect(page.get_by_role("menuitem", name="Rename")).to_be_visible()
            page.keyboard.press("Escape")
            expect(page.get_by_role("menuitem", name="Rename")).to_have_count(0)
            if mobile:  # Escape closes the small menu only, not the drawer it sits in
                page.wait_for_timeout(100)
                assert page.get_by_role("button", name="Close navigation").count() == 1, "Escape closed the drawer too"
            more.click(force=mobile)
            page.get_by_role("menuitem", name="Rename").click(force=mobile)
            box = page.get_by_label("Chat name")
            box.fill("Note apps")
            box.press("Enter")
            expect(page.get_by_role("button", name="More for Note apps")).to_be_visible()
        check("rename from the sidebar", chat_menu)

        def delete_with_confirm():
            more = page.get_by_role("button", name="More for Note apps")
            if not more.is_visible():
                open_nav()
            more.click(force=mobile)
            page.get_by_role("menuitem", name="Delete").click(force=mobile)
            dialog = page.get_by_role("alertdialog")
            expect(dialog).to_be_visible()
            page.keyboard.press("Escape")
            expect(dialog).to_have_count(0)
            expect(page.get_by_role("button", name="More for Note apps")).to_have_count(1)
        check("delete asks first, Escape cancels", delete_with_confirm)

        def account_menu():
            if mobile and not page.locator(".fw-user").is_visible():
                open_nav()
            page.locator(".fw-user").click(force=mobile)
            menu = page.get_by_role("menu", name="Account")
            expect(menu).to_be_visible()
            page.keyboard.press("Escape")
            expect(menu).to_have_count(0)
        check("account menu", account_menu)

        def notifications():
            page.goto(stack["url"] + "/#/")
            bell = page.get_by_role("button", name="Notifications")
            bell.click()
            pop = page.get_by_role("dialog", name="Notifications")
            expect(pop).to_be_visible()
            page.keyboard.press("Escape")
            expect(pop).to_have_count(0)
        check("notifications", notifications)

        def settings_tabs():
            page.goto(stack["url"] + "/#/settings/general")
            for name in ["Appearance", "Notifications", "Security"]:
                tab = page.get_by_role("link", name=name, exact=True).or_(page.get_by_role("tab", name=name, exact=True)).first
                tab.click()
                expect(page.get_by_role("heading", name=name, level=2)).to_be_visible()
        check("settings sections", settings_tabs)

        if mobile:
            def drawer():
                page.goto(stack["url"] + "/#/")
                page.get_by_role("button", name="Open navigation").click()
                expect(page.get_by_role("button", name="Close navigation")).to_be_visible()
                page.keyboard.press("Escape")
                expect(page.get_by_role("button", name="Close navigation")).to_have_count(0)
            check("phone menu closes with Escape", drawer)

        noise = [e for e in errors if "favicon" not in e and "401" not in e]
        if noise:
            problems.append("console errors: " + " | ".join(noise[:3])[:400])
        browser.close()
    assert not problems, "\n" + "\n".join(problems)
