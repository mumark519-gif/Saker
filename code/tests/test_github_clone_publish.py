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


def test_switch_branch_fetches_and_checks_out(tmp_path, monkeypatch):
    remote, seed, work = tmp_path / "r.git", tmp_path / "seed", tmp_path / "w"
    _git(tmp_path, "init", "--bare", "-b", "main", str(remote))
    seed.mkdir()
    _git(seed, "init", "-b", "main")
    _git(seed, "config", "user.email", "t@t")
    _git(seed, "config", "user.name", "t")
    (seed / "a.txt").write_text("main\n")
    _git(seed, "add", "-A")
    _git(seed, "commit", "-m", "m")
    _git(seed, "push", str(remote), "main")
    _git(seed, "checkout", "-b", "feature")
    (seed / "a.txt").write_text("feature\n")
    _git(seed, "commit", "-am", "f")
    _git(seed, "push", str(remote), "feature")
    _git(tmp_path, "clone", "--depth", "1", "--single-branch", str(remote), str(work))
    monkeypatch.setattr(gitops, "project_root", lambda _pid: work)
    pid = uuid.uuid4()
    gitops.switch_branch(pid, "feature", None)
    assert (work / "a.txt").read_text() == "feature\n"
    (work / "a.txt").write_text("dirty\n")
    with pytest.raises(HTTPException) as err:  # never throw away unpublished work
        gitops.switch_branch(pid, "main", None)
    assert err.value.status_code == 409
    (work / "a.txt").write_text("feature\n")
    with pytest.raises(HTTPException):
        gitops.switch_branch(pid, "nope", None)


def test_agent_git_tools_and_pr_needs_github(tmp_path, monkeypatch):
    from app.agent.tools import execute_tool, tool_specs

    names = {t["name"] for t in tool_specs()}
    assert {"git_status", "git_diff", "create_pull_request"} <= names
    work = tmp_path / "w"
    work.mkdir()
    _git(work, "init", "-b", "main")
    _git(work, "config", "user.email", "t@t")
    _git(work, "config", "user.name", "t")
    (work / "x.py").write_text("a = 1\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-m", "x")
    (work / "x.py").write_text("a = 2\n")
    monkeypatch.setattr(gitops, "project_root", lambda _pid: work)
    pid = uuid.uuid4()
    st = execute_tool(pid, "git_status", {})
    assert st["ok"] and st["branch"] == "main" and any("x.py" in u for u in st["unstaged"])
    assert "+a = 2" in execute_tool(pid, "git_diff", {"path": "x.py"})["diff"]
    pr = execute_tool(pid, "create_pull_request", {"title": "t", "body": "b"})
    assert pr["ok"] is False  # no such project, and no GitHub connected


def test_auto_model_becomes_a_real_model():
    from app.ai.registry import get_model, resolve_model_id
    from app.schemas import AgentTaskCreate, ChatRequest

    assert get_model(resolve_model_id("auto"))
    assert resolve_model_id("openai:gpt-6.2-sol") == "openai:gpt-6.2-sol"
    assert AgentTaskCreate(project_id=uuid.uuid4(), goal="x", model_id="auto").model_id != "auto"
    assert ChatRequest(message="hi", model_id="Auto").model_id != "auto"


def test_pull_request_from_a_folder_on_the_computer(monkeypatch):
    from app.models import Project
    from app.services import github_pr

    ran = []

    def fake(pid, cmd):
        ran.append(cmd)
        if cmd.startswith("git remote"):
            return {"code": 0, "out": "git@github.com:acme/shop.git\n", "err": ""}
        if cmd.startswith("git rev-parse --abbrev-ref"):
            return {"code": 0, "out": "main\n", "err": ""}
        if cmd.startswith("git symbolic-ref"):
            return {"code": 0, "out": "origin/main\n", "err": ""}
        if cmd == "git rev-parse HEAD":
            return {"code": 0, "out": "a" * 40, "err": ""}
        return {"code": 0, "out": " M app.py\n" if "status" in cmd else "", "err": ""}

    monkeypatch.setattr(github_pr, "_local_git", fake)
    monkeypatch.setattr(github_pr, "_token", lambda db, uid: None)
    project = Project(id=uuid.uuid4(), owner_id=uuid.uuid4(), name="shop", local_path="/home/me/shop")
    out = github_pr.open_pull_request(None, project, title="Fix login's redirect", body="b")
    assert out["repo"] == "acme/shop" and out["branch"].startswith("saker/") and out["manual"]
    assert out["url"].startswith("https://github.com/acme/shop/pull/new/saker/")
    pushed = [c for c in ran if c.startswith("git push")]
    assert pushed and "main" not in pushed[0]
    assert any(c.startswith("git commit -m 'Fix login'\"'\"'s redirect'") for c in ran)  # quoted safely


