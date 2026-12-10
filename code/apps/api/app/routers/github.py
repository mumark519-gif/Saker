from __future__ import annotations

import logging

import base64
import hashlib
import hmac
import json
import time
import uuid
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user, owned_project
from app.models import GitHubConnection, Project, User
from app.security import decrypt_secret, encrypt_secret, new_token
from app.services.files import ensure_seed_files, list_tree, read_file, write_file

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/github", tags=["github"])

_GH = "https://api.github.com"
_OAUTH_STATES: dict[str, float] = {}


def _oauth_configured() -> bool:
    s = get_settings()
    return bool(s.github_client_id and s.github_client_secret)


def _state_sig(payload: str) -> str:
    settings = get_settings()
    return hmac.new(settings.app_secret_key.encode(), payload.encode(), hashlib.sha256).hexdigest()[:32]


def _sign_state(user_id: uuid.UUID, nonce: str) -> str:
    payload = f"{user_id}:{nonce}:{int(time.time())}"
    return f"{payload}:{_state_sig(payload)}"


def _verify_state(state: str, *, max_age_sec: int = 600) -> uuid.UUID:
    parts = state.split(":")
    if len(parts) != 4:
        raise HTTPException(status_code=400, detail="Invalid OAuth state")
    user_s, nonce, ts_s, sig = parts
    try:
        user_id = uuid.UUID(user_s)
        ts = int(ts_s)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid OAuth state") from exc
    if time.time() - ts > max_age_sec:
        raise HTTPException(status_code=400, detail="OAuth state expired")
    payload = f"{user_id}:{nonce}:{ts}"
    expected = _state_sig(payload)
    if not hmac.compare_digest(expected, sig):
        raise HTTPException(status_code=400, detail="OAuth state signature mismatch")
    key = f"{user_id}:{nonce}"
    if key in _OAUTH_STATES:
        del _OAUTH_STATES[key]
    return user_id


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}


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
    nonce = new_token(12)
    state = _sign_state(user.id, nonce)
    _OAUTH_STATES[f"{user.id}:{nonce}"] = time.time()
    params = {
        "client_id": settings.github_client_id,
        "redirect_uri": settings.github_redirect_uri,
        "scope": "repo read:user",
        "state": state,
    }
    return {"authorize_url": f"https://github.com/login/oauth/authorize?{urlencode(params)}", "state": state}


