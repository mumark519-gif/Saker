"""Spreadsheets, decks and whiteboards people edit themselves (like Claude's Sheets, Slides and Whiteboard)."""
from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from auth_support import _auth
from fastapi import HTTPException
from test_agent_loop import FakeModel, _start, _text, _tool

from app.services import agent_loop, live_files

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "sheet_formulas.json").read_text())


def test_the_server_computes_every_formula_like_the_browser():
    content = live_files.normalize("sheet", json.dumps({"sheets": FIXTURE["sheets"]}))
    assert live_files.computed(content) == FIXTURE["expected"]


def test_bad_files_get_plain_reasons_and_are_tidied():
    with pytest.raises(HTTPException) as bad:
        live_files.normalize("sheet", "{not json")
    assert "isn't valid JSON" in bad.value.detail
    with pytest.raises(HTTPException):
        live_files.normalize("slides", json.dumps({"slides": []}))
    deck = json.loads(live_files.normalize("slides", json.dumps({"theme": "neon", "slides": [{"layout": "odd", "title": "Hi"}]})))
    assert deck == {"theme": "dark", "slides": [{"layout": "content", "title": "Hi", "body": "", "right": "", "notes": ""}]}
    board = json.loads(live_files.normalize("board", json.dumps({"items": [
        {"id": "a", "type": "note", "text": "Idea", "x": 0, "y": 0}, {"id": "b", "type": "box", "x": "nan"},
        {"type": "arrow", "from": "a", "to": "b"}, {"type": "arrow", "from": "a", "to": "missing"}]})))
    assert [i["type"] for i in board["items"]] == ["note", "box", "arrow"] and board["items"][1]["x"] == 40.0


def test_exports_open_in_excel_and_powerpoint():
    from openpyxl import load_workbook
    from pptx import Presentation

    sheet = live_files.normalize("sheet", json.dumps({"sheets": [{"name": "Budget", "cells": [["Item", "Cost"], ["Rent", "1200"], ["Total", "=SUM(B2:B2)"]]}]}))
    book = load_workbook(io.BytesIO(live_files.export_xlsx(sheet)))
    assert book["Budget"]["B2"].value == 1200 and book["Budget"]["B3"].value == "=SUM(B2:B2)"
    assert live_files.export_csv(sheet).splitlines() == ["Item,Cost", "Rent,1200", "Total,1200"]
    deck = live_files.normalize("slides", json.dumps({"slides": [{"layout": "title", "title": "Plan", "body": "2027"},
                                                                {"layout": "two", "title": "Options", "body": "- A", "right": "- B", "notes": "Say B"}]}))
    pres = Presentation(io.BytesIO(live_files.export_pptx(deck, "Plan")))
    texts = [shape.text_frame.text for slide in pres.slides for shape in slide.shapes if shape.has_text_frame]
    assert "Plan" in texts and "A" in texts and "B" in texts and pres.slides[1].notes_slide.notes_text_frame.text == "Say B"
    board = live_files.normalize("board", json.dumps({"items": [{"id": "a", "text": "Start", "x": 0, "y": 0},
                                                               {"id": "b", "text": "Ship", "x": 300, "y": 0}, {"type": "arrow", "from": "a", "to": "b"}]}))
    svg = live_files.board_svg(board)
    assert svg.startswith("<svg") and "Start" in svg and "<line" in svg


def test_saker_makes_a_sheet_reads_the_persons_edit_and_changes_cells(client, monkeypatch):
    _, headers = _auth(client)
    sheet = {"sheets": [{"name": "Budget", "cells": [["Item", "Cost"], ["Rent", "1200"], ["Food", "300"], ["Total", "=SUM(B2:B3)"]]}]}
    model = FakeModel([[_tool("create_document", {"title": "Budget", "kind": "sheet", "content": json.dumps(sheet)})], [_text("Made it.")]])
    monkeypatch.setattr(agent_loop, "call_model", model)
    job = _start(client, headers, "Make me a budget")
    made = next(e for e in job["agent"]["transcript"] if e["type"] == "artifact")
    art = client.get(f"/api/v1/artifacts/editable/{made['id']}", headers=headers).json()
    assert art["kind"] == "sheet" and art["current_version"] == 1

    # The person edits a cell in the editor.
    edited = json.loads(art["content"])
    edited["sheets"][0]["cells"][2][1] = "450"
    saved = client.put(f"/api/v1/artifacts/editable/{art['id']}", headers=headers,
                       json={"title": "Budget", "content": json.dumps(edited), "expected_version": 1})
    assert saved.status_code == 200, saved.text

    model2 = FakeModel([[_tool("read_document", {"id": art["id"]})],
                        [_tool("edit_document", {"id": art["id"], "cells": {"A5": "Spare", "B5": "=2000-B4"}})],
                        [_text("You have 350 spare.")]])
    monkeypatch.setattr(agent_loop, "call_model", model2)
    job2 = _start(client, headers, "How much is left of 2000?")
    seen = model2.calls[1]["messages"][-1]["content"][0]["content"]
    assert "B3=450" in seen and "B4==SUM(B2:B3) → 1650" in seen
    final = client.get(f"/api/v1/artifacts/editable/{art['id']}", headers=headers).json()
    assert final["current_version"] == 3 and live_files.computed(final["content"])["Budget"][4] == ["Spare", "350"]
    xlsx = client.get(f"/api/v1/artifacts/editable/{art['id']}/export/xlsx", headers=headers)
    assert xlsx.status_code == 200 and xlsx.content[:2] == b"PK"
    assert client.get(f"/api/v1/artifacts/editable/{art['id']}/export/pptx", headers=headers).status_code == 422
    assert job2["status"] == "completed"


def test_bad_json_from_a_person_is_refused_not_saved(client):
    _, headers = _auth(client)
    made = client.post("/api/v1/artifacts/editable", headers=headers, json={"title": "Deck", "kind": "slides", "content": ""})
    assert made.status_code == 201 and json.loads(made.json()["content"])["slides"][0]["layout"] == "title"
    bad = client.put(f"/api/v1/artifacts/editable/{made.json()['id']}", headers=headers,
                     json={"title": "Deck", "content": "{oops", "expected_version": 1})
    assert bad.status_code == 422