def test_pr_checks_states_and_fix_task(monkeypatch):
    import httpx

    from app.services import github_pr

    runs = {"check_runs": [{"id": 7, "name": "tests", "status": "completed", "conclusion": "failure", "html_url": "https://x"},
                           {"id": 8, "name": "lint", "status": "completed", "conclusion": "success", "html_url": "https://y"}]}

    def handler(request):
        p = request.url.path
        if p.endswith("/pulls/12"):
            return httpx.Response(200, json={"head": {"sha": "abc", "ref": "saker/fix"}, "state": "open", "merged": False})
        if p.endswith("/commits/abc/check-runs"):
            return httpx.Response(200, json=runs)
        if p.endswith("/check-runs/7"):
            return httpx.Response(200, json={"output": {"title": "2 failed", "summary": "test_login FAILED"}})
        return httpx.Response(404)

    real = httpx.Client
    monkeypatch.setattr(github_pr.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **{k: v for k, v in kw.items() if k != "transport"}))
    info = github_pr.pr_checks(None, "https://github.com/acme/shop/pull/12")
    assert info["state"] == "failing" and info["failed"] == 1 and info["head_branch"] == "saker/fix"
    assert "test_login FAILED" in github_pr.failing_details(None, "https://github.com/acme/shop/pull/12")
    runs["check_runs"][0].update(status="in_progress", conclusion=None)
    assert github_pr.pr_checks(None, "https://github.com/acme/shop/pull/12")["state"] == "pending"
    runs["check_runs"][0].update(status="completed", conclusion="success")
    assert github_pr.pr_checks(None, "https://github.com/acme/shop/pull/12")["state"] == "passing"
    with pytest.raises(HTTPException):
        github_pr.parse_pr_url("https://evil.com/acme/shop/pull/1")


def test_merge_only_when_checks_pass(monkeypatch):
    import httpx

    from app.services import github_pr

    state = {"conclusion": "failure", "merged": []}

    def handler(request):
        p = request.url.path
        if p.endswith("/pulls/12/merge") and request.method == "PUT":
            state["merged"].append(request.headers.get("authorization"))
            return httpx.Response(200, json={"sha": "m1", "merged": True})
        if p.endswith("/pulls/12"):
            return httpx.Response(200, json={"head": {"sha": "abc", "ref": "saker/fix"}, "state": "open", "merged": bool(state["merged"])})
        if p.endswith("/commits/abc/check-runs"):
            return httpx.Response(200, json={"check_runs": [{"id": 7, "name": "tests", "status": "completed",
                                                             "conclusion": state["conclusion"], "html_url": "https://x"}]})
        return httpx.Response(404)

    real = httpx.Client
    monkeypatch.setattr(github_pr.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **{k: v for k, v in kw.items() if k != "transport"}))
    url = "https://github.com/acme/shop/pull/12"
    with pytest.raises(HTTPException) as no_login:
        github_pr.merge_pull_request(None, url)
    assert "Connect GitHub" in no_login.value.detail
    with pytest.raises(HTTPException) as failing:
        github_pr.merge_pull_request("tok", url)
    assert "checks failed" in failing.value.detail and state["merged"] == []
    state["conclusion"] = "success"
    done = github_pr.merge_pull_request("tok", url)
    assert done["merged"] and not done["already"] and state["merged"] == ["Bearer tok"]
    assert github_pr.merge_pull_request("tok", url)["already"] is True
