"""What Claude has, Saker has: project instructions, styles, Research mode, private chats, past-chat search,
artifacts you can edit, preview and share as real pages."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from auth_support import _auth
from billing_support import grant_paid_code
from test_media_editing import _tool

from app.database import SessionLocal
from app.models import WorkJob
from app.services import agent_loop, artifact_pages


class Model:
    def __init__(self, *turns):
        self.turns, self.calls = list(turns), []

    def __call__(self, **kw):
        self.calls.append(kw)
        blocks = self.turns.pop(0) if self.turns else [{"type": "text", "text": "Done."}]
        for b in blocks:
            if b["type"] == "text":
                kw["on_text"](b["text"])
        return {"content": blocks, "stop_reason": "end_turn", "input_tokens": 10, "output_tokens": 10}


def _paid(client):
    _, headers = _auth(client)
    grant_paid_code(client, headers)
    project = client.post("/projects", headers=headers, json={"name": "Rise Bakery", "description": ""}).json()
    return headers, project


def _run(client, headers, project, monkeypatch, model, goal="Hello", **extra):
    monkeypatch.setattr(agent_loop, "call_model", model)
    job = client.post("/work/jobs", headers=headers, json={"project_id": project["id"], "goal": goal, "engine": "agent", **extra}).json()
    return client.post(f"/work/jobs/{job['id']}/run", headers=headers).json()


def test_project_instructions_style_and_research_reach_saker(client, monkeypatch):
    headers, project = _paid(client)
    saved = client.patch(f"/projects/{project['id']}", headers=headers, json={"instructions": "Prices in rupees. Warm tone."})
    assert saved.status_code == 200 and saved.json()["instructions"] == "Prices in rupees. Warm tone."
    model = Model()
    done = _run(client, headers, project, monkeypatch, model, style="concise", research=True)
    assert client.get(f"/work/jobs/{done['id']}", headers=headers).json()["agent"]["private"] is False
    system = model.calls[0]["system"]
    assert "Prices in rupees. Warm tone." in system and "Style: concise" in system and "Research mode is on" in system
    # The next message without Research is a normal one again; the style stays for the chat.
    model2 = Model()
    monkeypatch.setattr(agent_loop, "call_model", model2)
    client.post(f"/work/jobs/{done['id']}/agent/reply", headers=headers, json={"text": "Thanks"})
    assert "Research mode is on" not in model2.calls[0]["system"] and "Style: concise" in model2.calls[0]["system"]


def test_private_chats_stay_out_of_history_and_memory_and_are_deleted(client, monkeypatch):
    headers, project = _paid(client)
    model = Model()
    done = _run(client, headers, project, monkeypatch, model, goal="A private question", incognito=True)
    names = [t["name"] for t in model.calls[0]["tools"]]
    assert "remember" not in names and "search_past_chats" not in names
    assert done["id"] not in [j["id"] for j in client.get("/work/jobs", headers=headers).json()["jobs"]]
    opened = client.get(f"/work/jobs/{done['id']}", headers=headers)
    assert opened.status_code == 200  # still open while in use
    assert opened.json()["agent"]["private"] is True  # the app keeps no unsent draft of it on the device
    with SessionLocal() as db:
        db.get(WorkJob, done["id"]).updated_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=25)
        db.commit()
        assert agent_loop.purge_private(db) == 1
        assert db.get(WorkJob, done["id"]) is None


def test_saker_finds_what_you_talked_about_before(client, monkeypatch):
    headers, project = _paid(client)
    _run(client, headers, project, monkeypatch, Model([{"type": "text", "text": "We chose the Maison Noir name, black and gold."}]),
         goal="Name ideas for my perfume brand")
    _run(client, headers, project, monkeypatch, Model(), goal="Something else entirely")
    model = Model([_tool("search_past_chats", {"query": "perfume brand name"}, "p1")])
    _run(client, headers, project, monkeypatch, model, goal="What name did we pick for the perfume brand?")
    found = str(model.calls[1]["messages"][-1])
    assert "Maison Noir" in found and "Something else" not in found


def test_websites_preview_edit_and_share_as_real_pages(client, monkeypatch):
    headers, project = _paid(client)
    page = "<!doctype html><html><body><h1>Maison Noir</h1><script>document.title='x'</script></body></html>"
    model = Model([_tool("create_document", {"title": "Maison Noir", "kind": "website", "content": page}, "c1")])
    done = _run(client, headers, project, monkeypatch, model, goal="Build my perfume site")
    told = str(model.calls[1]["messages"][-1])
    assert "/api/v1/public/pages/pv." in told  # Saker can open its own preview to check it
    artifact = next(e for e in done["agent"]["transcript"] if e["type"] == "artifact")
    # Edit in place: a new version, not a new document.
    model = Model([_tool("edit_document", {"id": artifact["id"], "find": "<h1>Maison Noir</h1>", "replace": "<h1>Maison Noir Paris</h1>"}, "e1")])
    monkeypatch.setattr(agent_loop, "call_model", model)
    client.post(f"/work/jobs/{done['id']}/agent/reply", headers=headers, json={"text": "Add Paris to the name"})
    current = client.get(f"/artifacts/editable/{artifact['id']}", headers=headers).json()
    assert current["current_version"] == 2 and "Maison Noir Paris" in current["content"]
    # Private preview: a signed link that works for a while, runs in a sandbox.
    path = client.post(f"/artifacts/editable/{artifact['id']}/preview", headers=headers).json()["path"]
    shown = client.get(path.replace("/api", "", 1))
    assert shown.status_code == 200 and "Maison Noir Paris" in shown.text
    assert shown.headers["content-security-policy"].startswith("sandbox") and shown.headers["x-frame-options"] == "SAMEORIGIN"
    assert client.get(f"/v1/public/pages/pv.{artifact['id']}.9999999999.forged").status_code == 404
    # Share a link anyone can open; turn it off and it stops working.
    shared = client.post(f"/artifacts/editable/{artifact['id']}/share", headers=headers, json={"on": True}).json()
    token = shared["share_path"].split("/p/")[1]
    assert client.get(f"/v1/public/pages/{token}").status_code == 200
    _, stranger = _auth(client)
    assert client.post(f"/artifacts/editable/{artifact['id']}/share", headers=stranger, json={"on": True}).status_code == 404
    client.post(f"/artifacts/editable/{artifact['id']}/share", headers=headers, json={"on": False})
    assert client.get(f"/v1/public/pages/{token}").status_code == 404


def test_documents_render_as_clean_pages():
    class Row:
        kind, title, content = "report", "Q4 <Report>", "# Sales\n\n| A | B |\n|---|---|\n| 1 | 2 |"
    html = artifact_pages.render(Row())
    assert "<table>" in html and "Q4 &lt;Report&gt;" in html
    assert artifact_pages.resolve(None, "pv.x.1.bad") is None  # type: ignore[arg-type]
