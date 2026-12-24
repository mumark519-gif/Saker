"""Attach files, ask about them, and Saker answers from what's in them: a Word file's table and an Excel sheet reach
the model with the message, the sent message shows which files went with it, and a file Saker can't open says why
before any upload. Runs the built frontend against the real API and worker, on desktop and phone."""
from __future__ import annotations

import io
import json
import os
import threading
import time
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright
from test_never_lose_a_message import _browser
from test_work_journey import stack  # noqa: F401 - fixture

SHOTS = Path(os.getenv("E2E_SHOTS", "")) if os.getenv("E2E_SHOTS") else None


def _docx() -> bytes:
    from docx import Document

    doc = Document()
    doc.add_heading("Office lease", level=1)
    doc.add_paragraph("The tenant may leave with 60 days written notice.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Rent", "Deposit"
    table.cell(1, 0).text, table.cell(1, 1).text = "$2,400 a month", "$4,800"
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def _xlsx() -> bytes:
    from openpyxl import Workbook

    book = Workbook()
    book.active.title = "Costs"
    for row in (["Item", "Monthly"], ["Rent", 2400], ["Internet", 80]):
        book.active.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


class _ReadsFiles:
    """Answers from the attached files it was given, the way a careful reader would."""

    def __init__(self):
        self.files_text = ""

    def __call__(self, *, system, messages, tools, model, max_tokens, on_text, tool_choice=None):
        first = messages[0]["content"]
        self.files_text = "\n".join(b.get("text", "") for b in first if isinstance(b, dict)) if isinstance(first, list) else ""
        found = "$2,400 a month" in self.files_text and "Internet,80" in self.files_text
        text = ("Rent is **$2,400 a month** with a **$4,800** deposit (lease.docx), and with internet your monthly "
                "costs come to **$2,480** (costs.xlsx, Costs sheet). You can leave with 60 days written notice."
                if found else "I couldn't see the files.")
        on_text(text)
        return {"content": [{"type": "text", "text": text}], "stop_reason": "end_turn", "input_tokens": 10,
                "output_tokens": 10, "cost_usd": 0.0}


@pytest.fixture
def reader(monkeypatch):
    from app.database import SessionLocal
    from app.services import agent_loop

    model = _ReadsFiles()
    monkeypatch.setattr(agent_loop, "call_model", model)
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


@pytest.mark.parametrize("viewport", [{"width": 1280, "height": 900}, {"width": 390, "height": 844}], ids=["desktop", "mobile"])
def test_ask_about_attached_files(stack, reader, viewport, tmp_path):  # noqa: F811
    mobile = viewport["width"] < 820
    lease, costs, old = tmp_path / "lease.docx", tmp_path / "costs.xlsx", tmp_path / "budget 2019.xls"
    lease.write_bytes(_docx())
    costs.write_bytes(_xlsx())
    old.write_bytes(b"\xd0\xcf\x11\xe0 old excel")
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

        page.locator('input[type="file"][accept*=".pptx"]').set_input_files([str(lease), str(costs), str(old)])
        chips = page.get_by_role("list", name="Attached")
        expect(chips.get_by_text("Save it as .xlsx and attach it again")).to_be_visible()
        expect(chips.locator('li[data-state="ready"]')).to_have_count(2, timeout=15000)
        box.fill("What will this office cost me each month, and how do I get out of the lease?")
        if SHOTS:
            SHOTS.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(SHOTS / f"attach-{'phone' if mobile else 'desktop'}-1-composer.png"))
        box.press("Enter")

        expect(page.get_by_text("$2,480")).to_be_visible(timeout=20000)
        sent = page.locator(".sk-you-attach")
        expect(sent.get_by_text("lease.docx")).to_be_visible()
        expect(sent.get_by_text("costs.xlsx")).to_be_visible()
        expect(sent.get_by_text("budget 2019.xls")).to_have_count(0)  # the refused file didn't go
        assert "Rent | Deposit" in reader.files_text and "[Sheet: Costs, 3 rows]" in reader.files_text
        if SHOTS:
            page.screenshot(path=str(SHOTS / f"attach-{'phone' if mobile else 'desktop'}-2-answer.png"))
        assert not errors, errors
        browser.close()
