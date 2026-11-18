from __future__ import annotations

import io
import uuid

from fastapi.testclient import TestClient

from app.main import app
from app.services import files as file_service
from app.services import gitops


client = TestClient(app)


def _auth_headers() -> dict[str, str]:
    email = f"git_{uuid.uuid4().hex[:8]}@example.com"
    client.post("/api/auth/register", json={"email": email, "password": "Password123!", "name": "Git User"})
    login = client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
    assert login.status_code == 200
    csrf = login.headers.get("X-CSRF-Token") or client.cookies.get("csrf_token") or ""
    return {"X-CSRF-Token": csrf}


def test_git_init_status_commit_flow():
    headers = _auth_headers()
    proj = client.post("/api/projects", json={"name": "Git Proj", "description": ""}, headers=headers)
    assert proj.status_code == 200
    pid = proj.json()["id"]

    st = client.get(f"/api/projects/{pid}/git/status", headers=headers)
    assert st.status_code == 200
    assert st.json()["is_repo"] is False

    init = client.post(f"/api/projects/{pid}/git/init", headers=headers)
    assert init.status_code == 200
    assert init.json()["ok"] is True

    # Ensure there is something to commit
    file_service.write_file(uuid.UUID(pid), "note.txt", "hello git\n")
    add = client.post(f"/api/projects/{pid}/git/add", json={"paths": None}, headers=headers)
    assert add.status_code == 200
    commit = client.post(f"/api/projects/{pid}/git/commit", json={"message": "initial"}, headers=headers)
    # git may be missing on some CI hosts
    if commit.status_code == 503:
        assert "git" in commit.json()["detail"].lower()
        return
    assert commit.status_code == 200
    assert commit.json()["sha"]
    log = client.get(f"/api/projects/{pid}/git/log", headers=headers)
    assert log.status_code == 200
    assert any(c["subject"] == "initial" for c in log.json()["commits"])


def test_upload_to_project():
    headers = _auth_headers()
    proj = client.post("/api/projects", json={"name": "Up Proj", "description": ""}, headers=headers)
    pid = proj.json()["id"]
    files = {"file": ("hello.txt", io.BytesIO(b"upload-bytes"), "text/plain")}
    data = {"project_id": pid}
    # TestClient multipart: drop Content-Type so boundary is set; keep CSRF
    res = client.post("/api/uploads", headers=headers, files=files, data=data)
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["name"] == "hello.txt"
    assert ".kernel/uploads/" in body["path"]
    content = file_service.read_file(uuid.UUID(pid), body["path"])
    assert content == "upload-bytes"


def test_gitops_helpers_without_repo(tmp_path, monkeypatch):
    pid = uuid.uuid4()

    def fake_root(_):
        root = tmp_path / str(pid)
        root.mkdir(parents=True, exist_ok=True)
        return root

    monkeypatch.setattr(file_service, "project_root", fake_root)
    monkeypatch.setattr(gitops, "project_root", fake_root)
    assert gitops.is_repo(pid) is False
    st = gitops.status(pid)
    assert st["is_repo"] is False
