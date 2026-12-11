"""Code review: reviewers in parallel, a checker that keeps what's real, inline comments on GitHub."""
import json
import uuid

import pytest
from fastapi.testclient import TestClient

from app.ai.adapters import CompletionResult
from app.main import app
from app.services import code_review

client = TestClient(app)

PATCH = "@@ -1,3 +1,4 @@\n def total(items):\n-    return sum(items)\n+    s = 0\n+    for i in range(len(items) - 1):\n+        s += items[i]\n     return s"


def _auth_headers() -> dict[str, str]:
    email = f"rev-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/api/auth/register", json={"email": email, "password": "Password123!", "name": "Rev User"})
    login = client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
    return {"X-CSRF-Token": login.headers.get("X-CSRF-Token") or client.cookies.get("csrf_token") or ""}


def test_diffs_get_new_file_line_numbers():
    text, lines = code_review.annotate(PATCH)
    assert "    2 +     s = 0" in text and "      -     return sum(items)" in text and "    5       return s" in text
    assert lines == {1, 2, 3, 4, 5}


@pytest.fixture
def github(monkeypatch):
    posted = []

    class Resp:
        def __init__(self, code, data):
            self.status_code, self._data = code, data

        def json(self):
            return self._data

    class Client:
        def __init__(self, **_kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False

        def get(self, url, headers=None, params=None):
            if url.endswith("/pulls/7"):
                return Resp(200, {"title": "Faster total", "body": "Rewrites total()", "head": {"sha": "abc123"}})
            if url.endswith("/pulls/7/files"):
                return Resp(200, [{"filename": "calc.py", "status": "modified", "patch": PATCH},
                                  {"filename": "package-lock.json", "status": "modified", "patch": "@@ -1 +1 @@\n-a\n+b"}])
            return Resp(404, {})

        def post(self, url, headers=None, json=None):
            posted.append((url, json))
            return Resp(200, {"html_url": "https://github.com/octo/shop/pull/7#pullrequestreview-1"})

    monkeypatch.setattr(code_review.httpx, "Client", Client)
    monkeypatch.setattr(code_review, "_token", lambda db, uid: "gh-token")
    monkeypatch.setattr(code_review, "launch", lambda rid, model, pr: code_review.run(rid, model, pr))  # run inline
    return posted


def test_reviewers_check_and_post_inline(github, monkeypatch):
    seen = []

    async def fake_complete(model_id, messages, tools=None):
        system = messages[0]["content"]
        seen.append(system)
        if system.startswith("You check"):
            assert "Findings to check" in messages[1]["content"]
            text = json.dumps({"keep": [{"id": 0, "severity": "important", "title": "Skips the last item",
                                         "body": "range(len(items) - 1) never adds the last item.", "suggestion": "Use range(len(items))."}],
                               "summary": "Rewrites total() with a loop that drops the last item."})
        elif "bugs:" in system:
            text = json.dumps({"findings": [{"path": "calc.py", "line": 3, "severity": "important", "title": "Off by one",
                                             "body": "Last item skipped", "suggestion": "range(len(items))"}]})
        else:
            text = json.dumps({"findings": [{"path": "calc.py", "line": 99, "severity": "nit", "title": "Style", "body": "meh"}]})
        return CompletionResult(text=text, model_id="m", tokens_in=100, tokens_out=50, provider="anthropic", tool_calls=[])

    monkeypatch.setattr("app.ai.adapters.complete_with_fallback", fake_complete)
    monkeypatch.setattr("app.services.credits.debit_usage", lambda *a, **k: None)
    headers = _auth_headers()
    r = client.post("/api/reviews", json={"url": "https://github.com/octo/shop/pull/7", "depth": "standard", "post": True}, headers=headers)
    assert r.status_code == 200, r.text
    review = client.get(f"/api/reviews/{r.json()['id']}", headers=headers).json()
    assert review["status"] == "done", review.get("error")
    assert len([s for s in seen if s.startswith("You review")]) == 3 and seen[-1].startswith("You check")
    assert review["counts"] == {"important": 1, "pre_existing": 0, "nit": 0}
    assert review["findings"][0]["title"] == "Skips the last item" and review["findings"][0]["line"] == 3
    url, body = github[-1]
    assert url.endswith("/repos/octo/shop/pulls/7/reviews") and body["commit_id"] == "abc123" and body["event"] == "COMMENT"
    assert body["comments"] == [{"path": "calc.py", "line": 3, "side": "RIGHT",
                                 "body": "**Important: Skips the last item**\n\nrange(len(items) - 1) never adds the last item.\n\n**Fix:** Use range(len(items))."}]
    assert review["review_url"].endswith("pullrequestreview-1")
    # The lock file wasn't reviewed.
    assert all("package-lock" not in s for s in seen)
    listed = client.get("/api/reviews", headers=headers).json()["reviews"]
    assert listed[0]["id"] == review["id"]


def test_bad_links_and_other_people(github):
    headers = _auth_headers()
    assert client.post("/api/reviews", json={"url": "https://github.com/octo/shop/issues/7"}, headers=headers).status_code == 400
    assert client.post("/api/reviews", json={"url": "https://github.com/octo/shop/pull/8"}, headers=headers).status_code == 404
    assert client.get(f"/api/reviews/{uuid.uuid4()}", headers=headers).status_code == 404
