"""Saker Connect routes: pair a computer, check it's online, and the WebSocket it holds open."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from app import db as app_db
from app.db import get_db
from app.deps import get_current_user, owned_project
from app.models import Project, User
from app.services import bridge

logger = logging.getLogger(__name__)
# Each connected computer always has one thread waiting for its next request. They get their own pool: the shared one
# is small (a few per CPU), and a handful of connected folders would leave nothing for the rest of the server.
_WAITERS = ThreadPoolExecutor(max_workers=400, thread_name_prefix="bridge-wait")

router = APIRouter(prefix="/api/bridge", tags=["bridge"])


@router.post("/pair")
def pair(user: User = Depends(get_current_user)) -> dict:
    """A short code the person types into Saker Connect on their computer. Valid for 10 minutes, once."""
    return {"code": bridge.new_pairing_code(user.id), "expires_in": bridge.PAIR_TTL}


@router.get("/projects/{project_id}/status")
def status(project_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    project = owned_project(db, user, project_id)
    info = bridge.online_info(project.id) if project.local_path else None
    return {"local": bool(project.local_path), "online": bool(info), "folder": (info or {}).get("folder"),
            "os": (info or {}).get("os"), "path": project.local_path}


@router.get("/pending")
def pending(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    """Folders of this person's that are connected right now (for the 'waiting for your computer' screen)."""
    rows = db.query(Project).filter(Project.owner_id == user.id, Project.local_path.isnot(None)).all()
    return {"projects": [{"id": str(p.id), "name": p.name, "online": bool(bridge.online_info(p.id))} for p in rows]}


def _attach(hello: dict) -> tuple[uuid.UUID, str, str | None] | str:
    """Find or create the project for this computer. Returns (project_id, name, new token) or an error message."""
    folder = str(hello.get("folder") or "My folder").strip()[:120] or "My folder"
    path = str(hello.get("path") or "").strip()[:1000]
    with app_db.SessionLocal() as db:
        token = str(hello.get("token") or "")
        if token:
            device = bridge.device_from_token(token)
            if device:
                user_id, project_id = device
                project = db.get(Project, project_id)
                if project and project.owner_id == user_id:
                    return project.id, project.name, None
        user_id = bridge.redeem_pairing_code(str(hello.get("code") or ""))
        if not user_id:
            return "That code isn't valid or has expired. Get a new one in Saker under Connect your computer."
        user = db.get(User, user_id)
        if not user:
            return "That account no longer exists."
        project = (
            db.query(Project).filter(Project.owner_id == user.id, Project.local_path == path).first() if path else None
        )
        if not project:
            from app.services.entitlements import limits_for

            if db.query(Project).filter(Project.owner_id == user.id).count() >= limits_for(user)["projects"]:
                return "You've reached the project limit on your plan."
            project = Project(owner_id=user.id, name=folder, description="On your computer", local_path=path or folder)
            db.add(project)
            db.commit()
            db.refresh(project)
        return project.id, project.name, bridge.issue_device_token(user.id, project.id)


@router.websocket("/ws")
async def bridge_ws(ws: WebSocket) -> None:
    await ws.accept()
    try:
        hello = await asyncio.wait_for(ws.receive_json(), timeout=20)
    except Exception:  # noqa: BLE001
        await ws.close(code=1008)
        return
    if not isinstance(hello, dict) or hello.get("type") != "hello":
        await ws.close(code=1008)
        return
    attached = await asyncio.to_thread(_attach, hello)
    if isinstance(attached, str):
        await ws.send_json({"type": "error", "message": attached})
        await ws.close(code=1008)
        return
    project_id, name, token = attached
    bridge.mark_local(project_id)
    info = {"folder": str(hello.get("folder") or name)[:120], "os": str(hello.get("os") or "")[:40], "since": int(time.time())}
    bridge.set_online(project_id, info)
    await ws.send_json({"type": "welcome", "project_id": str(project_id), "name": name, "token": token})
    logger.info("Saker Connect online for project %s", project_id)

    async def pump() -> None:
        while True:
            req = await asyncio.get_running_loop().run_in_executor(_WAITERS, bridge.next_request, project_id, 1.0)
            if req:
                await ws.send_json({"type": "req", **req})

    async def heartbeat() -> None:
        while True:
            await asyncio.sleep(20)
            bridge.set_online(project_id, info)

    tasks = [asyncio.create_task(pump()), asyncio.create_task(heartbeat())]
    try:
        while True:
            msg = await ws.receive_json()
            if not isinstance(msg, dict):
                continue
            if msg.get("type") == "res":
                bridge.deliver(str(msg.get("id") or ""), {
                    "ok": bool(msg.get("ok")), "result": msg.get("result"),
                    "error": msg.get("error"), "status": msg.get("status"),
                })
            elif msg.get("type") == "ping":
                bridge.set_online(project_id, info)
                await ws.send_json({"type": "pong"})
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        for t in tasks:
            t.cancel()
        for t in tasks:
            with contextlib.suppress(BaseException):
                await t
        bridge.set_offline(project_id)
        logger.info("Saker Connect offline for project %s", project_id)


def require_online(project: Project) -> None:
    if project.local_path and not bridge.online_info(project.id):
        raise HTTPException(status_code=409, detail=bridge.NOT_CONNECTED)
