from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, owned_project
from app.models import User
from app.services import environments

router = APIRouter(prefix="/api/environments", tags=["environments"])


class EnvironmentBody(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    network: str = Field(default="on", pattern="^(on|off)$")
    setup: str = Field(default="", max_length=8000)
    # New or changed values; null removes a variable. Names left out are kept as they are.
    variables: dict[str, str | None] = Field(default_factory=dict)


class ChooseBody(BaseModel):
    environment_id: str = Field(min_length=1, max_length=40)


@router.get("")
def list_environments(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    return {"environments": environments.list_for(db, user.id)}


@router.post("")
def create_environment(body: EnvironmentBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    try:
        return environments.save(db, user.id, body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.put("/{env_id}")
def update_environment(env_id: str, body: EnvironmentBody, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    if env_id == "default":
        raise HTTPException(status_code=422, detail="The default environment can't be changed. Create a new one.")
    try:
        return environments.save(db, user.id, body.model_dump(), env_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("/{env_id}")
def delete_environment(env_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    try:
        environments.delete(db, user.id, env_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"ok": True}


@router.get("/projects/{project_id}")
def project_environment(project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    owned_project(db, user, project_id)
    return {"environment_id": environments.chosen_id(db, user.id, project_id)}


@router.put("/projects/{project_id}")
def choose_project_environment(project_id: uuid.UUID, body: ChooseBody, db: Session = Depends(get_db),
                               user: User = Depends(get_current_user)) -> dict:
    owned_project(db, user, project_id)
    try:
        env = environments.choose(db, user.id, project_id, body.environment_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"environment_id": env["id"], "environment": env}
