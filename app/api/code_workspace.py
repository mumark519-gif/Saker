from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents.github_client import GitHubClientError
from app.auth import get_current_user
from app.database import get_db
from app.enterprise.billing.service import require_feature_http
from app.models import CodeProposal
from app.services import code_workspace as service
from app.services.code_execution import execute_workspace_command


def require_code_mutation(request: Request, project_id: str,
                          user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    # Viewing owned history and rejecting a proposal must survive a downgrade.
    if request.method in {"GET", "HEAD", "OPTIONS"} or request.url.path.endswith("/reject"):
        return
    service.owned_project(db, project_id, user)
    require_feature_http(db, user, "code")


router = APIRouter(prefix="/code/projects/{project_id}", tags=["code-workspace"],
                   dependencies=[Depends(require_code_mutation)])


class Change(BaseModel):
    operation: str
    path: str
    content: str | None = None
    new_path: str | None = None


class Proposal(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    base_revision: int = Field(ge=0)
    changes: list[Change] = Field(min_length=1, max_length=500)


class Decision(BaseModel):
    expected_revision: int | None = Field(default=None, ge=0)


class Command(BaseModel):
    argv: list[str] = Field(min_length=1, max_length=32)
    timeout_seconds: int = Field(default=30, ge=1, le=120)
    confirmed: bool = False


class GitHubImport(BaseModel):
    repository: str = Field(min_length=3, max_length=200, pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
    ref: str = Field(default="HEAD", min_length=1, max_length=200)


@router.get("/workspace")
def get_workspace(project_id: str, user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.metadata(db, project_id, user)


@router.get("/tree")
def get_tree(project_id: str, user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.tree(db, project_id, user)


@router.get("/file")
def get_file(project_id: str, path: str, user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.read_file(db, project_id, user, path)


@router.get("/search")
def search(project_id: str, q: str, user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.search(db, project_id, user, q)


@router.post("/execute")
def execute(project_id: str, body: Command, user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    if not body.confirmed:
        raise HTTPException(409, "Explicit confirmation is required before running a Code command")
    return execute_workspace_command(db, project_id, user, body.argv, body.timeout_seconds)


@router.post("/proposals")
def propose(project_id: str, body: Proposal, user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.create_proposal(db, project_id, user, body.title, body.base_revision, [item.model_dump() for item in body.changes])


@router.get("/proposals")
def proposals(project_id: str, user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    work = service.workspace(db, project_id, user)
    rows = db.query(CodeProposal).filter_by(project_id=project_id, username=user).order_by(CodeProposal.created_at.desc()).limit(100).all()
    return [service.proposal_out(row, work.revision, include_changes=False) for row in rows]


@router.get("/proposals/{proposal_id}")
def proposal(project_id: str, proposal_id: str, user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    work, row = service.get_proposal(db, project_id, user, proposal_id)
    return service.proposal_out(row, work.revision)


@router.post("/proposals/{proposal_id}/accept")
def accept(project_id: str, proposal_id: str, body: Decision, user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.decide_proposal(db, project_id, user, proposal_id, accept=True, expected_revision=body.expected_revision)


@router.post("/proposals/{proposal_id}/reject")
def reject(project_id: str, proposal_id: str, user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.decide_proposal(db, project_id, user, proposal_id, accept=False)


@router.post("/import")
async def import_zip(project_id: str, archive: UploadFile = File(...), user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    data = await archive.read(service.MAX_IMPORT_BYTES + 1)
    work = service.workspace(db, project_id, user)
    return service.import_proposal(db, project_id, user, work.revision, data)


@router.post("/import/github")
def import_github(project_id: str, body: GitHubImport, user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return service.github_import_proposal(db, project_id, user, body.repository, body.ref)
    except GitHubClientError as exc:
        raise HTTPException(422, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(404 if "not installed" in str(exc).casefold() else 422, str(exc)) from exc
