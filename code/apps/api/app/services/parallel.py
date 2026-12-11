"""Parallel sessions, like Claude Code's worktrees: start a copy of a project on its own branch, so several agents
work at the same time without touching each other's files. Each session opens its own pull request.

For a git project the copy is a fast local clone (objects hard-linked) that keeps the same GitHub remote, starting
from the last commit. Other projects are copied file by file. Sessions are independent: deleting one never affects
the project it came from.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import uuid
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import AgentTask, AgentTaskStatus, Project, User
from app.services import gitops
from app.services.files import project_root

MAX_SESSIONS = 8
_SKIP = shutil.ignore_patterns("node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next", ".DS_Store")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:40]


def _git(cwd, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([gitops._git_bin(), *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=300, env=gitops._env())


def sessions(db: Session, project: Project) -> list[Project]:
    return (db.query(Project).filter(Project.parent_project_id == project.id)
            .order_by(Project.created_at.desc()).all())


def start(db: Session, user: User, project: Project, name: str | None = None) -> Project:
    if project.local_path:
        raise HTTPException(400, "Parallel sessions work on projects in Saker's cloud. On your computer, open the "
                                 "folder twice with git worktree, then connect each one.")
    if project.parent_project_id:
        raise HTTPException(400, "Start parallel sessions from the main project, not from another session.")
    if len(sessions(db, project)) >= MAX_SESSIONS:
        raise HTTPException(403, f"A project can have {MAX_SESSIONS} parallel sessions. Delete one you've finished first.")
    label = (name or "").strip()[:80] or f"Session {len(sessions(db, project)) + 1}"
    branch = gitops.valid_branch(f"saker/{_slug(label) or 'session'}-{uuid.uuid4().hex[:6]}")
    child = Project(owner_id=user.id, name=f"{project.name} · {label}"[:200], description=project.description,
                    default_branch=project.default_branch, github_repo=project.github_repo,
                    github_branch=project.github_branch, parent_project_id=project.id)
    db.add(child)
    db.flush()
    source, target = project_root(project.id), project_root(child.id)
    try:
        if gitops.is_repo(project.id):
            shutil.rmtree(target)
            proc = _git(source.parent, ["clone", "--quiet", "--local", str(source), str(target)])
            if proc.returncode != 0:
                raise HTTPException(500, "Couldn't copy the project for a new session.")
            origin = _git(source, ["remote", "get-url", "origin"]).stdout.strip()
            if origin:
                _git(target, ["remote", "set-url", "origin", origin])
            else:
                _git(target, ["remote", "remove", "origin"])
            _git(target, ["config", "user.email", "agent@saker.llc"])
            _git(target, ["config", "user.name", "Saker"])
            if _git(target, ["checkout", "-q", "-b", branch]).returncode != 0:
                raise HTTPException(500, "Couldn't start the session's branch.")
        else:
            shutil.rmtree(target)
            shutil.copytree(source, target, ignore=_SKIP, symlinks=True)
    except HTTPException:
        db.rollback()
        shutil.rmtree(target, ignore_errors=True)
        raise
    except OSError as exc:
        db.rollback()
        shutil.rmtree(target, ignore_errors=True)
        raise HTTPException(500, "Couldn't copy the project for a new session.") from exc
    db.commit()
    db.refresh(child)
    return child


def describe(db: Session, child: Project) -> dict[str, Any]:
    """What the sessions list shows: the branch, how many files changed, and whether an agent is working in it."""
    info: dict[str, Any] = {"id": str(child.id), "name": child.name, "created_at": child.created_at.isoformat() if child.created_at else None,
                            "branch": None, "changed_files": 0, "running": False}
    if gitops.is_repo(child.id):
        status = gitops.status(child.id)
        info["branch"] = status.get("branch")
        paths = {e.split(" ", 1)[-1] for e in [*status.get("staged", []), *status.get("unstaged", [])]}
        info["changed_files"] = len(paths | set(status.get("untracked", [])))

    info["running"] = db.query(AgentTask).filter(
        AgentTask.project_id == child.id,
        AgentTask.status.in_([AgentTaskStatus.queued, AgentTaskStatus.planning, AgentTaskStatus.running,
                              AgentTaskStatus.awaiting_approval])).count() > 0
    return info
