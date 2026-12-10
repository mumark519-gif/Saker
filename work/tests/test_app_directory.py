"""Saker finds apps to connect, like Claude's connector directory."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import httpx
from auth_support import _auth
from test_agent_loop import FakeModel, _start, _text, _tool

from app.services import agent_loop, app_directory

ROOT = Path(__file__).resolve().parents[1]


def test_catalog_copy_matches_the_apps_page():
    import shutil

    import pytest

    if not shutil.which("node"):
        pytest.skip("node isn't installed here")
    script = ("import('./frontend/src/lib/connectors.ts').then(m => console.log(JSON.stringify(m.CONNECTOR_APPS.map("
              "a => ({id: a.id, name: a.name, url: a.url, transport: a.transport, category: a.category, blurb: a.blurb})))))")
    out = subprocess.run(["node", "--experimental-strip-types", "-e", script], cwd=ROOT, capture_output=True, text=True, check=True)
    assert json.loads(out.stdout) == app_directory.catalog(), "Regenerate app/services/connector_catalog.json from connectors.ts"


def test_reviewed_apps_come_first_and_the_directory_fills_in(monkeypatch):
    def registry(request):
        assert request.url.params["search"] == "notion pages"
        return httpx.Response(200, json={"servers": [
            {"server": {"name": "com.example/notion", "description": "Notion pages", "remotes": [{"type": "streamable-http", "url": "https://mcp.example.com/notion"}]}},
            {"server": {"name": "com.local/notion", "description": "Runs on your machine", "packages": [{"registryType": "npm"}]}},
            {"server": {"name": "com.tpl/notion", "description": "Templated", "remotes": [{"type": "streamable-http", "url": "https://{tenant}.example.com"}]}},
        ]})

    real = httpx.get
    monkeypatch.setattr(app_directory.httpx, "get", lambda url, **kw: httpx.Client(transport=httpx.MockTransport(registry)).get(url, **kw)
                        if "modelcontextprotocol" in url else real(url, **kw))
    found = app_directory.find("notion pages")
    assert found[0]["source"] == "saker" and found[0]["id"] == "notion"
    assert [a["url"] for a in found if a["source"] == "directory"] == ["https://mcp.example.com/notion"]
    assert app_directory.find("notion pages", connected={"notion"})[0]["source"] == "directory"


def test_saker_offers_an_app_card_and_stops(client, monkeypatch):
    monkeypatch.setattr(app_directory, "search_registry", lambda q: [])
    model = FakeModel([[_tool("find_app", {"query": "linear issues"})], [_text("Connect Linear and I can file the bug for you.")]])
    monkeypatch.setattr(agent_loop, "call_model", model)
    _, headers = _auth(client)
    job = _start(client, headers, "File this bug in our issue tracker")
    assert job["status"] == "completed", job.get("error")
    step = next(e for e in job["agent"]["transcript"] if e.get("tool") == "find_app")
    assert step["label"] == "Looked for an app" and step["apps"][0]["id"] == "linear" and step["apps"][0]["source"] == "saker"
