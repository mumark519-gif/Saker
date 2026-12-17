"""Saker in Slack: Add to Slack, Slack's events, and linking Slack people to their Saker accounts."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.core.settings import settings
from app.database import SessionLocal, get_db
from app.services import slack_team

router = APIRouter(prefix="/slack", tags=["slack"])


class ProjectChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str | None = Field(default=None, max_length=64)


class LinkBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=10, max_length=400)


@router.get("")
def slack_status(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"available": slack_team.configured(), "workspaces": slack_team.installs(db, current_user)}


@router.post("/install")
def slack_install(current_user: str = Depends(get_current_user)):
    if not slack_team.configured():
        raise HTTPException(503, "Slack isn't set up on this server yet.")
    return {"url": slack_team.install_url(current_user)}


@router.get("/oauth/callback", include_in_schema=False)
def slack_callback(code: str = "", state: str = "", error: str = "", db: Session = Depends(get_db)):
    home = settings.public_base_url.rstrip("/") + "/#/settings/slack"
    if error or not code:
        return RedirectResponse(home + "?slack=cancelled", status_code=302)
    try:
        slack_team.finish_install(db, code, state)
    except ValueError:
        return RedirectResponse(home + "?slack=failed", status_code=302)
    return RedirectResponse(home + "?slack=added", status_code=302)


@router.put("/{install_id}/project")
def slack_project(install_id: str, body: ProjectChoice, current_user: str = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    try:
        slack_team.set_project(db, current_user, install_id, body.project_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"ok": True}


@router.delete("/{install_id}")
def slack_remove(install_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        slack_team.remove(db, current_user, install_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"ok": True}


@router.post("/link")
def slack_link(body: LinkBody, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        team = slack_team.link_account(db, current_user, body.token)
    except ValueError as exc:
        raise HTTPException(410, str(exc)) from exc
    return {"team": team}


def _handle(payload: dict) -> None:
    db = SessionLocal()
    try:
        slack_team.handle_event(db, payload)
    except Exception:  # noqa: BLE001 - logged; Slack already has its 200
        db.rollback()
        import logging

        logging.getLogger(__name__).exception("Slack event failed")
    finally:
        db.close()


@router.post("/events", include_in_schema=False)
async def slack_events(request: Request, background: BackgroundTasks,
                       x_slack_request_timestamp: str | None = Header(default=None),
                       x_slack_signature: str | None = Header(default=None),
                       x_slack_retry_num: str | None = Header(default=None)):
    raw = await request.body()
    if not slack_team.verify_request(raw, x_slack_request_timestamp, x_slack_signature):
        raise HTTPException(401, "Bad signature")
    payload = slack_team.json_body(raw)
    if payload.get("type") == "url_verification":
        return {"challenge": payload.get("challenge", "")}
    if x_slack_retry_num:  # Slack resends when we're slow; the first delivery is already being handled
        return JSONResponse({"ok": True}, headers={"X-Slack-No-Retry": "1"})
    if payload.get("type") == "event_callback":
        background.add_task(_handle, payload)
    return {"ok": True}
