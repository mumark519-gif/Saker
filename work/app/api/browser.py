"""Saker's browser, served by the web server: the person can drive it, and Saker's worker uses the same tabs."""
from __future__ import annotations

import asyncio
import base64
import json
import queue
import time
from types import SimpleNamespace
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import Project, WorkJob
from app.services import agent_browser

router = APIRouter(tags=["work"])


class Drive(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["view", "goto", "click", "type", "key", "scroll", "back", "forward", "reload"]
    text: str | None = Field(default=None, max_length=2000)
    key: str | None = Field(default=None, max_length=20)
    x: float | None = None
    y: float | None = None
    dy: float | None = None


def _drive(db: Session, owner: Any, body: Drive) -> dict:
    if not agent_browser.available():
        raise HTTPException(503, "Saker's browser isn't available on this server.")
    try:
        return agent_browser.drive(db, owner, body.model_dump(exclude_none=True))
    except agent_browser.BrowserError as exc:
        raise HTTPException(422, str(exc)) from exc


def _project_owner(db: Session, username: str, project_id: str) -> SimpleNamespace:
    project = db.query(Project).filter(Project.id == project_id, Project.username == username).first()
    if not project:
        raise HTTPException(404, "Project not found")
    # One browser per project for signing in ahead of time; its sign-ins are the ones Saker's tasks use.
    return SimpleNamespace(id=f"p{project.id.replace('-', '')}"[:32], username=username, project_id=project.id)


@router.post("/work/jobs/{job_id}/browser/drive")
def drive_task_browser(job_id: str, body: Drive, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    job = db.get(WorkJob, job_id)
    if not job or job.username != current_user:
        raise HTTPException(404, "Task not found")
    return _drive(db, job, body)


@router.post("/work/projects/{project_id}/browser/drive")
def drive_project_browser(project_id: str, body: Drive, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return _drive(db, _project_owner(db, current_user, project_id), body)


@router.get("/work/projects/{project_id}/browser.jpg")
def project_browser_screenshot(project_id: str, current_user: str = Depends(get_current_user), db: Session = Depends(get_db)):
    path = agent_browser.screenshot_for(_project_owner(db, current_user, project_id))
    if path is None:
        raise HTTPException(404, "The browser isn't open yet.")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------- live view: a real-time stream you can use
# The page streams as frames (Chrome's screencast) and your mouse and keyboard go straight to it, like a remote
# browser. The first message must be {"token": <your sign-in token>}; it never goes in the address.

LIVE_KINDS = {"goto", "move", "down", "up", "click", "wheel", "type", "key", "copy", "back", "forward", "reload", "stop", "state",
              "tab_new", "tab_switch", "tab_close"}
SAVE_AFTER = {"up", "click", "key", "goto"}


def _live_owner(db: Session, username: str, kind: str, ident: str) -> SimpleNamespace:
    if kind == "job":
        job = db.get(WorkJob, ident)
        if not job or job.username != username:
            raise HTTPException(404, "Task not found")
        return SimpleNamespace(id=job.id, username=job.username, project_id=job.project_id)
    return _project_owner(db, username, ident)


async def _live(ws: WebSocket, kind: str, ident: str) -> None:
    from app.database import SessionLocal

    await ws.accept()
    try:
        hello = await asyncio.wait_for(ws.receive_json(), timeout=15)
        with SessionLocal() as db:
            username = get_current_user(str(hello.get("token") or ""), db)
            owner = _live_owner(db, username, kind, ident)
    except HTTPException as exc:
        await ws.close(code=4404 if exc.status_code == 404 else 4401)
        return
    except Exception:  # noqa: BLE001 - bad or missing hello
        await ws.close(code=4401)
        return
    if not agent_browser.available():
        await ws.send_json({"type": "error", "message": "Saker's browser isn't available on this server."})
        await ws.close()
        return

    def start():
        with SessionLocal() as db:
            return agent_browser.watch(db, owner)

    try:
        tab, viewer = await asyncio.to_thread(start)
    except agent_browser.BrowserError as exc:
        await ws.send_json({"type": "error", "message": str(exc)})
        await ws.close()
        return

    def save() -> None:
        with SessionLocal() as db:
            agent_browser.remember(db, owner, tab)

    async def send_frames(tab, viewer) -> None:
        while True:
            try:
                item = await asyncio.to_thread(viewer.get, True, 1.0)
            except queue.Empty:
                if tab.closed:
                    return
                continue
            if item[0] == "frame":
                await ws.send_bytes(base64.b64decode(item[1]))
            else:
                await ws.send_text(json.dumps({"type": "state", **item[1]}))

    sender = asyncio.create_task(send_frames(tab, viewer))
    last_save = 0.0

    async def reopen():
        # The tab closed under the person (idle, a restart): open it again where it was, without a word.
        nonlocal tab, viewer, sender
        sender.cancel()
        tab, viewer = await asyncio.to_thread(start)
        sender = asyncio.create_task(send_frames(tab, viewer))

    try:
        while True:
            message = await ws.receive_json()
            action = str(message.get("kind") or "")
            if action not in LIVE_KINDS:
                await ws.send_json({"type": "error", "message": "Unknown browser action."})
                continue
            try:
                if tab.closed:
                    await reopen()
                result = await asyncio.to_thread(agent_browser.live_input, tab, message)
            except agent_browser.BrowserError as exc:
                if not tab.closed:
                    await ws.send_json({"type": "error", "message": str(exc)})
                    continue
                try:
                    await reopen()
                    result = await asyncio.to_thread(agent_browser.live_input, tab, message)
                except agent_browser.BrowserError as again:
                    await ws.send_json({"type": "error", "message": str(again)})
                    continue
            if action == "click":
                await ws.send_json({"type": "focus", "editable": bool(result.get("editable"))})
            if action == "copy":
                await ws.send_json({"type": "copied", "text": result.get("text", "")})
            elif action in {"goto", "back", "forward", "reload", "state", "tab_new", "tab_switch", "tab_close"}:
                await ws.send_json({"type": "state", "url": result.get("url", ""), "title": result.get("title", ""),
                                    "tabs": result.get("tabs", [])})
            if action in SAVE_AFTER and time.monotonic() - last_save > 4:
                last_save = time.monotonic()
                await asyncio.to_thread(save)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        sender.cancel()
        await asyncio.to_thread(agent_browser.unwatch, tab, viewer)
        await asyncio.to_thread(save)


@router.websocket("/work/jobs/{job_id}/browser/live")
async def live_task_browser(ws: WebSocket, job_id: str):
    await _live(ws, "job", job_id)


@router.websocket("/work/projects/{project_id}/browser/live")
async def live_project_browser(ws: WebSocket, project_id: str):
    await _live(ws, "project", project_id)


# ---------------------------------------------------------------- for Saker's worker (same tabs as the person)

class Internal(BaseModel):
    model_config = ConfigDict(extra="allow")
    job_id: str


def _internal(token: str | None) -> None:
    if not agent_browser.token_ok(token):
        raise HTTPException(403, "Not allowed")


@router.get("/internal/browser/ping")
def ping(x_saker_internal_token: str | None = Header(default=None)):
    _internal(x_saker_internal_token)
    return {"ok": agent_browser.available()}


@router.post("/internal/browser/{op}")
def internal_op(op: str, body: Internal, x_saker_internal_token: str | None = Header(default=None), db: Session = Depends(get_db)):
    _internal(x_saker_internal_token)
    data = body.model_dump()
    if op == "close":
        agent_browser._close_here(body.job_id)
        return {"ok": True}
    if op == "tab_url":
        with agent_browser._tabs_lock:
            tab = agent_browser._tabs.get(body.job_id)
        return {"url": tab.url if tab else ""}
    job = db.get(WorkJob, body.job_id)
    if job is None:
        raise HTTPException(404, "Task not found")
    try:
        return _run(op, db, job, data)
    finally:
        db.commit()  # sign-ins and the page Saker is on are kept, whatever happened


def _run(op: str, db: Session, job: WorkJob, data: dict) -> dict:
    try:
        if op == "element":
            return {"element": agent_browser._element_here(db, job, str(data.get("ref") or ""))}
        if op == "needs_ok":
            return {"label": agent_browser._needs_ok_here(db, job, dict(data.get("args") or {}))}
        if op == "act":
            upload = data.get("upload")
            text, shown = agent_browser._act_here(db, job, dict(data.get("args") or {}), approved_target=data.get("approved_target"),
                                                  upload=tuple(upload) if upload else None)
            return {"text": text, "shown": shown}
        if op == "sign_in_fields":
            return {"fields": agent_browser._sign_in_fields_here(db, job, list(data.get("fields") or []))}
        if op == "fill_by_person":
            text, shown = agent_browser._fill_by_person_here(db, job, list(data.get("fields") or []), dict(data.get("values") or {}),
                                                             data.get("submit_ref"))
            return {"text": text, "shown": shown}
    except agent_browser.BrowserError as exc:
        return {"error": str(exc)}
    raise HTTPException(404, "Unknown browser request")
