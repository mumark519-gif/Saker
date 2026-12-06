"""Clone a repo into a project and publish the agent's changes back as a branch."""

import subprocess
import uuid

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.services import gitops

client = TestClient(app)


def _auth_headers() -> dict[str, str]:
    email = f"clone-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/api/auth/register", json={"email": email, "password": "Password123!", "name": "Clone User"})
    login = client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
    csrf = login.headers.get("X-CSRF-Token") or client.cookies.get("csrf_token") or ""
    return {"X-CSRF-Token": csrf}


@pytest.mark.parametrize(
    "raw",
    ["octo/hello", "https://github.com/octo/hello", "https://github.com/octo/hello.git", "github.com/octo/hello/tree/main",
     "git@github.com:octo/hello.git", " octo/hello/ "],
)
def test_parse_github_repo(raw):
    assert gitops.parse_github_repo(raw) == "octo/hello"


@pytest.mark.parametrize("raw", ["", "hello", "https://gitlab.com/a/b", "a/b c", "../etc", "a/.."])
def test_parse_github_repo_rejects(raw):
    with pytest.raises(HTTPException):
        gitops.parse_github_repo(raw)


@pytest.mark.parametrize("bad", ["-x", "a..b", "a b", "ends.", "x.lock", "a;rm"])
def test_branch_names_are_checked(bad):
    with pytest.raises(HTTPException):
        gitops.valid_branch(bad)


def test_auth_header_is_not_saved_in_config():
    args = gitops._auth_args("secret-token")
    assert args[0] == "-c" and "extraheader" in args[1] and "secret-token" not in args[1]
    assert gitops._auth_args(None) == []


def test_clone_endpoint_creates_project_and_reuses_it(monkeypatch):
    calls = []

    def fake_clone(project_id, repo, branch, token, **_kw):
        calls.append((repo, branch, token))
        return {"branch": "main", "files": 3}

    monkeypatch.setattr(gitops, "clone", fake_clone)
    headers = _auth_headers()
    r = client.post("/api/github/clone", json={"repo": "https://github.com/octo/hello"}, headers=headers)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["repo"] == "octo/hello" and data["branch"] == "main" and data["existing"] is False
    assert calls == [("octo/hello", None, None)]
    proj = client.get(f"/api/projects/{data['project_id']}", headers=headers).json()
    assert proj["github_repo"] == "octo/hello" and proj["name"] == "hello"
    again = client.post("/api/github/clone", json={"repo": "octo/hello"}, headers=headers).json()
    assert again["existing"] is True and again["project_id"] == data["project_id"]
    assert len(calls) == 1


def test_clone_failure_removes_the_project(monkeypatch):
    def boom(*_a, **_k):
        raise HTTPException(status_code=404, detail="Couldn't open that repository.")

    monkeypatch.setattr(gitops, "clone", boom)
    headers = _auth_headers()
    r = client.post("/api/github/clone", json={"repo": "octo/missing"}, headers=headers)
    assert r.status_code == 404
    assert all(p["github_repo"] != "octo/missing" for p in client.get("/api/projects", headers=headers).json())


def _git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def test_publish_commits_and_pushes_a_branch(tmp_path, monkeypatch):
    remote = tmp_path / "remote.git"
    seed = tmp_path / "seed"
    work = tmp_path / "work"
    _git(tmp_path, "init", "--bare", "-b", "main", str(remote))
    seed.mkdir()
    _git(seed, "init", "-b", "main")
    _git(seed, "config", "user.email", "t@t")
    _git(seed, "config", "user.name", "t")
    (seed / "app.py").write_text("print('v1')\n")
    _git(seed, "add", "-A")
    _git(seed, "commit", "-m", "first")
    _git(seed, "push", str(remote), "main")
    _git(tmp_path, "clone", str(remote), str(work))
    _git(work, "config", "user.email", "agent@saker.llc")
    _git(work, "config", "user.name", "Saker")
    monkeypatch.setattr(gitops, "project_root", lambda _pid: work)

    pid = uuid.uuid4()
    with pytest.raises(HTTPException):  # nothing changed yet
        gitops.publish(pid, branch="saker/fix", message="Fix", token="t")

    (work / "app.py").write_text("print('v2')\n")
    (work / "new.txt").write_text("added\n")
    out = gitops.publish(pid, branch="saker/fix", message="Fix the greeting", token="t")
    assert out["branch"] == "saker/fix" and len(out["sha"]) == 40
    assert _git(remote, "log", "-1", "--format=%s", "saker/fix") == "Fix the greeting"
    assert "new.txt" in _git(remote, "ls-tree", "--name-only", "saker/fix")
    # follow-up change lands on the same branch
    (work / "app.py").write_text("print('v3')\n")
    gitops.publish(pid, branch="saker/fix", message="Follow-up", token="t")
    assert _git(remote, "rev-list", "--count", "saker/fix") == "3"
    assert _git(remote, "log", "-1", "--format=%s", "main") == "first"
