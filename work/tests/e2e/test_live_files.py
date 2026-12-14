"""Spreadsheets, slides and whiteboards in a real browser: type, compute, present, draw, and it all saves."""
from __future__ import annotations

import json
import os

import pytest
from playwright.sync_api import expect, sync_playwright
from test_work_interactions import _browser
from test_work_journey import stack  # noqa: F401 - fixture


def _api(page, stack, path, method="GET", body=None):  # noqa: F811 - the fixture, passed in
    return page.evaluate("""async ([url, token, method, body]) => {
        const r = await fetch(url, {method, headers: {Authorization: 'Bearer ' + token, 'Content-Type': 'application/json'}, body: body ? JSON.stringify(body) : undefined});
        return r.json(); }""", [stack["url"] + "/api/v1" + path, stack["token"], method, body])


@pytest.mark.parametrize("viewport", [{"width": 1280, "height": 860}], ids=["desktop"])
def test_sheets_slides_and_boards_edit_and_save(stack, viewport, tmp_path):  # noqa: F811
    shots = os.getenv("E2E_SHOTS") or str(tmp_path)
    with sync_playwright() as runtime:
        browser = _browser(runtime)
        context = browser.new_context(viewport=viewport)
        context.add_init_script(f"localStorage.setItem('falcon_token', {json.dumps(stack['token'])}); localStorage.setItem('saker_theme', 'dark');")
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(stack["url"] + "/#/artifacts")
        make = page.get_by_role("region", name="Make something new")

        # Spreadsheet: type numbers and a formula; the total computes at once and saves.
        make.get_by_role("button", name="Sheet", exact=True).click()
        grid = page.get_by_role("grid")
        expect(grid).to_be_visible()
        grid.locator('[data-cell="0-0"]').click()
        for left, right in [("Item", "Cost"), ("Rent", "1200"), ("Food", "300"), ("Total", "=SUM(B2:B3)*2")]:
            page.keyboard.type(left)
            page.keyboard.press("Tab")
            page.keyboard.type(right)
            page.keyboard.press("Enter")
            page.keyboard.press("ArrowLeft")
        expect(grid.locator('[data-cell="3-1"]')).to_have_text("3000")
        grid.locator('[data-cell="3-1"]').click()
        expect(page.get_by_label("Contents of B4")).to_have_value("=SUM(B2:B3)*2")
        expect(page.locator(".sk-live-state").first).to_have_text("Saved", timeout=8000)
        page.screenshot(path=f"{shots}/sheet.png")
        sheets = _api(page, stack, "/artifacts/editable")["artifacts"]
        sheet = next(a for a in sheets if a["kind"] == "sheet")
        assert json.loads(sheet["content"])["sheets"][0]["cells"][3] == ["Total", "=SUM(B2:B3)*2"]

        # Slides: write a title slide, add a bullet slide, present it.
        make.get_by_role("button", name="Slides", exact=True).click()
        page.get_by_label("Title", exact=True).fill("Saker launch")
        page.get_by_role("button", name="Slide", exact=True).click()
        page.get_by_label("Title", exact=True).fill("Why now")
        page.locator(".sk-deck-fields textarea").first.fill("- Faster\n- Cheaper\n- Proof of work")
        expect(page.locator(".sk-deck-edit .sk-slide li")).to_have_count(3)
        expect(page.locator(".sk-deck .sk-live-state")).to_have_text("Saved", timeout=8000)
        page.screenshot(path=f"{shots}/slides.png")
        page.get_by_role("button", name="Present").click()
        expect(page.locator(".sk-present .sk-slide h2")).to_have_text("Why now")
        page.keyboard.press("ArrowLeft")
        expect(page.locator(".sk-present .sk-slide h2")).to_have_text("Saker launch")
        page.screenshot(path=f"{shots}/present.png")
        page.keyboard.press("Escape")
        expect(page.locator(".sk-present")).to_have_count(0)

        # Whiteboard: two notes and an arrow between them.
        make.get_by_role("button", name="Whiteboard", exact=True).click()
        page.get_by_role("button", name="Note", exact=True).click()
        page.get_by_label("Text").fill("Idea")
        page.keyboard.press("Escape")
        page.get_by_role("button", name="Note", exact=True).click()
        page.get_by_label("Text").fill("Launch")
        page.keyboard.press("Escape")
        notes = page.locator(".sk-board-shape")
        expect(notes).to_have_count(2)
        notes.nth(0).dispatch_event("pointerdown", {"clientX": 0, "clientY": 0, "pointerId": 1})
        page.get_by_role("button", name="Connect").click()
        notes.nth(1).dispatch_event("pointerdown", {"clientX": 0, "clientY": 0, "pointerId": 1})
        expect(page.locator(".sk-board-arrow")).to_have_count(1)
        expect(page.locator(".sk-board .sk-live-state")).to_have_text("Saved", timeout=8000)
        page.screenshot(path=f"{shots}/board.png")
        board = next(a for a in _api(page, stack, "/artifacts/editable")["artifacts"] if a["kind"] == "board")
        items = json.loads(board["content"])["items"]
        assert [i["text"] for i in items if i["type"] == "note"] == ["Idea", "Launch"] and sum(i["type"] == "arrow" for i in items) == 1
        assert not errors, errors
        browser.close()
