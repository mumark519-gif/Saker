"""Comments on artifacts: comment on a part, reply, resolve; ask Saker and it changes the document and replies."""
from __future__ import annotations

from auth_support import _auth
from test_agent_loop import FakeModel, _project, _text, _tool
from test_editable_artifacts import _other_auth

from app.services import agent_loop


def _doc(client, headers):
    project = _project(client, headers)
    created = client.post("/artifacts/editable", headers=headers, json={
        "title": "Launch plan", "kind": "document", "project_id": project["id"],
        "content": "# Launch plan\n\nWe launch in spring.\n\nBudget: $5,000."})
    assert created.status_code == 201, created.text
    return created.json()


def test_comments_threads_and_resolving(client):
    _, headers = _auth(client)
    doc = _doc(client, headers)
    base = f"/artifacts/editable/{doc['id']}/comments"
    first = client.post(base, headers=headers, json={"body": "Is this date firm?", "quote": "We launch in spring."})
    assert first.status_code == 201, first.text
    root = first.json()
    assert root["quote"] == "We launch in spring." and root["version"] == 1 and not root["working"]
    reply = client.post(base, headers=headers, json={"body": "Yes, March.", "parent_id": root["id"]}).json()
    nested = client.post(base, headers=headers, json={"body": "Ok", "parent_id": reply["id"]}).json()
    assert reply["parent_id"] == root["id"] and nested["parent_id"] == root["id"]  # one level deep
    assert client.post(base, headers=headers, json={"body": "  "}).status_code == 422

    # Resolving a reply resolves its thread.
    assert client.patch(f"{base}/{reply['id']}", headers=headers, json={"resolved": True}).json()["resolved"] is True
    listed = client.get(base, headers=headers).json()["comments"]
    assert [c["resolved"] for c in listed if c["id"] == root["id"]] == [True]

    # Only the owner sees or changes them.
    other = _other_auth(client)
    assert client.get(base, headers=other).status_code == 404
    assert client.post(base, headers=other, json={"body": "hi"}).status_code == 404
    assert client.delete(f"{base}/{root['id']}", headers=other).status_code == 404

    # Deleting a thread deletes its replies.
    assert client.delete(f"{base}/{root['id']}", headers=headers).status_code == 204
    assert client.get(base, headers=headers).json()["comments"] == []


def test_ask_saker_in_a_comment_changes_the_document_and_replies(client, monkeypatch):
    _, headers = _auth(client)
    doc = _doc(client, headers)
    base = f"/artifacts/editable/{doc['id']}/comments"
    asked = client.post(base, headers=headers, json={
        "body": "Make the budget $8,000", "quote": "Budget: $5,000.", "ask_saker": True})
    assert asked.status_code == 201, asked.text
    comment = asked.json()
    assert comment["job_id"] and comment["working"]

    model = FakeModel([
        [_tool("edit_document", {"id": doc["id"], "find": "Budget: $5,000.", "replace": "Budget: $8,000."}, "e1")],
        [_text("Changed the budget to $8,000.")],
    ])
    monkeypatch.setattr(agent_loop, "call_model", model)
    goal = model.calls == [] and client.get(f"/work/jobs/{comment['job_id']}", headers=headers).json()["goal"]
    assert "Budget: $5,000." in goal and doc["id"] in goal and "edit_document" in goal
    ran = client.post(f"/work/jobs/{comment['job_id']}/run", headers=headers).json()
    assert ran["status"] == "completed", ran.get("error")

    after = client.get(f"/artifacts/editable/{doc['id']}", headers=headers).json()
    assert "Budget: $8,000." in after["content"] and after["current_version"] == 2
    comments = client.get(base, headers=headers).json()["comments"]
    replies = [c for c in comments if c["parent_id"] == comment["id"]]
    assert len(replies) == 1 and replies[0]["author"] == "saker" and replies[0]["body"] == "Changed the budget to $8,000."
    assert replies[0]["version"] == 2
    assert not [c for c in comments if c["id"] == comment["id"]][0]["working"]
    # Listing again doesn't post the reply twice.
    assert len([c for c in client.get(base, headers=headers).json()["comments"] if c["parent_id"] == comment["id"]]) == 1
