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
