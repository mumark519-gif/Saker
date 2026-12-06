from __future__ import annotations

import base64
import os
import re
import shutil
import subprocess
import uuid
from typing import Any

from fastapi import HTTPException

from app.services.files import project_root


def _git_bin() -> str:
    path = shutil.which("git")
    if not path:
        raise HTTPException(status_code=503, detail="git executable not found on server")
    return path


def _run(project_id: uuid.UUID, args: list[str], *, check: bool = False) -> subprocess.CompletedProcess[str]:
    root = project_root(project_id)
    proc = subprocess.run(
        [_git_bin(), *args],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    if check and proc.returncode != 0:
        raise HTTPException(status_code=400, detail=(proc.stderr or proc.stdout or "git failed").strip()[:800])
    return proc


def is_repo(project_id: uuid.UUID) -> bool:
    return (project_root(project_id) / ".git").exists()


def init_repo(project_id: uuid.UUID) -> dict[str, Any]:
    if is_repo(project_id):
        return {"ok": True, "initialized": False, "note": "already a git repository"}
    _run(project_id, ["init"], check=True)
    _run(project_id, ["config", "user.email", "saker@local"], check=False)
    _run(project_id, ["config", "user.name", "Saker Code"], check=False)
    return {"ok": True, "initialized": True}


def status(project_id: uuid.UUID) -> dict[str, Any]:
    if not is_repo(project_id):
        return {"is_repo": False, "branch": None, "staged": [], "unstaged": [], "untracked": [], "clean": True}
    branch = _run(project_id, ["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip() or "HEAD"
    porcelain = _run(project_id, ["status", "--porcelain"]).stdout.splitlines()
    staged: list[str] = []
    unstaged: list[str] = []
    untracked: list[str] = []
    for line in porcelain:
        if not line or len(line) < 3:
            continue
        x, y, path = line[0], line[1], line[3:]
        if path.startswith('"') and path.endswith('"'):
            path = path[1:-1]
        if x == "?" and y == "?":
            untracked.append(path)
            continue
        if x != " " and x != "?":
            staged.append(f"{x} {path}")
        if y != " " and y != "?":
            unstaged.append(f"{y} {path}")
    return {
        "is_repo": True,
        "branch": branch,
        "staged": staged,
        "unstaged": unstaged,
        "untracked": untracked,
        "clean": not (staged or unstaged or untracked),
    }


def diff(project_id: uuid.UUID, *, staged: bool = False, path: str | None = None) -> dict[str, Any]:
    if not is_repo(project_id):
        raise HTTPException(status_code=400, detail="Not a git repository — init first")
    args = ["diff", "--staged"] if staged else ["diff"]
    if path:
        args.extend(["--", path])
    proc = _run(project_id, args)
    return {"diff": proc.stdout[:100_000], "staged": staged, "path": path}


def add(project_id: uuid.UUID, paths: list[str] | None = None) -> dict[str, Any]:
    if not is_repo(project_id):
        raise HTTPException(status_code=400, detail="Not a git repository — init first")
    args = ["add", "--"] + (paths if paths else ["."])
    _run(project_id, args, check=True)
    return {"ok": True, "paths": paths or ["."]}


def commit(project_id: uuid.UUID, message: str) -> dict[str, Any]:
    if not message.strip():
        raise HTTPException(status_code=400, detail="Commit message required")
    if not is_repo(project_id):
        raise HTTPException(status_code=400, detail="Not a git repository — init first")
    proc = _run(project_id, ["commit", "-m", message.strip()])
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "commit failed").strip()
        raise HTTPException(status_code=400, detail=detail[:800])
    sha = _run(project_id, ["rev-parse", "HEAD"]).stdout.strip()
    return {"ok": True, "sha": sha, "message": message.strip()}


def log(project_id: uuid.UUID, limit: int = 20) -> dict[str, Any]:
    if not is_repo(project_id):
        return {"commits": []}
    proc = _run(
        project_id,
        ["log", f"-{max(1, min(limit, 50))}", "--pretty=format:%H|%an|%ar|%s"],
    )
    commits = []
    for line in proc.stdout.splitlines():
        parts = line.split("|", 3)
        if len(parts) == 4:
            commits.append({"sha": parts[0], "author": parts[1], "when": parts[2], "subject": parts[3]})
    return {"commits": commits}


def branch_list(project_id: uuid.UUID) -> dict[str, Any]:
    if not is_repo(project_id):
        return {"branches": [], "current": None}
    proc = _run(project_id, ["branch", "--list"])
    branches = []
    current = None
    for line in proc.stdout.splitlines():
        name = line.strip()
        if name.startswith("* "):
            current = name[2:]
            branches.append(current)
        elif name:
            branches.append(name)
    return {"branches": branches, "current": current}


# ---------- Clone from GitHub and publish changes back as a pull request ----------

_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")
_BRANCH_RE = re.compile(r"^(?!-)(?!.*\.\.)[A-Za-z0-9._/-]{1,200}$")


def parse_github_repo(value: str) -> str:
    """Accept owner/repo, https://github.com/owner/repo(.git), or git@github.com:owner/repo.git → 'owner/repo'."""
    v = (value or "").strip().rstrip("/")
    for prefix in ("https://github.com/", "http://github.com/", "github.com/", "git@github.com:", "https://www.github.com/"):
        if v.lower().startswith(prefix):
            v = v[len(prefix):]
            break
    if v.endswith(".git"):
        v = v[:-4]
    v = "/".join(v.split("/")[:2])
    if not _REPO_RE.match(v) or any(part in {".", ".."} or part.startswith(".") for part in v.split("/")):
        raise HTTPException(status_code=400, detail="Enter a GitHub repository like owner/name or its github.com link.")
    return v


def valid_branch(name: str | None) -> str | None:
    if name is None or name == "":
        return None
    if not _BRANCH_RE.match(name) or name.endswith((".", "/", ".lock")):
        raise HTTPException(status_code=400, detail="That branch name isn't valid.")
    return name


def _auth_args(token: str | None) -> list[str]:
    """Pass the token for this one command only, so it is never written into .git/config."""
    if not token:
        return []
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return ["-c", f"http.https://github.com/.extraheader=AUTHORIZATION: basic {basic}"]


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def clone(project_id: uuid.UUID, repo: str, branch: str | None, token: str | None, *, depth: int = 50) -> dict[str, Any]:
    """Clone a GitHub repo into the project's (empty) workspace."""
    root = project_root(project_id)
    if any(root.iterdir()):
        shutil.rmtree(root)
        root.mkdir(parents=True, exist_ok=True)
    args = [_git_bin(), *_auth_args(token), "clone", "--depth", str(depth), "--no-tags"]
    if branch:
        args += ["--branch", branch, "--single-branch"]
    args += [f"https://github.com/{repo}.git", "."]
    try:
        proc = subprocess.run(args, cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=300, env=_env())
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(status_code=504, detail="Cloning took too long. Try a smaller repository.") from exc
    if proc.returncode != 0:
        err = (proc.stderr or "").lower()
        if "not found" in err or "could not read" in err or "authentication" in err or "403" in err:
            raise HTTPException(
                status_code=404,
                detail="Couldn't open that repository. Check the name, or connect GitHub to clone private repos.",
            )
        if "remote branch" in err:
            raise HTTPException(status_code=400, detail="That branch doesn't exist in the repository.")
        raise HTTPException(status_code=400, detail="Couldn't clone the repository. Please try again.")
    _run(project_id, ["config", "user.email", "agent@saker.llc"])
    _run(project_id, ["config", "user.name", "Saker"])
    current = _run(project_id, ["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip() or (branch or "main")
    files = int(_run(project_id, ["ls-files", "-z"]).stdout.count("\0"))
    return {"branch": current, "files": files}


def publish(
    project_id: uuid.UUID, *, branch: str, message: str, token: str
) -> dict[str, Any]:
    """Put all current changes on a new branch, commit them and push to GitHub."""
    if not is_repo(project_id):
        raise HTTPException(status_code=400, detail="This project isn't a git repository.")
    branch = valid_branch(branch) or branch
    if not _run(project_id, ["status", "--porcelain"]).stdout.strip():
        raise HTTPException(status_code=400, detail="There are no changes to publish yet.")
    _run(project_id, ["checkout", "-B", branch], check=True)
    _run(project_id, ["add", "-A"], check=True)
    proc = _run(project_id, ["commit", "-m", message.strip() or "Changes from Saker"])
    if proc.returncode != 0:
        raise HTTPException(status_code=400, detail="Couldn't commit the changes.")
    sha = _run(project_id, ["rev-parse", "HEAD"]).stdout.strip()
    push = subprocess.run(
        [_git_bin(), *_auth_args(token), "push", "origin", f"HEAD:refs/heads/{branch}"],
        cwd=project_root(project_id), capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=180, env=_env(),
    )
    if push.returncode != 0:
        err = (push.stderr or "").lower()
        if "403" in err or "permission" in err or "denied" in err:
            raise HTTPException(status_code=403, detail="GitHub didn't allow the push. Check that you can write to this repository.")
        raise HTTPException(status_code=400, detail="Couldn't push the branch to GitHub.")
    # Stay on the branch: follow-up changes go to the same pull request.
    return {"branch": branch, "sha": sha}


def switch_branch(project_id: uuid.UUID, branch: str, token: str | None) -> None:
    """Fetch a branch from GitHub and check it out. Uncommitted changes would be lost, so refuse then."""
    if _run(project_id, ["status", "--porcelain"]).stdout.strip():
        raise HTTPException(status_code=409, detail="There are changes that aren't in a pull request yet. Open one first, or undo them.")
    proc = subprocess.run(
        [_git_bin(), *_auth_args(token), "fetch", "--depth", "50", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}"],
        cwd=project_root(project_id), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180, env=_env(),
    )
    if proc.returncode != 0:
        raise HTTPException(status_code=404, detail="That branch doesn't exist on GitHub.")
    _run(project_id, ["checkout", "-B", branch, f"origin/{branch}"], check=True)
