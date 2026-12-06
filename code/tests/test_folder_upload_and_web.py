"""Upload a folder into a project, and let agents read public web pages safely."""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.agent.tools import execute_tool, tool_specs
from app.main import app
from app.services import files as file_service
from app.services import webfetch

client = TestClient(app)


def _auth_headers() -> dict[str, str]:
    email = f"up-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/api/auth/register", json={"email": email, "password": "Password123!", "name": "Up"})
    login = client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
    return {"X-CSRF-Token": login.headers.get("X-CSRF-Token") or client.cookies.get("csrf_token") or ""}


def test_upload_folder_keeps_paths_and_bytes():
    headers = _auth_headers()
    pid = client.post("/api/projects", json={"name": "shop", "description": ""}, headers=headers).json()["id"]
    png = bytes([0x89, 0x50, 0x4E, 0x47, 0, 1, 2, 255])
    files = [
        ("files", ("app.py", b"print('hi')\n", "text/plain")),
        ("files", ("logo.png", png, "image/png")),
        ("files", ("x.js", b"junk", "text/plain")),
        ("files", ("evil", b"nope", "text/plain")),
    ]
    data = {"paths": ["src/app.py", "assets/logo.png", "node_modules/x.js", "../../evil"]}
    r = client.post(f"/api/projects/{pid}/import", files=files, data=data, headers=headers)
    assert r.status_code in (200, 400), r.text
    if r.status_code == 400:  # a path outside the project stops the batch
        assert "Path" in r.json()["detail"] or "path" in r.json()["detail"].lower()
        data["paths"][3] = "docs/ok.txt"
        r = client.post(f"/api/projects/{pid}/import", files=files, data=data, headers=headers)
    assert r.json() == {"written": 3, "skipped": 1}
    root = file_service.project_root(uuid.UUID(pid))
    assert (root / "src/app.py").read_text() == "print('hi')\n"
    assert (root / "assets/logo.png").read_bytes() == png
    assert not (root / "node_modules").exists()


def test_fetch_url_is_offered_and_blocks_private_addresses():
    assert "fetch_url" in {t["name"] for t in tool_specs()}
    for url in ["http://127.0.0.1:8000/", "http://localhost/admin", "http://169.254.169.254/latest/meta-data", "file:///etc/passwd", "ftp://x.com"]:
        out = execute_tool(uuid.uuid4(), "fetch_url", {"url": url})
        assert out["ok"] is False and out["error"]


def test_html_to_text_drops_scripts_and_keeps_structure():
    title, text = webfetch.html_to_text(
        "<html><head><title>Docs</title><style>x{}</style></head><body><h1>Install</h1><script>alert(1)</script>"
        "<p>Run <code>npm i</code>.</p><ul><li>One</li><li>Two</li></ul></body></html>"
    )
    assert title == "Docs"
    assert "alert" not in text and "x{}" not in text
    assert "Install" in text and "npm i" in text and "- One" in text


def test_redirect_to_private_address_is_refused(monkeypatch):
    import httpx

    def handler(request):
        return httpx.Response(302, headers={"location": "http://127.0.0.1/secret"})

    real_client = httpx.Client
    monkeypatch.setattr(webfetch, "_check_public", lambda url: None if "example.com" in url else (_ for _ in ()).throw(webfetch.FetchError("private")))
    monkeypatch.setattr(webfetch.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **{k: v for k, v in kw.items() if k != "transport"}))
    with pytest.raises(webfetch.FetchError):
        webfetch.fetch("https://example.com/start")


def test_web_search_only_offered_with_a_key_and_returns_results(monkeypatch):
    import httpx

    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "tavily_api_key", "")
    assert "web_search" not in {t["name"] for t in tool_specs()}
    assert execute_tool(uuid.uuid4(), "web_search", {"query": "x"})["ok"] is False

    monkeypatch.setattr(settings, "tavily_api_key", "tvly-test")
    assert "web_search" in {t["name"] for t in tool_specs()}

    def fake_post(url, json=None, timeout=None):  # noqa: A002
        assert url.endswith("/search") and json["query"] == "fastapi lifespan"
        return httpx.Response(200, json={"answer": "Use lifespan.", "results": [{"title": "Lifespan", "url": "https://fastapi.tiangolo.com/advanced/events/", "content": "Lifespan events"}]})

    monkeypatch.setattr(webfetch.httpx, "post", fake_post)
    out = execute_tool(uuid.uuid4(), "web_search", {"query": "fastapi lifespan"})
    assert out["ok"] and out["results"][0]["url"].startswith("https://fastapi") and out["answer"]
