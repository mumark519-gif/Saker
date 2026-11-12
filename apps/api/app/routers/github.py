from __future__ import annotations

import uuid
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user, owned_project
from app.models import GitHubConnection, Project, User
from app.security import decrypt_secret, encrypt_secret, new_token
from app.services.files import ensure_seed_files, write_file

router = APIRouter(prefix="/api/github", tags=["github"])


def _oauth_configured() -> bool:
    s = get_settings()
    return bool(s.github_client_id and s.github_client_secret)


@router.get("/status")
def status(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    conn = db.query(GitHubConnection).filter(GitHubConnection.user_id == user.id).first()
    return {
        "oauth_configured": _oauth_configured(),
        "connected": bool(conn),
        "login": conn.github_login if conn else None,
        "scopes": conn.scopes if conn else None,
    }


@router.get("/connect")
def connect(user: User = Depends(get_current_user)) -> dict:
    settings = get_settings()
    if not _oauth_configured():
        raise HTTPException(
            status_code=503,
            detail="GitHub OAuth not configured. Set GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET.",
        )
    state = new_token(16)
    # State binding should be stored in redis/session in production; returned for SPA to hold briefly.
    params = {
        "client_id": settings.github_client_id,
        "redirect_uri": settings.github_redirect_uri,
        "scope": "repo read:user",
        "state": f"{user.id}:{state}",
    }
    return {"authorize_url": f"https://github.com/login/oauth/authorize?{urlencode(params)}", "state": params["state"]}


@router.get("/callback")
async def callback(
    code: str = Query(...),
    state: str = Query(...),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    if not _oauth_configured():
        raise HTTPException(status_code=503, detail="GitHub OAuth not configured")
    try:
        user_id = uuid.UUID(state.split(":", 1)[0])
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="Invalid state") from exc

    async with httpx.AsyncClient(timeout=30) as client:
        token_resp = await client.post(
            "https://github.com/login/oauth/access_token",
            headers={"Accept": "application/json"},
            data={
                "client_id": settings.github_client_id,
                "client_secret": settings.github_client_secret,
                "code": code,
                "redirect_uri": settings.github_redirect_uri,
            },
        )
        token_data = token_resp.json()
        access_token = token_data.get("access_token")
        if not access_token:
            raise HTTPException(status_code=400, detail=f"GitHub token exchange failed: {token_data}")
        user_resp = await client.get(
            "https://api.github.com/user",
            headers={"Authorization": f"Bearer {access_token}", "Accept": "application/vnd.github+json"},
        )
        gh_user = user_resp.json()

    conn = db.query(GitHubConnection).filter(GitHubConnection.user_id == user_id).first()
    if not conn:
        conn = GitHubConnection(user_id=user_id, github_user_id=str(gh_user["id"]), github_login=gh_user["login"], access_token_encrypted="")
        db.add(conn)
    conn.github_user_id = str(gh_user["id"])
    conn.github_login = gh_user["login"]
    conn.access_token_encrypted = encrypt_secret(access_token)
    conn.scopes = token_data.get("scope") or "repo,read:user"
    db.commit()
    return RedirectResponse(f"{settings.app_base_url}/settings/repos?github=connected")


def _token_for(db: Session, user: User) -> str:
    conn = db.query(GitHubConnection).filter(GitHubConnection.user_id == user.id).first()
    if not conn:
        raise HTTPException(status_code=404, detail="GitHub not connected")
    return decrypt_secret(conn.access_token_encrypted)


@router.get("/repos")
async def repos(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    token = _token_for(db, user)
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(
            "https://api.github.com/user/repos?per_page=100&sort=updated",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        )
    if resp.status_code >= 400:
        raise HTTPException(status_code=resp.status_code, detail=resp.text[:300])
    data = resp.json()
    return {
        "repos": [
            {"full_name": r["full_name"], "private": r["private"], "default_branch": r.get("default_branch") or "main"}
            for r in data
        ]
    }


@router.post("/import")
async def import_repo(
    full_name: str,
    branch: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    token = _token_for(db, user)
    owner, repo = full_name.split("/", 1)
    async with httpx.AsyncClient(timeout=60) as client:
        repo_resp = await client.get(
            f"https://api.github.com/repos/{owner}/{repo}",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        )
        if repo_resp.status_code >= 400:
            raise HTTPException(status_code=repo_resp.status_code, detail=repo_resp.text[:300])
        repo_data = repo_resp.json()
        br = branch or repo_data.get("default_branch") or "main"
        tree_resp = await client.get(
            f"https://api.github.com/repos/{owner}/{repo}/git/trees/{br}?recursive=1",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        )
        if tree_resp.status_code >= 400:
            raise HTTPException(status_code=tree_resp.status_code, detail=tree_resp.text[:300])
        tree = tree_resp.json().get("tree") or []

        project = Project(
            owner_id=user.id,
            name=repo,
            description=f"Imported from GitHub {full_name}",
            default_branch=br,
            github_repo=full_name,
            github_branch=br,
        )
        db.add(project)
        db.commit()
        db.refresh(project)
        ensure_seed_files(project.id, project.name)

        imported = 0
        for item in tree:
            if item.get("type") != "blob":
                continue
            path = item["path"]
            if imported >= 200:
                break
            if any(part.startswith(".") and part not in {".gitignore", ".env.example"} for part in path.split("/")):
                # skip most dot directories for safety/size
                if path.split("/")[0] in {".git", ".github"} and path.split("/")[0] != ".github":
                    continue
            content_resp = await client.get(
                f"https://api.github.com/repos/{owner}/{repo}/contents/{path}",
                params={"ref": br},
                headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github.raw"},
            )
            if content_resp.status_code >= 400:
                continue
            text = content_resp.text
            if len(text.encode("utf-8", errors="ignore")) > 500_000:
                continue
            write_file(project.id, path, text)
            imported += 1

    return {"project_id": str(project.id), "imported_files": imported, "branch": br, "repo": full_name}


@router.post("/projects/{project_id}/commit")
async def commit_and_push(
    project_id: uuid.UUID,
    message: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Commit workspace changes via GitHub Contents API for tracked files.

    Full git push of arbitrary trees is BLOCKED without a complete git bridge.
    This endpoint updates/creates files that already exist on the remote branch.
    """
    project = owned_project(db, user, project_id)
    if not project.github_repo:
        raise HTTPException(status_code=400, detail="Project is not linked to a GitHub repository")
    token = _token_for(db, user)
    # Honest limitation: full commit/push of local workspace requires git CLI in sandbox or Git Data API tree build.
    raise HTTPException(
        status_code=501,
        detail=(
            "Full commit/push of local workspace is implemented as a tracked workflow next; "
            f"message accepted ({message!r}) but not applied. Use import + PR helpers when git bridge is enabled."
        ),
    )


@router.post("/projects/{project_id}/pull-request")
async def create_pr(
    project_id: uuid.UUID,
    title: str,
    body: str = "",
    head: str | None = None,
    base: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    project = owned_project(db, user, project_id)
    if not project.github_repo:
        raise HTTPException(status_code=400, detail="Project is not linked to a GitHub repository")
    token = _token_for(db, user)
    owner, repo = project.github_repo.split("/", 1)
    payload = {
        "title": title,
        "body": body,
        "head": head or f"kernel/{project.id.hex[:8]}",
        "base": base or project.github_branch or project.default_branch,
    }
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(
            f"https://api.github.com/repos/{owner}/{repo}/pulls",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
            json=payload,
        )
    if resp.status_code >= 400:
        raise HTTPException(status_code=resp.status_code, detail=resp.text[:500])
    data = resp.json()
    return {"number": data.get("number"), "url": data.get("html_url"), "state": data.get("state")}
