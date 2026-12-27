"""Saker for Chrome: link a browser, and the extension's long-poll for steps (see services/chrome_link.py)."""
from __future__ import annotations

import asyncio
import time
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import SessionLocal, get_db
from app.services import chrome_link

router = APIRouter(prefix="/chrome", tags=["chrome"])


class CodeFor(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["chrome", "pc"] = "chrome"


@router.post("/code")
def link_code(body: CodeFor | None = None, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """A one-time code to link the Saker for Chrome extension, or this computer in Saker for desktop (kind "pc")."""
    kind = body.kind if body else "chrome"
    return {"code": chrome_link.new_code(db, current_user, kind), "minutes": chrome_link.CODE_MINUTES, "kind": kind}


@router.get("/devices")
def linked(current_user: str = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return {"devices": chrome_link.devices(db, current_user)}


@router.delete("/devices/{device_id}", status_code=204)
def unlink(device_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    chrome_link.unlink(db, current_user, device_id)


class Pair(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=6, max_length=40)
    name: str = Field(default="Chrome", max_length=120)


@router.post("/pair")
def pair(body: Pair, db: Session = Depends(get_db)) -> dict:
    """Called by the extension with the code the person typed. Returns the device token, once."""
    try:
        token = chrome_link.pair(db, body.code, body.name)
        # Whose account it now belongs to, so the person sees it if they followed someone else's link.
        return {"token": token, "account": chrome_link.account_name(db, chrome_link.device_for(db, token).username)}
    except chrome_link.ChromeError as exc:
        raise HTTPException(400, str(exc)) from exc


def _device(db: Session, token: str | None):
    try:
        return chrome_link.device_for(db, token or "")
    except chrome_link.ChromeError as exc:
        raise HTTPException(401, str(exc)) from exc


@router.post("/unlink", status_code=204)
def unlink_self(x_saker_chrome: str | None = Header(default=None), db: Session = Depends(get_db)) -> None:
    """Signing out in the extension: its key stops working here too."""
    device = _device(db, x_saker_chrome)
    chrome_link.unlink(db, device.username, device.id)


def _take(token: str | None) -> dict:
    """One quick look for a queued step, in its own short session."""
    with SessionLocal() as db:
        device = _device(db, token)
        name = device.name
        return {"command": chrome_link.next_command(db, device, wait=0), "name": name}


def _still_waiting(token: str | None) -> dict | None:
    with SessionLocal() as db:
        device_id = _device(db, token).id  # unlinked while it waited: tell it so
        db.rollback()
        return {"command": None} if chrome_link.has_command(db, device_id) else None


@router.get("/next")
async def next_step(x_saker_chrome: str | None = Header(default=None)) -> dict:
    """The extension waits here (up to 25 seconds) for the next step to run. Every open Chrome is always waiting, so
    the wait itself holds no thread and no database connection."""
    found = await run_in_threadpool(_take, x_saker_chrome)
    deadline = time.monotonic() + chrome_link.POLL_SECONDS
    while found["command"] is None and time.monotonic() < deadline:
        await asyncio.sleep(0.4)
        if await run_in_threadpool(_still_waiting, x_saker_chrome):
            found = await run_in_threadpool(_take, x_saker_chrome)
    return found


class Result(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=8, max_length=40)
    ok: bool
    result: dict[str, Any] = Field(default_factory=dict)


@router.post("/result")
def step_result(body: Result, x_saker_chrome: str | None = Header(default=None), db: Session = Depends(get_db)) -> dict:
    device = _device(db, x_saker_chrome)
    try:
        chrome_link.finish(db, device, body.id, body.ok, body.result)
    except chrome_link.ChromeError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"ok": True}


# ---------------------------------------------------------------- tasks started from the side panel

class TabInfo(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: int
    url: str = Field(default="", max_length=2000)
    title: str = Field(default="", max_length=300)


class PanelTask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goal: str = Field(min_length=1, max_length=20000)
    tab: TabInfo | None = None
    # More tabs the person shared ("All tabs in this window"), like Claude in Chrome's multi-tab work.
    tabs: list[TabInfo] = Field(default_factory=list, max_length=12)
    time_zone: str | None = Field(default=None, max_length=64)
    # act: Saker works on its own. ask: it asks before each step. plan: it shows a plan once, then works on its own.
    mode: Literal["act", "ask", "plan"] = "act"
    model: str | None = Field(default=None, max_length=80)


@router.post("/tasks", status_code=201)
def start_task(body: PanelTask, x_saker_chrome: str | None = Header(default=None), db: Session = Depends(get_db)) -> dict:
    """Start a Saker task from the extension's side panel, optionally on the tab the person shared."""
    device = _device(db, x_saker_chrome)
    try:
        return chrome_link.start_task(db, device, body.goal, body.tab.model_dump() if body.tab else None, body.time_zone,
                                      tabs=[t.model_dump() for t in body.tabs], mode=body.mode, model=body.model)
    except PermissionError as exc:
        raise HTTPException(429, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/models")
def models(x_saker_chrome: str | None = Header(default=None), db: Session = Depends(get_db)) -> dict:
    """The model picker in the side panel: the same choices as Saker's message bar."""
    from app.services import work_models

    device = _device(db, x_saker_chrome)
    return work_models.list_choices(work_models.person_plan(db, device.username))


@router.get("/tasks/{job_id}")
def task_status(job_id: str, x_saker_chrome: str | None = Header(default=None), db: Session = Depends(get_db)) -> dict:
    device = _device(db, x_saker_chrome)
    try:
        return chrome_link.task_status(db, device, job_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


class PanelReply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=20_000)
    tab: TabInfo | None = None
    time_zone: str | None = Field(default=None, max_length=64)
    model: str | None = Field(default=None, max_length=80)


class PanelDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approve: bool


@router.post("/tasks/{job_id}/reply")
def reply_task(job_id: str, body: PanelReply, x_saker_chrome: str | None = Header(default=None), db: Session = Depends(get_db)) -> dict:
    """Continue the chat from the side panel, or answer Saker's question."""
    device = _device(db, x_saker_chrome)
    try:
        return chrome_link.reply_task(db, device, job_id, body.text, body.tab.model_dump() if body.tab else None,
                                      body.time_zone, body.model)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(429, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/tasks/{job_id}/decision")
def decide_task(job_id: str, body: PanelDecision, x_saker_chrome: str | None = Header(default=None),
                db: Session = Depends(get_db)) -> dict:
    """Approve or decline what Saker is waiting on, right in the side panel."""
    device = _device(db, x_saker_chrome)
    try:
        return chrome_link.decide_task(db, device, job_id, body.approve)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/tasks/{job_id}/stop")
def stop_task(job_id: str, x_saker_chrome: str | None = Header(default=None), db: Session = Depends(get_db)) -> dict:
    device = _device(db, x_saker_chrome)
    try:
        return chrome_link.stop_task(db, device, job_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
