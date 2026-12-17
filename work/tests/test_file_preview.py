"""Files Saker makes open in the side panel (no download): spreadsheets with worked-out formulas, Word, PowerPoint,
CSV, Markdown and code as small script-free pages; PDFs, pictures and video shown by the browser."""
from __future__ import annotations

import json

from auth_support import _auth

from app.services import agent_loop, file_preview, live_files
from app.services.artifact_storage import user_artifact_root


def _files(username):
    from docx import Document
    from openpyxl import Workbook

    root = user_artifact_root(username)
    root.mkdir(parents=True, exist_ok=True)
    book = Workbook()
    ws = book.active
    ws.title = "Budget"
    ws.append(["Item", "Budget"])
    ws.append(["Rent", 80000])
    ws.append(["Food", 60000])
    ws.append(["Total", "=SUM(B2:B3)"])
    book.save(root / "budget.xlsx")
    doc = Document()
    doc.add_heading("Plan", 1)
    doc.add_paragraph("Launch in <Peshawar>")
    doc.add_paragraph("First step", style="List Bullet")
    table = doc.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text, table.rows[0].cells[1].text = "Week", "Goal"
    doc.save(root / "plan.docx")
    deck = live_files.normalize("slides", json.dumps({"slides": [
        {"layout": "title", "title": "FreshNow", "body": "Groceries fast"},
        {"layout": "chart", "title": "Revenue", "chart": {"type": "bar", "data": "Y,R\n2026,1\n2027,3"}}]}))
    (root / "deck.pptx").write_bytes(live_files.export_pptx(deck, "Deck"))
    (root / "data.csv").write_text("a,b\n1,2\n")
    (root / "notes.md").write_text("# Hi\n\n<script>alert(1)</script>")
    (root / "chart.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    return root


def test_side_panel_previews(client):
    username, headers = _auth(client)
    _files(username)
    sheet = client.get("/api/v1/artifacts/budget.xlsx/preview", headers=headers)
    assert sheet.status_code == 200 and "text/html" in sheet.headers["content-type"]
    assert "140,000" in sheet.text and "=SUM" not in sheet.text  # the formula is worked out
    assert "default-src 'none'" in sheet.headers["content-security-policy"]
    word = client.get("/api/v1/artifacts/plan.docx/preview", headers=headers).text
    assert "<h2>Plan</h2>" in word and "&lt;Peshawar&gt;" in word and "<li>First step</li>" in word and "<td>Week</td>" in word
    slides = client.get("/api/v1/artifacts/deck.pptx/preview", headers=headers).text
    assert slides.count("class='slide'") == 2 and "FreshNow" in slides and "<svg" in slides
    assert "<td class='n'>1</td>" in client.get("/api/v1/artifacts/data.csv/preview", headers=headers).text
    notes = client.get("/api/v1/artifacts/notes.md/preview", headers=headers).text
    assert "<script>" not in notes and "&lt;script&gt;" in notes
    assert client.get("/api/v1/artifacts/chart.png/preview", headers=headers).json() == {"kind": "image"}
    assert client.get("/api/v1/artifacts/missing.pdf/preview", headers=headers).status_code == 404
    other, other_headers = _auth(client)
    assert client.get("/api/v1/artifacts/budget.xlsx/preview", headers=other_headers).status_code == 404


def test_kinds():
    from pathlib import Path

    assert file_preview.kind_of(Path("a.PDF")) == "pdf"
    assert file_preview.kind_of(Path("a.mp4")) == "video"
    assert file_preview.kind_of(Path("a.py")) == "page"
    assert file_preview.kind_of(Path("a.zip")) == "none"


def test_saving_a_file_again_replaces_its_card():
    agent = {"transcript": [{"id": "a", "type": "file", "title": "hero.png", "url": "/api/v1/artifacts/old.png", "size": 1},
                            {"id": "b", "type": "text", "text": "hi"}]}
    agent_loop._add_file(agent, {"id": "n", "title": "hero.png", "kind": "image", "url": "/api/v1/artifacts/new.png", "size": 2})
    files = [e for e in agent["transcript"] if e["type"] == "file"]
    assert len(files) == 1 and files[0]["url"].endswith("new.png") and agent["transcript"][-1]["type"] == "file"
