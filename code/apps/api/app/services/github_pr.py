"""Open a pull request from a project's changes. Used by the "Create pull request" button and by agents.

- Cloned on Saker (github_repo set): commit on a branch here, push with the person's GitHub token.
- On the person's computer (Saker Connect): run git there with their own git login, then open the
  pull request with their GitHub token when connected, or hand back GitHub's "new pull request" link.
"""

from __future__ import annotations

import re
import shlex
import uuid
from typing import Any

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import GitHubConnection, Project
from app.security import decrypt_secret

_GH = "https://api.github.com"
_REMOTE_RE = re.compile(r"github\.com[:/]+([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?$")


def _token(db: Session, user_id: uuid.UUID) -> str | None:
    conn = db.query(GitHubConnection).filter(GitHubConnection.user_id == user_id).first()
    return decrypt_secret(conn.access_token_encrypted) if conn else None


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}


def _create_or_reuse(token: str, repo: str, branch: str, base: str, title: str, body: str) -> dict[str, Any]:
    owner = repo.split("/", 1)[0]
    with httpx.Client(timeout=30) as client:
        existing = client.get(f"{_GH}/repos/{repo}/pulls", headers=_headers(token), params={"head": f"{owner}:{branch}", "state": "open"})
        if existing.status_code < 400 and existing.json():
            pr = existing.json()[0]
            return {"url": pr.get("html_url"), "number": pr.get("number"), "updated": True}
        resp = client.post(f"{_GH}/repos/{repo}/pulls", headers=_headers(token),
                           json={"title": title, "body": body or "Opened by Saker.", "head": branch, "base": base})
    if resp.status_code >= 400:
        return {"url": f"https://github.com/{repo}/pull/new/{branch}", "number": None, "manual": True}
    pr = resp.json()
    return {"url": pr.get("html_url"), "number": pr.get("number"), "updated": False}


def _local_git(project_id: uuid.UUID, command: str) -> dict[str, Any]:
    from app.services import bridge

    out = bridge.call(project_id, "exec", {"command": command, "timeout": 180}, timeout=bridge.EXEC_TIMEOUT) or {}
    return {"code": int(out.get("exit_code", -1)), "out": str(out.get("stdout", "")), "err": str(out.get("stderr", ""))}


def open_pull_request(db: Session, project: Project, *, title: str, body: str = "", branch: str | None = None) -> dict[str, Any]:
    from app.services import gitops

    title = (title or "Changes from Saker").strip()[:250]
    if project.local_path:
        return _from_computer(db, project, title=title, body=body, branch=branch)
    if not project.github_repo:
        raise HTTPException(status_code=400, detail="This project isn't linked to a GitHub repository. Clone it from GitHub first.")
    token = _token(db, project.owner_id)
    if not token:
        raise HTTPException(status_code=400, detail="Connect GitHub to open pull requests.")
    base = project.github_branch or project.default_branch or "main"
    current = gitops.status(project.id).get("branch")
    branch = gitops.valid_branch(branch) or (current if current and current not in {base, "HEAD"} else f"saker/{uuid.uuid4().hex[:8]}")
    pushed = gitops.publish(project.id, branch=branch, message=title, token=token)
    pr = _create_or_reuse(token, project.github_repo, branch, base, title, body)
    return {**pr, "branch": branch, "sha": pushed["sha"], "repo": project.github_repo}


def _from_computer(db: Session, project: Project, *, title: str, body: str, branch: str | None) -> dict[str, Any]:
    from app.services import gitops

    remote = _local_git(project.id, "git remote get-url origin")
    match = _REMOTE_RE.search(remote["out"].strip())
    if remote["code"] != 0 or not match:
        raise HTTPException(status_code=400, detail="This folder isn't a git repository with a GitHub remote.")
    repo = match.group(1)
    head = _local_git(project.id, "git rev-parse --abbrev-ref HEAD")["out"].strip() or "main"
    default = _local_git(project.id, "git symbolic-ref --short refs/remotes/origin/HEAD")["out"].strip().removeprefix("origin/")
    base = default or "main"
    branch = gitops.valid_branch(branch) or (head if head not in {base, "HEAD"} else f"saker/{uuid.uuid4().hex[:8]}")
    if not _local_git(project.id, "git status --porcelain")["out"].strip() and head == branch:
        pass  # nothing new to commit; still push what's there
    steps = [
        f"git checkout -B {shlex.quote(branch)}",
        "git add -A",
        f"git commit -m {shlex.quote(title)} || true",
        f"git push -u origin {shlex.quote(branch)}",
    ]
    for cmd in steps:
        r = _local_git(project.id, cmd)
        if r["code"] != 0:
            hint = "Check that git can push from this computer (your git login)." if "push" in cmd else ""
            raise HTTPException(status_code=400, detail=f"`{cmd}` failed on your computer. {hint}".strip())
    sha = _local_git(project.id, "git rev-parse HEAD")["out"].strip()
    token = _token(db, project.owner_id)
    pr = _create_or_reuse(token, repo, branch, base, title, body) if token else {
        "url": f"https://github.com/{repo}/pull/new/{branch}", "number": None, "manual": True}
    return {**pr, "branch": branch, "sha": sha, "repo": repo}


