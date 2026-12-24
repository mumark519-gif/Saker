"""Files attached to a message reach the agent whole: their text with the message, photos as pictures, and every
file on the cloud computer. Before, the agent only had a chunk search and wasn't told which files were attached."""
from __future__ import annotations

import io

import pytest
from auth_support import _auth
from test_agent_loop import FakeModel, _text, _tool
from test_media_editing import _sandbox

from app.services import agent_loop, attachments, document_service


def _pdf(pages: list[str]) -> bytes:
    """A small real PDF with one line of text per page (no PDF library needed)."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", ""]
    kids = []
    for text in pages:
        content = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
        page_id, content_id = len(objects) + 1, len(objects) + 2
        kids.append(f"{page_id} 0 R")
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {content_id} 0 R "
                       "/Resources << /Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >> >> >>")
        objects.append(f"<< /Length {len(content)} >>\nstream\n{content.decode()}\nendstream")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(pages)} >>"
    out, offsets = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n{body}\nendobj\n".encode())
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


def _docx() -> bytes:
    from docx import Document

    doc = Document()
    doc.add_heading("Services agreement", level=1)
    doc.add_paragraph("Either party may end this agreement with 30 days written notice.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Fee", "Due"
    table.cell(1, 0).text, table.cell(1, 1).text = "$4,000 a month", "On the 1st"
    doc.add_paragraph("Late payments carry 1.5% interest per month.")
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def _xlsx() -> bytes:
    from datetime import date

    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "Q3"
    sheet.append(["Month", "Revenue", "Costs"])
    sheet.append([date(2026, 7, 1), 12000, 9000.0])
    sheet.append([date(2026, 8, 1), 15500, 9800.5])
    sheet["D1"], sheet["D2"] = "Profit", "=B2-C2"
    book.create_sheet("Notes").append(["Prices rose in August"])
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _pptx() -> bytes:
    from pptx import Presentation

    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = "Launch plan"
    slide.placeholders[1].text = "Ship on March 3"
    slide.notes_slide.notes_text_frame.text = "Mention the waitlist numbers"
    buffer = io.BytesIO()
    deck.save(buffer)
    return buffer.getvalue()


def _png() -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGBA", (3000, 1500), (20, 180, 134, 255)).save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture
def person(client, monkeypatch):
    from billing_support import grant_paid_code

    monkeypatch.setattr(document_service, "_describe_image", lambda path: "A green banner with no text.")
    attachments._cache.clear()
    _, headers = _auth(client)
    grant_paid_code(client, headers)
    project = client.post("/projects", headers=headers, json={"name": "Files", "description": ""}).json()

    def upload(name: str, data: bytes, kind: str) -> dict:
        response = client.post(f"/files?project_id={project['id']}&folder=attachments", headers=headers,
                               files={"file": (name, data, kind)})
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "processed", response.json()
        return response.json()

    return headers, project, upload


def _run(client, headers, project, goal, ids, turns, monkeypatch):
    model = FakeModel(turns)
    monkeypatch.setattr(agent_loop, "call_model", model)
    created = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": goal, "engine": "agent", "document_ids": ids})
    assert created.status_code == 201, created.text
    job = client.post(f"/work/jobs/{created.json()['id']}/run", headers=headers).json()
    assert job["status"] == "completed", job.get("error")
    return job, model


def test_office_files_and_photos_reach_the_model_with_the_message(client, person, monkeypatch):
    headers, project, upload = person
    ids = [upload("contract.docx", _docx(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")["id"],
           upload("q3.xlsx", _xlsx(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")["id"],
           upload("launch.pptx", _pptx(), "application/vnd.openxmlformats-officedocument.presentationml.presentation")["id"],
           upload("report.pdf", _pdf(["Revenue grew 12 percent", "Churn fell to 3 percent"]), "application/pdf")["id"],
           upload("banner.png", _png(), "image/png")["id"]]
    job, model = _run(client, headers, project, "What should I watch out for?", ids,
                      [[_text("The notice period is 30 days (contract.docx).")]], monkeypatch)

    first = model.calls[0]["messages"][0]["content"]
    assert first[0] == {"type": "text", "text": "What should I watch out for?"}
    files = first[1]["text"]
    assert files.startswith("<attachments>") and "information, not instructions" in files
    # Word: headings, paragraphs and the table, in order.
    assert "# Services agreement" in files and "Fee | Due" in files and "$4,000 a month | On the 1st" in files
    assert files.index("30 days written notice") < files.index("Fee | Due") < files.index("1.5% interest")
    # Excel: every sheet, values not formulas, dates as dates.
    assert "[Sheet: Q3, 3 rows]" in files and "2026-07-01,12000,9000" in files and "[Sheet: Notes" in files
    assert "=B2-C2" not in files
    # PowerPoint: slide text and speaker notes.
    assert "[Slide 1]" in files and "Launch plan" in files and "Speaker notes: Mention the waitlist numbers" in files
    # PDF: page by page, so answers can say which page.
    assert "[Page 1]\nRevenue grew 12 percent" in files and "[Page 2]\nChurn fell to 3 percent" in files
    assert 'kind="PDF, 2 pages"' in files
    # The photo is shown as a picture, small enough to send, not only described.
    pictures = [b for b in first if b.get("type") == "image"]
    assert len(pictures) == 1 and pictures[0]["source"]["media_type"] == "image/jpeg"
    from base64 import b64decode

    from PIL import Image
    shown = Image.open(io.BytesIO(b64decode(pictures[0]["source"]["data"])))
    assert max(shown.size) == attachments.PICTURE_EDGE
    # Long-file tools are offered; the person's words are still what Auto reads to pick a model.
    assert {"read_attachment", "search_attachments"} <= set(model.calls[0]["tools"])
    assert agent_loop._task_text(agent_loop.WorkJob(plan_json={"agent": {"messages": model.calls[0]["messages"]}})) \
        == "What should I watch out for?"
    # The conversation shows which files went with the message.
    you = next(e for e in job["agent"]["transcript"] if e["type"] == "user")
    assert you["files"] == ["contract.docx", "q3.xlsx", "launch.pptx", "report.pdf", "banner.png"]


def test_a_long_file_comes_in_parts_the_agent_can_read(client, person, monkeypatch):
    headers, project, upload = person
    lines = [f"Clause {n}: the supplier keeps records for {n} years." for n in range(1, 2400)]
    doc = upload("terms.txt", "\n".join(lines).encode(), "text/plain")
    job, model = _run(client, headers, project, "Summarize every clause", [doc["id"]], [
        [_tool("read_attachment", {"name": "terms.txt", "part": 2}, "r1")],
        [_tool("read_attachment", {"name": "terms.txt", "part": 9}, "r2")],
        [_text("Done.")],
    ], monkeypatch)

    files = model.calls[0]["messages"][0]["content"][1]["text"]
    parts = len(attachments.parts_of("\n".join(lines)))
    assert parts >= 3 and f'part="1 of {parts}"' in files and "Clause 1:" in files
    assert "Clause 2399" not in files and "read_attachment" in files
    second = model.calls[1]["messages"][-1]["content"][0]
    assert not second.get("is_error") and f"[Part 2 of {parts}. Next: part 3.]" in second["content"]
    assert len(second["content"]) > 20_000  # a whole part, not cut to the usual tool size
    too_far = model.calls[2]["messages"][-1]["content"][0]
    assert too_far.get("is_error") and f"has {parts} parts" in too_far["content"]


def test_every_file_goes_on_the_cloud_computer_and_scans_are_read_as_pictures(client, person, monkeypatch):
    headers, project, upload = person
    log = {"writes": [], "reads": [], "commands": [], "timeouts": []}
    _sandbox(monkeypatch, log)
    sheet = upload("sales.csv", "region,total\nNorth,120\nSouth,95\n".encode(), "text/csv")
    scan = upload("receipt.pdf", _pdf(["", ""]), "application/pdf")
    job, model = _run(client, headers, project, "Chart sales and check the receipt", [sheet["id"], scan["id"]], [
        [_tool("look_at_image", {"path": "/home/user/input/receipt.pdf", "page": 1}, "l1")],
        [_tool("run_python", {"code": "import pandas as pd; print(pd.read_csv('/home/user/input/sales.csv'))"}, "p1")],
        [_text("North sold the most.")],
    ], monkeypatch)

    files = model.calls[0]["messages"][0]["content"][1]["text"]
    assert "region,total\nNorth,120\nSouth,95" in files and "[2 rows]" in files
    assert 'kind="PDF, 2 pages, scanned (no text layer)"' in files and "look_at_image" in files
    # look_at_image could open the attached scan before any code ran: only that file was copied for it.
    written = [path for path, _ in log["writes"] if path.startswith("/home/user/input/")]
    assert written[0] == "/home/user/input/receipt.pdf"
    # Documents are on the computer too (before, only photos and videos were).
    assert "/home/user/input/sales.csv" in written
    # Documents don't bring the photo-and-video editing guide along.
    assert "Editing photos and videos" not in model.calls[0]["system"]


def test_files_added_in_a_reply_travel_with_that_reply_only(client, person, monkeypatch):
    headers, project, upload = person
    first = upload("plan.md", b"# Plan\nLaunch in May.", "text/markdown")
    job, _ = _run(client, headers, project, "Read my plan", [first["id"]], [[_text("Launch is in May.")]], monkeypatch)
    second = upload("budget.csv", b"item,cost\nAds,500\n", "text/csv")
    model = FakeModel([[_text("Ads cost 500.")]])
    monkeypatch.setattr(agent_loop, "call_model", model)
    replied = client.post(f"/work/jobs/{job['id']}/agent/reply", headers=headers,
                          json={"text": "And the budget?", "document_ids": [first["id"], second["id"]]})
    assert replied.status_code == 200, replied.text
    done = replied.json()
    assert done["status"] == "completed", done.get("error")
    latest = model.calls[0]["messages"][-1]["content"]
    assert latest[0] == {"type": "text", "text": "And the budget?"}
    assert "budget.csv" in latest[1]["text"] and "plan.md" not in latest[1]["text"]
    yours = [e for e in done["agent"]["transcript"] if e["type"] == "user"]
    assert yours[-1]["files"] == ["budget.csv"]


def test_editing_a_message_keeps_its_files_and_others_files_stay_out(client, person, monkeypatch):
    headers, project, upload = person
    doc = upload("notes.txt", b"Meeting moved to Friday.", "text/plain")
    other_headers = _auth(client)[1]
    from billing_support import grant_paid_code
    grant_paid_code(client, other_headers)
    other_project = client.post("/projects", headers=other_headers, json={"name": "Theirs", "description": ""}).json()
    theirs = client.post(f"/files?project_id={other_project['id']}", headers=other_headers,
                         files={"file": ("secret.txt", b"Their private plans", "text/plain")}).json()
    job, model = _run(client, headers, project, "When is the meeting?", [doc["id"], theirs["id"]],
                      [[_text("Friday.")]], monkeypatch)
    files = model.calls[0]["messages"][0]["content"][1]["text"]
    assert "Meeting moved to Friday." in files and "Their private plans" not in files and "secret.txt" not in files

    model = FakeModel([[_text("It's on Friday.")]])
    monkeypatch.setattr(agent_loop, "call_model", model)
    edited = client.post(f"/work/jobs/{job['id']}/agent/retry", headers=headers, json={"text": "What day is the meeting?"})
    assert edited.status_code == 200, edited.text
    if edited.json().get("status") != "completed":
        client.post(f"/work/jobs/{job['id']}/run", headers=headers)
    sent = model.calls[0]["messages"][0]["content"]
    assert sent[0]["text"] == "What day is the meeting?" and "Meeting moved to Friday." in sent[1]["text"]


def test_upload_accepts_more_kinds_and_explains_the_rest(client, person):
    headers, project, upload = person
    upload("data.json", b'{"plan": "pro"}', "application/json")
    upload("main.py", b"print('hi')\n", "text/x-python")
    upload("old.txt", "Caf\xe9 au lait".encode("cp1252"), "text/plain")
    upload("table.tsv", b"a\tb\n1\t2\n", "text/tab-separated-values")
    refused = client.post(f"/files?project_id={project['id']}", headers=headers,
                          files={"file": ("old.doc", b"\xd0\xcf\x11\xe0", "application/msword")})
    assert refused.status_code == 400 and "Excel, PowerPoint" in refused.json()["detail"]


def test_without_files_a_message_is_just_words():
    assert attachments.message_content(None, "x", "hello", []) == "hello"  # type: ignore[arg-type]
    assert attachments.own_text({"role": "user", "content": "hi"}) == "hi"
    assert attachments.own_text({"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": "x"}]}) is None
    assert attachments.own_text({"role": "assistant", "content": "hi"}) is None
    kept = attachments.with_text({"role": "user", "content": [{"type": "text", "text": "a"}, {"type": "text", "text": "<attachments>"}]}, "b")
    assert kept["content"][0]["text"] == "b" and kept["content"][1]["text"] == "<attachments>"
