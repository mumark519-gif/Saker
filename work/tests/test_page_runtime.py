"""Pages that do things: window.saker.ask (owner's preview only) and window.saker.storage (shared links read only)."""
from __future__ import annotations

import json

from auth_support import _auth
from test_agent_loop import _project

from app.services import agent_loop, page_runtime

APP = "<!doctype html><html><head><title>Quiz</title></head><body><script>document.title='x'</script></body></html>"


def _page(client, headers):
    project = _project(client, headers)
    made = client.post("/artifacts/editable", headers=headers, json={
        "title": "Quiz", "kind": "website", "project_id": project["id"], "content": APP}).json()
    preview = client.post(f"/artifacts/editable/{made['id']}/preview", headers=headers).json()["path"]
    shared = client.post(f"/artifacts/editable/{made['id']}/share", headers=headers, json={"on": True}).json()["share_path"]
    return made, preview, "/api/v1/public/pages/" + shared.rsplit("/", 1)[1]


def _post(client, url, body):
    return client.post(url, content=json.dumps(body), headers={"Content-Type": "text/plain", "Origin": "null"})


def test_pages_get_the_saker_sdk_before_their_own_scripts(client):
    _, headers = _auth(client)
    _, preview, shared = _page(client, headers)
    for url in (preview, shared):
        html = client.get(url).text
        assert "window.saker" in html and html.index("window.saker") < html.index("document.title='x'")


def test_page_ai_answers_on_the_owners_preview_and_counts_usage(client, monkeypatch):
    _, headers = _auth(client)
    _, preview, shared = _page(client, headers)
    seen, reported = [], []

    def fake_model(**kwargs):
        seen.append(kwargs)
        return {"content": [{"type": "text", "text": '{"question": "2+2?"}'}], "input_tokens": 100, "output_tokens": 20}

    monkeypatch.setattr(agent_loop, "call_model", fake_model)
    monkeypatch.setattr("app.enterprise.billing.shared.report_usage", lambda db, u, cost, key, meta=None: reported.append(cost))
    answer = _post(client, f"{preview}/ai", {"prompt": "Make one quiz question as JSON", "system": "Kids quiz"})
    assert answer.status_code == 200, answer.text
    assert answer.json() == {"text": '{"question": "2+2?"}'}
    assert answer.headers["access-control-allow-origin"] == "*"
    assert seen[0]["model"] == page_runtime.AI_MODEL and seen[0]["tools"] == [] and "Kids quiz" in seen[0]["system"]
    assert reported and reported[0] > 0

    # A shared link can't spend the owner's plan.
    refused = _post(client, f"{shared}/ai", {"prompt": "hi"})
    assert refused.status_code == 403 and "owner" in refused.json()["detail"]
    assert _post(client, f"{preview}/ai", {"prompt": "  "}).status_code == 422
    assert _post(client, "/api/v1/public/pages/nope-nope-nope-nope/ai", {"prompt": "hi"}).status_code == 404

    # A busy page is slowed down.
    monkeypatch.setattr(page_runtime, "AI_PER_HOUR", 1)
    page_runtime._calls.clear()
    assert _post(client, f"{preview}/ai", {"prompt": "one"}).status_code == 200
    assert _post(client, f"{preview}/ai", {"prompt": "two"}).status_code == 429


def test_page_storage_is_per_page_and_shared_links_only_read(client):
    _, headers = _auth(client)
    _, preview, shared = _page(client, headers)
    assert client.get(f"{preview}/data/scores").json() == {"value": None}
    assert _post(client, f"{preview}/data/scores", {"value": '{"ana": 3}'}).json() == {"ok": True}
    assert _post(client, f"{preview}/data/name", {"value": "Spring quiz"}).status_code == 200
    assert client.get(f"{preview}/data/scores").json() == {"value": '{"ana": 3}'}
    assert client.get(f"{preview}/data").json() == {"keys": ["name", "scores"]}
    # Visitors to the shared link see the saved data but can't change it.
    assert client.get(f"{shared}/data/scores").json() == {"value": '{"ana": 3}'}
    assert _post(client, f"{shared}/data/scores", {"value": "hacked"}).status_code == 403
    assert _post(client, f"{preview}/data/name", {"remove": True}).status_code == 200
    assert client.get(f"{preview}/data").json() == {"keys": ["scores"]}
    assert _post(client, f"{preview}/data/big", {"value": "x" * (page_runtime.MAX_VALUE + 1)}).status_code == 413
    # Another page doesn't see it.
    _, other_preview, _ = _page(client, headers)
    assert client.get(f"{other_preview}/data").json() == {"keys": []}