@router.get("/callback")
async def callback(
    code: str = Query(...),
    state: str = Query(...),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    if not _oauth_configured():
        raise HTTPException(status_code=503, detail="GitHub OAuth not configured")
    user_id = _verify_state(state)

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
            logger.warning("GitHub token exchange failed: %s", token_data.get("error") or token_resp.status_code)
            raise HTTPException(status_code=400, detail="GitHub didn't accept the connection. Try connecting again.")
        user_resp = await client.get(f"{_GH}/user", headers=_headers(access_token))
        gh_user = user_resp.json()

    conn = db.query(GitHubConnection).filter(GitHubConnection.user_id == user_id).first()
    if not conn:
        conn = GitHubConnection(
            user_id=user_id,
            github_user_id=str(gh_user["id"]),
            github_login=gh_user["login"],
            access_token_encrypted="",
        )
        db.add(conn)
    conn.github_user_id = str(gh_user["id"])
    conn.github_login = gh_user["login"]
    conn.access_token_encrypted = encrypt_secret(access_token)
    conn.scopes = token_data.get("scope") or "repo,read:user"
    db.commit()
    return RedirectResponse(f"{settings.app_base_url}/app/settings/github?github=connected")


def _token_for(db: Session, user: User) -> str:
    conn = db.query(GitHubConnection).filter(GitHubConnection.user_id == user.id).first()
    if not conn:
        raise HTTPException(status_code=404, detail="GitHub not connected")
    return decrypt_secret(conn.access_token_encrypted)


@router.get("/repos")
async def repos(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    token = _token_for(db, user)
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(f"{_GH}/user/repos?per_page=100&sort=updated", headers=_headers(token))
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
        repo_resp = await client.get(f"{_GH}/repos/{owner}/{repo}", headers=_headers(token))
        if repo_resp.status_code >= 400:
            raise HTTPException(status_code=repo_resp.status_code, detail=repo_resp.text[:300])
        repo_data = repo_resp.json()
        br = branch or repo_data.get("default_branch") or "main"
        tree_resp = await client.get(
            f"{_GH}/repos/{owner}/{repo}/git/trees/{br}?recursive=1",
            headers=_headers(token),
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
            if imported >= 2000:
                break
            content_resp = await client.get(
                f"{_GH}/repos/{owner}/{repo}/contents/{path}",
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


class CommitBody(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    branch: str | None = None
    paths: list[str] | None = None


@router.post("/projects/{project_id}/commit")
async def commit_and_push(
    project_id: uuid.UUID,
    body: CommitBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Commit workspace files via Git Data API and update the branch ref (push)."""
    project = owned_project(db, user, project_id)
    if not project.github_repo:
        raise HTTPException(status_code=400, detail="Project is not linked to a GitHub repository")
    token = _token_for(db, user)
    owner, repo = project.github_repo.split("/", 1)
    branch = body.branch or project.github_branch or project.default_branch or "main"

    entries = list_tree(project_id)
    file_paths = [e["path"] for e in entries if e.get("type") == "file"]
    if body.paths:
        wanted = set(body.paths)
        file_paths = [p for p in file_paths if p in wanted]
    if not file_paths:
        raise HTTPException(status_code=400, detail="No files to commit")
    if len(file_paths) > 2000:
        raise HTTPException(status_code=400, detail="Too many files (max 2000 per commit)")

    async with httpx.AsyncClient(timeout=120) as client:
        ref_resp = await client.get(f"{_GH}/repos/{owner}/{repo}/git/ref/heads/{branch}", headers=_headers(token))
        if ref_resp.status_code == 404:
            # Create branch from default if missing
            repo_resp = await client.get(f"{_GH}/repos/{owner}/{repo}", headers=_headers(token))
            default_br = (repo_resp.json() or {}).get("default_branch") or "main"
            base_ref = await client.get(
                f"{_GH}/repos/{owner}/{repo}/git/ref/heads/{default_br}", headers=_headers(token)
            )
            if base_ref.status_code >= 400:
                raise HTTPException(status_code=base_ref.status_code, detail=base_ref.text[:400])
            base_sha = base_ref.json()["object"]["sha"]
            create_ref = await client.post(
                f"{_GH}/repos/{owner}/{repo}/git/refs",
                headers=_headers(token),
                json={"ref": f"refs/heads/{branch}", "sha": base_sha},
            )
            if create_ref.status_code >= 400:
                raise HTTPException(status_code=create_ref.status_code, detail=create_ref.text[:400])
            parent_sha = base_sha
        elif ref_resp.status_code >= 400:
            raise HTTPException(status_code=ref_resp.status_code, detail=ref_resp.text[:400])
        else:
            parent_sha = ref_resp.json()["object"]["sha"]

        commit_resp = await client.get(f"{_GH}/repos/{owner}/{repo}/git/commits/{parent_sha}", headers=_headers(token))
        if commit_resp.status_code >= 400:
            raise HTTPException(status_code=commit_resp.status_code, detail=commit_resp.text[:400])
        base_tree = commit_resp.json()["tree"]["sha"]

        tree_items: list[dict] = []
        for path in file_paths:
            try:
                content = read_file(project_id, path)
            except Exception:  # noqa: BLE001
                continue
            blob_resp = await client.post(
                f"{_GH}/repos/{owner}/{repo}/git/blobs",
                headers=_headers(token),
                json={"content": base64.b64encode(content.encode("utf-8")).decode("ascii"), "encoding": "base64"},
            )
            if blob_resp.status_code >= 400:
                raise HTTPException(status_code=blob_resp.status_code, detail=f"blob {path}: {blob_resp.text[:300]}")
            tree_items.append({"path": path, "mode": "100644", "type": "blob", "sha": blob_resp.json()["sha"]})

        tree_resp = await client.post(
            f"{_GH}/repos/{owner}/{repo}/git/trees",
            headers=_headers(token),
            json={"base_tree": base_tree, "tree": tree_items},
        )
        if tree_resp.status_code >= 400:
            raise HTTPException(status_code=tree_resp.status_code, detail=tree_resp.text[:400])
        tree_sha = tree_resp.json()["sha"]

        new_commit = await client.post(
            f"{_GH}/repos/{owner}/{repo}/git/commits",
            headers=_headers(token),
            json={"message": body.message, "tree": tree_sha, "parents": [parent_sha]},
        )
        if new_commit.status_code >= 400:
            raise HTTPException(status_code=new_commit.status_code, detail=new_commit.text[:400])
        commit_sha = new_commit.json()["sha"]

        push = await client.patch(
            f"{_GH}/repos/{owner}/{repo}/git/refs/heads/{branch}",
            headers=_headers(token),
            json={"sha": commit_sha, "force": False},
        )
        if push.status_code >= 400:
            raise HTTPException(status_code=push.status_code, detail=push.text[:400])

    project.github_branch = branch
    db.commit()
    return {
        "ok": True,
        "sha": commit_sha,
        "branch": branch,
        "files": len(tree_items),
        "url": f"https://github.com/{owner}/{repo}/commit/{commit_sha}",
    }


@router.get("/projects/{project_id}/branches")
async def list_branches(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    project = owned_project(db, user, project_id)
    if not project.github_repo:
        raise HTTPException(status_code=400, detail="Project is not linked to a GitHub repository")
    from app.services import gitops

    token = _optional_token(db, user)  # public repos work without connecting GitHub
    owner, repo = project.github_repo.split("/", 1)
    headers = _headers(token) if token else {"Accept": "application/vnd.github+json"}
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(f"{_GH}/repos/{owner}/{repo}/branches?per_page=100", headers=headers)
    if resp.status_code >= 400:
        raise HTTPException(status_code=resp.status_code if resp.status_code < 500 else 502, detail="Couldn't load the branches from GitHub.")
    local = gitops.status(project.id).get("branch") if gitops.is_repo(project.id) else None
    return {
        "branches": [{"name": b["name"], "sha": b.get("commit", {}).get("sha")} for b in resp.json()],
        "current": local if local and local != "HEAD" else (project.github_branch or project.default_branch),
        "default": project.default_branch,
    }


class CheckoutBody(BaseModel):
    branch: str = Field(min_length=1, max_length=200)


@router.post("/projects/{project_id}/checkout")
async def checkout_branch(
    project_id: uuid.UUID, body: CheckoutBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict:
    """Switch the cloned repo to another branch from GitHub, so the next task starts there."""
    import asyncio

    from app.services import gitops

    project = owned_project(db, user, project_id)
    if not project.github_repo or not gitops.is_repo(project.id):
        raise HTTPException(status_code=400, detail="Clone this repository from GitHub first.")
    branch = gitops.valid_branch(body.branch) or body.branch
    await asyncio.to_thread(gitops.switch_branch, project.id, branch, _optional_token(db, user))
    project.github_branch = branch
    db.commit()
    return {"branch": branch}


class BranchBody(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    from_branch: str | None = None


@router.post("/projects/{project_id}/branches")
async def create_branch(
    project_id: uuid.UUID,
    body: BranchBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    project = owned_project(db, user, project_id)
    if not project.github_repo:
        raise HTTPException(status_code=400, detail="Project is not linked to a GitHub repository")
    token = _token_for(db, user)
    owner, repo = project.github_repo.split("/", 1)
    base = body.from_branch or project.github_branch or project.default_branch or "main"
    async with httpx.AsyncClient(timeout=30) as client:
        ref = await client.get(f"{_GH}/repos/{owner}/{repo}/git/ref/heads/{base}", headers=_headers(token))
        if ref.status_code >= 400:
            raise HTTPException(status_code=ref.status_code, detail=ref.text[:400])
        sha = ref.json()["object"]["sha"]
        created = await client.post(
            f"{_GH}/repos/{owner}/{repo}/git/refs",
            headers=_headers(token),
            json={"ref": f"refs/heads/{body.name}", "sha": sha},
        )
    if created.status_code >= 400:
        raise HTTPException(status_code=created.status_code, detail=created.text[:400])
    return {"ok": True, "name": body.name, "sha": sha}


@router.get("/projects/{project_id}/issues")
async def list_issues(
    project_id: uuid.UUID,
    state: str = "open",
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    project = owned_project(db, user, project_id)
    if not project.github_repo:
        raise HTTPException(status_code=400, detail="Project is not linked to a GitHub repository")
    token = _token_for(db, user)
    owner, repo = project.github_repo.split("/", 1)
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(
            f"{_GH}/repos/{owner}/{repo}/issues",
            headers=_headers(token),
            params={"state": state, "per_page": 50},
        )
    if resp.status_code >= 400:
        raise HTTPException(status_code=resp.status_code, detail=resp.text[:400])
    issues = [
        {"number": i["number"], "title": i["title"], "state": i["state"], "url": i.get("html_url")}
        for i in resp.json()
        if "pull_request" not in i
    ]
    return {"issues": issues}


class IssueBody(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    body: str = ""


@router.post("/projects/{project_id}/issues")
async def create_issue(
    project_id: uuid.UUID,
    body: IssueBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    project = owned_project(db, user, project_id)
    if not project.github_repo:
        raise HTTPException(status_code=400, detail="Project is not linked to a GitHub repository")
    token = _token_for(db, user)
    owner, repo = project.github_repo.split("/", 1)
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(
            f"{_GH}/repos/{owner}/{repo}/issues",
            headers=_headers(token),
            json={"title": body.title, "body": body.body},
        )
    if resp.status_code >= 400:
        raise HTTPException(status_code=resp.status_code, detail=resp.text[:400])
    data = resp.json()
    return {"number": data.get("number"), "url": data.get("html_url"), "state": data.get("state")}


@router.post("/webhook")
async def github_webhook(
    request: Request,
    x_hub_signature_256: str | None = Header(default=None),
    x_github_event: str | None = Header(default=None),
) -> dict:
    """Receive GitHub webhooks. Verifies HMAC when GITHUB_WEBHOOK_SECRET is set."""
    settings = get_settings()
    payload = await request.body()
    secret = getattr(settings, "github_webhook_secret", "") or ""
    if secret:
        if not x_hub_signature_256 or not x_hub_signature_256.startswith("sha256="):
            raise HTTPException(status_code=401, detail="Missing signature")
        digest = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(f"sha256={digest}", x_hub_signature_256):
            raise HTTPException(status_code=401, detail="Invalid signature")
    try:
        data = json.loads(payload.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        data = {}
    return {"ok": True, "event": x_github_event, "action": data.get("action"), "delivery_ack": True}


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
        "head": head or f"saker/{project.id.hex[:8]}",
        "base": base or project.github_branch or project.default_branch,
    }
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(f"{_GH}/repos/{owner}/{repo}/pulls", headers=_headers(token), json=payload)
    if resp.status_code >= 400:
        raise HTTPException(status_code=resp.status_code, detail=resp.text[:500])
    data = resp.json()
    return {"number": data.get("number"), "url": data.get("html_url"), "state": data.get("state")}


# ---------- Clone a repo into a new project, and publish an agent's changes as a pull request ----------

class CloneBody(BaseModel):
    repo: str = Field(min_length=3, max_length=300, description="owner/name or a github.com link")
    branch: str | None = Field(default=None, max_length=200)


def _optional_token(db: Session, user: User) -> str | None:
    conn = db.query(GitHubConnection).filter(GitHubConnection.user_id == user.id).first()
    if not conn:
        return None
    try:
        return decrypt_secret(conn.access_token_encrypted)
    except Exception:  # noqa: BLE001
        return None


@router.post("/clone")
async def clone_repo(body: CloneBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    """Clone a GitHub repository (public, or private when GitHub is connected) into a new project."""
    import asyncio

    from app.services import gitops
    from app.services.entitlements import limits_for

    full_name = gitops.parse_github_repo(body.repo)
    branch = gitops.valid_branch(body.branch)
    existing = (
        db.query(Project)
        .filter(Project.owner_id == user.id, Project.github_repo == full_name)
        .order_by(Project.created_at.desc())
        .first()
    )
    if existing and (branch is None or existing.github_branch == branch):
        return {"project_id": str(existing.id), "name": existing.name, "repo": full_name,
                "branch": existing.github_branch, "existing": True}
    if db.query(Project).filter(Project.owner_id == user.id).count() >= limits_for(user)["projects"]:
        raise HTTPException(status_code=403, detail="You've reached the project limit on your plan.")

    token = _optional_token(db, user)
    project = Project(owner_id=user.id, name=full_name.split("/", 1)[1], description=f"Cloned from GitHub {full_name}",
                      github_repo=full_name)
    db.add(project)
    db.commit()
    db.refresh(project)
    try:
        result = await asyncio.to_thread(gitops.clone, project.id, full_name, branch, token)
    except HTTPException:
        db.delete(project)
        db.commit()
        raise
    project.default_branch = result["branch"]
    project.github_branch = result["branch"]
    db.commit()
    logger.info("cloned %s into project %s (%s files)", full_name, project.id, result["files"])
    return {"project_id": str(project.id), "name": project.name, "repo": full_name, "branch": result["branch"],
            "files": result["files"], "existing": False}


class PublishBody(BaseModel):
    title: str = Field(min_length=1, max_length=250)
    body: str = Field(default="", max_length=20000)
    branch: str | None = Field(default=None, max_length=200)


@router.post("/projects/{project_id}/publish")
async def publish_changes(
    project_id: uuid.UUID, body: PublishBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> dict:
    """Commit what the agent changed to a branch, push it, and open (or reuse) a pull request.
    Works for repos cloned on Saker and for folders on the person's computer."""
    import asyncio

    from app.services.github_pr import open_pull_request

    project = owned_project(db, user, project_id)
    return await asyncio.to_thread(open_pull_request, db, project, title=body.title, body=body.body, branch=body.branch)



class PrBody(BaseModel):
    url: str = Field(min_length=10, max_length=300)


@router.post("/pr/checks")
async def pull_request_checks(body: PrBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    """Whether a pull request's checks are running, passed or failed."""
    import asyncio

    from app.services.github_pr import pr_checks

    return await asyncio.to_thread(pr_checks, _optional_token(db, user), body.url)


class MergeBody(BaseModel):
    url: str = Field(min_length=10, max_length=300)
    method: str = Field(default="merge", pattern="^(merge|squash|rebase)$")


@router.post("/pr/merge")
async def merge_pull_request(body: MergeBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    """Merge a pull request as the person, once its checks have passed. The person presses the button: that's the OK."""
    import asyncio

    from app.services.github_pr import merge_pull_request as merge

    return await asyncio.to_thread(merge, _optional_token(db, user), body.url, method=body.method)


class FixChecksBody(BaseModel):
    url: str = Field(min_length=10, max_length=300)
    project_id: uuid.UUID
    model_id: str = "auto"


@router.post("/pr/fix-checks")
async def fix_failing_checks(body: FixChecksBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    """Start an agent on the same branch with what the failing checks said; it pushes the fix to the same pull request."""
    import asyncio

    from app.ai.registry import resolve_model_id
    from app.models import AgentSurface, AgentTask, AgentTaskStatus
    from app.services.github_pr import failing_details, pr_checks
    from app.services.queue import assert_can_enqueue, enqueue_task

    owned_project(db, user, body.project_id)
    token = _optional_token(db, user)
    info = await asyncio.to_thread(pr_checks, token, body.url)
    if info["state"] != "failing":
        raise HTTPException(status_code=409, detail="None of this pull request's checks are failing right now.")
    details = await asyncio.to_thread(failing_details, token, body.url)
    goal = (
        f"The checks on pull request #{info['number']} ({body.url}) failed. Find the cause and fix it on the branch "
        f"{info['head_branch']}, run the tests, then call create_pull_request with branch \"{info['head_branch']}\" "
        "to push the fix to the same pull request. Don't change unrelated code.\n\nWhat GitHub reported:\n" + details
    )
    try:
        assert_can_enqueue(db, user)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    task = AgentTask(user_id=user.id, project_id=body.project_id, goal=goal[:20000], model_id=resolve_model_id(body.model_id),
                     surface=AgentSurface.agent, context={"mode": "agent", "fix_checks": body.url},
                     status=AgentTaskStatus.queued, cloud=True)
    db.add(task)
    db.commit()
    db.refresh(task)
    enqueue_task(db, task)
    return {"task_id": str(task.id), "failed": info["failed"]}
