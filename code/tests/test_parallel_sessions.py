"""Parallel sessions: copies of a project on their own branch, so several agents work at once."""
import subprocess
import uuid

from fastapi.testclient import TestClient

from app.main import app
from app.services import files, gitops, parallel

client = TestClient(app)


def _auth_headers() -> dict[str, str]:
    email = f"par-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/api/auth/register", json={"email": email, "password": "Password123!", "name": "Par User"})
    login = client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
    return {"X-CSRF-Token": login.headers.get("X-CSRF-Token") or client.cookies.get("csrf_token") or ""}


def _project(headers, name="Shop"):
    r = client.post("/api/projects", json={"name": name, "description": ""}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _git(project_id, *args):
    return subprocess.run(["git", *args], cwd=files.project_root(uuid.UUID(project_id)), capture_output=True, text=True)


def test_git_project_sessions_are_separate_copies_on_their_own_branch():
    headers = _auth_headers()
    main = _project(headers)
    pid = uuid.UUID(main["id"])
    files.write_file(pid, "app.py", "print('hi')\n")
    gitops.init_repo(pid)
    _git(main["id"], "config", "user.email", "t@example.com")
    _git(main["id"], "config", "user.name", "T")
    _git(main["id"], "add", "-A")
    _git(main["id"], "commit", "-qm", "first")
    _git(main["id"], "remote", "add", "origin", "https://github.com/octo/shop.git")

    a = client.post(f"/api/projects/{main['id']}/sessions", json={"name": "Dark mode"}, headers=headers)
    b = client.post(f"/api/projects/{main['id']}/sessions", json={}, headers=headers)
    assert a.status_code == 200 and b.status_code == 200, (a.text, b.text)
    a, b = a.json(), b.json()
    assert a["parent_project_id"] == main["id"] and a["name"] == "Shop · Dark mode" and b["name"] == "Shop · Session 2"

    # Each has the code, on its own branch, with the same GitHub remote.
    assert files.read_file(uuid.UUID(a["id"]), "app.py") == "print('hi')\n"
    branch = _git(a["id"], "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    assert branch.startswith("saker/dark-mode-")
    assert _git(a["id"], "remote", "get-url", "origin").stdout.strip() == "https://github.com/octo/shop.git"

    # Changes in one session don't touch the project or the other session.
    files.write_file(uuid.UUID(a["id"]), "app.py", "print('dark')\n")
    files.write_file(uuid.UUID(a["id"]), "theme.css", "body{background:#000}\n")
    assert files.read_file(pid, "app.py") == "print('hi')\n"
    assert files.read_file(uuid.UUID(b["id"]), "app.py") == "print('hi')\n"

    listed = client.get(f"/api/projects/{main['id']}/sessions", headers=headers).json()["sessions"]
    by_id = {s["id"]: s for s in listed}
    assert by_id[a["id"]]["changed_files"] == 2 and by_id[a["id"]]["branch"] == branch and not by_id[a["id"]]["running"]
    assert by_id[b["id"]]["changed_files"] == 0

    # No sessions of sessions.
    assert client.post(f"/api/projects/{a['id']}/sessions", json={}, headers=headers).status_code == 400

    # Deleting a session leaves the project as it was.
    assert client.delete(f"/api/projects/{a['id']}", headers=headers).status_code == 200
    assert files.read_file(pid, "app.py") == "print('hi')\n"

    # Others can't see or start them (signing in as someone else switches the test client's session).
    other = _auth_headers()
    assert client.get(f"/api/projects/{main['id']}/sessions", headers=other).status_code == 404
    assert client.post(f"/api/projects/{main['id']}/sessions", json={}, headers=other).status_code == 404


def test_plain_projects_are_copied_and_sessions_are_limited(monkeypatch):
    headers = _auth_headers()
    main = _project(headers, "Notes")
    pid = uuid.UUID(main["id"])
    files.write_file(pid, "notes/todo.md", "- ship it\n")
    files.write_file(pid, "node_modules/big/index.js", "x")
    s = client.post(f"/api/projects/{main['id']}/sessions", json={"name": "Try"}, headers=headers).json()
    assert files.read_file(uuid.UUID(s["id"]), "notes/todo.md") == "- ship it\n"
    assert not (files.project_root(uuid.UUID(s["id"])) / "node_modules").exists()

    monkeypatch.setattr(parallel, "MAX_SESSIONS", 1)
    assert client.post(f"/api/projects/{main['id']}/sessions", json={}, headers=headers).status_code == 403
