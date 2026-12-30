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


class FollowUpBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["match", "retry", "keep"]


class PlanBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = True
    about: str = Field(default="", max_length=4000)
    goals: str = Field(default="", max_length=2000)
    cadence: Literal["daily", "weekly", "monthly"] = "weekly"
    auto_apply: bool = False


class Asset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=3, max_length=500)
    label: str = Field(default="", max_length=80)
    role: Literal["mine", "competitor"] = "mine"  # a competitor's page is watched for changes, never "fixed"


class GuardianBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["website", "growth", "social", "general"] = "general"
    name: str | None = Field(default=None, max_length=120)
    about: str = Field(default="", max_length=4000)
    goals: str = Field(default="", max_length=2000)
    assets: list[Asset] = Field(default_factory=list, max_length=10)
    cadence: Literal["daily", "weekly", "monthly"] = "weekly"
    auto_apply: bool = False


class GuardianChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, max_length=120)
    about: str | None = Field(default=None, max_length=4000)
    goals: str | None = Field(default=None, max_length=2000)
    assets: list[Asset] | None = Field(default=None, max_length=10)
    cadence: Literal["daily", "weekly", "monthly"] | None = None
    auto_apply: bool | None = None
    enabled: bool | None = None


class DecisionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str | None = Field(default=None, max_length=2000)
    # For "Do it": the person's own edit of the idea's example; that version is what gets done.
    example: str | None = Field(default=None, max_length=8000)
    # For "Not now": why, in one tap. "later" lets the idea come back after a month.
    why: Literal["later", "not_for_us", "done_already", "too_much"] | None = None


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


@router.get("/overview")
def care_overview(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """The Care dashboard: everything Care looks after, ideas waiting and results."""
    return care.overview(db, current_user)


@router.get("/ideas")
def list_ideas(project_id: str | None = None, status: str | None = None,
               current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return care.list_ideas(db, current_user, project_id, status)


@router.post("/ideas/{idea_id}/approve")
def approve(idea_id: str, body: DecisionBody | None = None, current_user: str = Depends(get_current_user),
            db: Session = Depends(get_db)):
    require_feature_http(db, current_user, "work")
    return care.approve(db, current_user, idea_id, body.note if body else None, body.example if body else None)


@router.post("/ideas/{idea_id}/dismiss")
def dismiss(idea_id: str, body: DecisionBody | None = None, current_user: str = Depends(get_current_user),
            db: Session = Depends(get_db)):
    return care.dismiss(db, current_user, idea_id, body.note if body else None, body.why if body else None)


@router.post("/ideas/{idea_id}/follow-up")
def follow_up(idea_id: str, body: FollowUpBody, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    """After an approved idea's task ends: make a different result match what was approved, try a stopped one again,
    or keep the difference."""
    if body.kind != "keep":
        require_feature_http(db, current_user, "work")
    return care.follow_up(db, current_user, idea_id, body.kind)


@router.post("/ideas/{idea_id}/undo")
def undo(idea_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    """Put back a change Saker made for an idea (starts a task that reverses exactly that change)."""
    require_feature_http(db, current_user, "work")
    return care.undo(db, current_user, idea_id)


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


# ---- Guardians: several per project, each looking after its own sites, with real daily checks

@router.get("/projects/{project_id}/guardians")
def list_guardians(project_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"guardians": care.list_guardians(db, current_user, project_id)}


@router.post("/projects/{project_id}/guardians", status_code=201)
def create_guardian(project_id: str, body: GuardianBody, current_user: str = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    require_feature_http(db, current_user, "work")
    data = body.model_dump()
    data["assets"] = [a for a in data["assets"]]
    return care.create_guardian(db, current_user, project_id, **data)


@router.patch("/guardians/{guardian_id}")
def update_guardian(guardian_id: str, body: GuardianChange, current_user: str = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    return care.update_guardian(db, current_user, guardian_id, **body.model_dump())


@router.delete("/guardians/{guardian_id}", status_code=204)
def delete_guardian(guardian_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    care.delete_guardian(db, current_user, guardian_id)


@router.post("/guardians/{guardian_id}/run", status_code=202)
def run_guardian(guardian_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    require_feature_http(db, current_user, "work")
    return care.run_guardian(db, current_user, guardian_id)


class FixBody(BaseModel):
    url: str = Field(min_length=1, max_length=2000)


@router.post("/guardians/{guardian_id}/fix")
def fix_down_site(guardian_id: str, body: FixBody, current_user: str = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    """A site is down: start a task that finds the cause and fixes it with the person."""
    require_feature_http(db, current_user, "work")
    return care.fix_down(db, current_user, guardian_id, body.url)


@router.post("/guardians/{guardian_id}/check")
def check_guardian(guardian_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return care.check_now(db, current_user, guardian_id)