# ---------- After the pull request: its checks, and what failed ----------

_PR_URL = re.compile(r"^https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/pull/(\d+)/?$")


def parse_pr_url(url: str) -> tuple[str, int]:
    m = _PR_URL.match((url or "").strip())
    if not m:
        raise HTTPException(status_code=400, detail="That isn't a GitHub pull request link.")
    return m.group(1), int(m.group(2))


def _gh_headers(token: str | None) -> dict[str, str]:
    return _headers(token) if token else {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}


def pr_checks(token: str | None, url: str) -> dict[str, Any]:
    """The state of a pull request's checks: pending, passing, failing or none."""
    repo, number = parse_pr_url(url)
    with httpx.Client(timeout=30) as client:
        pr = client.get(f"{_GH}/repos/{repo}/pulls/{number}", headers=_gh_headers(token))
        if pr.status_code >= 400:
            raise HTTPException(status_code=404, detail="Couldn't open that pull request on GitHub.")
        data = pr.json()
        sha = data["head"]["sha"]
        runs = client.get(f"{_GH}/repos/{repo}/commits/{sha}/check-runs", headers=_gh_headers(token), params={"per_page": 100})
        checks = []
        if runs.status_code < 400:
            for r in runs.json().get("check_runs", []):
                checks.append({"id": r.get("id"), "name": r.get("name"), "status": r.get("status"),
                               "conclusion": r.get("conclusion"), "url": r.get("html_url")})
    failed = [c for c in checks if c["conclusion"] in {"failure", "timed_out", "cancelled", "action_required"}]
    pending = [c for c in checks if c["status"] != "completed"]
    state = "none" if not checks else "failing" if failed else "pending" if pending else "passing"
    return {"state": state, "checks": checks, "failed": len(failed), "merged": bool(data.get("merged")),
            "pr_state": data.get("state"), "head_branch": data["head"]["ref"], "repo": repo, "number": number}


def failing_details(token: str | None, url: str, *, max_chars: int = 12_000) -> str:
    """What the failing checks said: their summaries and the end of each job's log, for the agent to fix."""
    info = pr_checks(token, url)
    repo = info["repo"]
    parts = []
    with httpx.Client(timeout=30, follow_redirects=True) as client:
        for c in [c for c in info["checks"] if c["conclusion"] in {"failure", "timed_out"}][:4]:
            run = client.get(f"{_GH}/repos/{repo}/check-runs/{c['id']}", headers=_gh_headers(token))
            out = (run.json().get("output") or {}) if run.status_code < 400 else {}
            text = "\n".join(x for x in [out.get("title"), out.get("summary"), out.get("text")] if x)
            log = client.get(f"{_GH}/repos/{repo}/actions/jobs/{c['id']}/logs", headers=_gh_headers(token)) if token else None
            if log is not None and log.status_code < 400:
                text += "\n--- end of the log ---\n" + log.text[-6000:]
            parts.append(f"## Check: {c['name']}\n{text.strip() or '(no details from GitHub)'}")
    return "\n\n".join(parts)[:max_chars]


def merge_pull_request(token: str | None, url: str, *, method: str = "merge") -> dict[str, Any]:
    """Merge a pull request with the person's GitHub login, only once every check has passed (or there are none)."""
    if not token:
        raise HTTPException(status_code=409, detail="Connect GitHub in Settings first, so Saker can merge as you.")
    if method not in {"merge", "squash", "rebase"}:
        raise HTTPException(status_code=422, detail="Choose merge, squash or rebase.")
    info = pr_checks(token, url)
    if info["merged"]:
        return {"merged": True, "already": True, "number": info["number"]}
    if info["pr_state"] != "open":
        raise HTTPException(status_code=409, detail="This pull request is closed.")
    if info["state"] == "failing":
        raise HTTPException(status_code=409, detail="Some checks failed. Fix them before merging.")
    if info["state"] == "pending":
        raise HTTPException(status_code=409, detail="Checks are still running. Merge when they pass.")
    with httpx.Client(timeout=30) as client:
        resp = client.put(f"{_GH}/repos/{info['repo']}/pulls/{info['number']}/merge", headers=_headers(token),
                          json={"merge_method": method})
    if resp.status_code == 405:
        raise HTTPException(status_code=409, detail="GitHub won't merge it yet: it may need a review or have conflicts.")
    if resp.status_code == 409:
        raise HTTPException(status_code=409, detail="The branch changed or has conflicts. Update it, then try again.")
    if resp.status_code >= 400:
        raise HTTPException(status_code=502, detail="GitHub didn't accept the merge. Check your access to this repository.")
    return {"merged": True, "already": False, "number": info["number"], "sha": resp.json().get("sha")}
