from __future__ import annotations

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
    _run(project_id, ["config", "user.email", "kernel@local"], check=False)
    _run(project_id, ["config", "user.name", "Falcon Build"], check=False)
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
