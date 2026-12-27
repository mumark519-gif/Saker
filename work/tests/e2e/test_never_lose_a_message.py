"""Nothing you type is lost: drafts survive reloads and chat switches, a failed send gives the text back, and a
message typed while Saker works is queued visibly (edit, remove) and sent with the answer done.

Runs the built frontend against the real API and worker (scripted model that answers slowly)."""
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


class _SlowAnswer:
    """Answers each message after a few seconds, so there's time to type while Saker works."""

    def __init__(self):
        self.seen: list[str] = []

    def __call__(self, *, system, messages, tools, model, max_tokens, on_text, tool_choice=None):
        last = messages[-1]["content"]
        said = last if isinstance(last, str) else " ".join(b.get("text", "") for b in last if isinstance(b, dict))
        self.seen.append(said)
        time.sleep(3.0)
        text = f"Done: answer number {len(self.seen)}."
        on_text(text)
        return {"content": [{"type": "text", "text": text}], "stop_reason": "end_turn", "input_tokens": 10, "output_tokens": 10,
                "cost_usd": 0.0}


@pytest.fixture
def slow_worker(monkeypatch):
    from app.api import work
    from app.database import SessionLocal
    from app.services import agent_loop

    model = _SlowAnswer()
    monkeypatch.setattr(agent_loop, "call_model", model)
    # Like production: only the worker runs tasks, never the web request too (the two would race for the same task).
    monkeypatch.setattr(work, "_inline_requests_allowed", lambda: False)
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
    yield model
    stop.set()


def _browser(runtime):
    local_chrome = os.getenv("E2E_CHROME_PATH")
    if not local_chrome and not Path(runtime.chromium.executable_path).is_file():
        pytest.skip("BLOCKED BY EXTERNAL DEPENDENCY: install Playwright Chromium")
    return runtime.chromium.launch(**({"executable_path": local_chrome, "args": ["--no-sandbox"]} if local_chrome else {}))


@pytest.mark.parametrize("viewport", [{"width": 1280, "height": 900}, {"width": 390, "height": 844}], ids=["desktop", "mobile"])
def test_nothing_you_type_is_lost(stack, slow_worker, viewport):  # noqa: F811
    mobile = viewport["width"] < 820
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

        # 1. A half-written task survives a reload.
        box.fill("Research the three best CRM tools for a 10-person team")
        page.wait_for_timeout(600)
        page.reload()
        expect(page.get_by_label("Describe the task")).to_have_value("Research the three best CRM tools for a 10-person team", timeout=15000)

        # 2. A private chat keeps nothing on this device.
        page.get_by_role("button", name="Private chat").click()
        page.get_by_label("Describe the task").fill("Something private")
        page.wait_for_timeout(600)
        page.reload()
        expect(page.get_by_label("Describe the task")).to_have_value("", timeout=15000)

        # 3. Start a task; while Saker works, the next message is queued where you can see it, edit it, and it's sent after.
        page.get_by_label("Describe the task").fill("Compare three note apps under $5")
        page.get_by_role("button", name="Start").click()
        expect(page.get_by_text("Thinking…").first).to_be_visible(timeout=5000)
        reply = page.get_by_label("Describe the task")
        expect(reply).to_be_visible(timeout=10000)
        reply.fill("Also include one free option")
        reply.press("Enter")
        queued = page.get_by_role("region", name="Your next message, sent when this answer is done")
        expect(queued).to_be_visible()
        expect(queued).to_contain_text("Also include one free option")
        if SHOTS:
            page.wait_for_timeout(400)
            page.screenshot(path=str(SHOTS / f"queued-{'mobile' if mobile else 'desktop'}.png"))
        queued.get_by_role("button", name="Edit your next message").click()
        expect(queued).to_have_count(0)
        expect(reply).to_have_value("Also include one free option")
        reply.fill("Also include one free option, please")
        reply.press("Enter")
        expect(queued).to_contain_text("Also include one free option, please")
        expect(page.get_by_text("Done: answer number 1.")).to_be_visible(timeout=20000)
        expect(queued).to_have_count(0, timeout=5000)
        expect(page.get_by_text("Done: answer number 2.")).to_be_visible(timeout=20000)
        assert any("one free option, please" in said for said in slow_worker.seen), slow_worker.seen
        run_url = page.url

        # 4. A draft in a chat stays with that chat when you go elsewhere and when you reload.
        reply.fill("Now turn it into a short email")
        page.wait_for_timeout(600)
        page.goto(stack["url"] + "/#/")
        expect(page.get_by_label("Describe the task")).to_have_value("", timeout=15000)
        page.goto(run_url)
        expect(page.get_by_label("Describe the task")).to_have_value("Now turn it into a short email", timeout=15000)
        page.reload()
        expect(page.get_by_label("Describe the task")).to_have_value("Now turn it into a short email", timeout=15000)

        # 5. A send that fails gives your words back, with the reason.
        page.route("**/agent/reply", lambda route: route.fulfill(status=503, content_type="application/json",
                                                                  body=json.dumps({"detail": "Saker is busy right now. Try again in a moment."})))
        page.get_by_label("Describe the task").press("Enter")
        expect(page.get_by_role("alert").filter(has_text="Try again in a moment")).to_be_visible(timeout=5000)
        expect(page.get_by_label("Describe the task")).to_have_value("Now turn it into a short email")
        if SHOTS:
            page.screenshot(path=str(SHOTS / f"failed-send-{'mobile' if mobile else 'desktop'}.png"))
        page.unroute("**/agent/reply")

        # 6. Sent for real: the draft is gone after a reload.
        page.get_by_label("Describe the task").press("Enter")
        expect(page.get_by_text("Done: answer number 3.")).to_be_visible(timeout=20000)
        page.reload()
        expect(page.get_by_label("Describe the task")).to_have_value("", timeout=15000)
        assert not errors, errors
        browser.close()
