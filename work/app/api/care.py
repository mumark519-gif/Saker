"""Saker Care: Saker keeps looking after a project and brings ideas to approve."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.enterprise.billing.service import require_feature_http
from app.services import care

router = APIRouter(prefix="/work/care", tags=["work"])


class PlanBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = True
    about: str = Field(default="", max_length=4000)
    goals: str = Field(default="", max_length=2000)
    cadence: Literal["daily", "weekly", "monthly"] = "weekly"
    auto_apply: bool = False


class DecisionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str | None = Field(default=None, max_length=2000)


@router.get("/projects/{project_id}")
def get_plan(project_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return care.get_plan(db, current_user, project_id)


@router.put("/projects/{project_id}")
def save_plan(project_id: str, body: PlanBody, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.enabled:
        require_feature_http(db, current_user, "work")
    return care.save_plan(db, current_user, project_id, **body.model_dump())


@router.post("/projects/{project_id}/run", status_code=202)
def run_now(project_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    require_feature_http(db, current_user, "work")
    return care.run_now(db, current_user, project_id)


@router.get("/ideas")
def list_ideas(project_id: str | None = None, status: str | None = None,
               current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return care.list_ideas(db, current_user, project_id, status)


@router.post("/ideas/{idea_id}/approve")
def approve(idea_id: str, body: DecisionBody | None = None, current_user: str = Depends(get_current_user),
            db: Session = Depends(get_db)):
    require_feature_http(db, current_user, "work")
    return care.approve(db, current_user, idea_id, body.note if body else None)


@router.post("/ideas/{idea_id}/dismiss")
def dismiss(idea_id: str, body: DecisionBody | None = None, current_user: str = Depends(get_current_user),
            db: Session = Depends(get_db)):
    return care.dismiss(db, current_user, idea_id, body.note if body else None)


@router.get("/projects/{project_id}/sign-ins")
def sign_ins(project_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    """Sites Saker's browser is signed in to for this project."""
    from app.services import agent_browser

    care.get_plan(db, current_user, project_id)  # 404 if it isn't theirs
    return {"sites": agent_browser.signed_in_sites(db, current_user, project_id)}


@router.delete("/projects/{project_id}/sign-ins")
def sign_out_everywhere(project_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services import agent_browser

    care.get_plan(db, current_user, project_id)
    agent_browser.forget_sign_ins(db, current_user, project_id)
    return {"sites": []}
