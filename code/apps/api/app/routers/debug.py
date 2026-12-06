from __future__ import annotations

import asyncio
import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import SessionLocal, get_db
from app.deps import get_current_user, owned_project, user_from_session_token, websocket_session
from app.models import User
from app.config import get_settings
from app.services import dap_client as dap

router = APIRouter(prefix="/api/debug", tags=["debug"])


class StartDebugBody(BaseModel):
    project_id: uuid.UUID
    adapter: str = "python"
    program: str = Field(min_length=1, max_length=500)
    args: list[str] = Field(default_factory=list)


class BreakpointsBody(BaseModel):
    path: str
    lines: list[int]


class CommandBody(BaseModel):
    command: str
    arguments: dict = Field(default_factory=dict)


@router.get("/adapters")
def adapters(user: User = Depends(get_current_user)) -> dict:
    return {"available": dap.available_adapters()}


@router.post("/sessions")
def start(
    body: StartDebugBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    owned_project(db, user, body.project_id)
    if not get_settings().host_shell_allowed:
        # The debugger runs the program on this host, so it's off until it can run in a sandbox.
        raise HTTPException(status_code=403, detail="The debugger isn't available on the web yet.")
    try:
        session = dap.start_session(
            user_id=user.id,
            project_id=body.project_id,
            adapter=body.adapter,
            program=body.program,
            args=body.args,
        )
    except (RuntimeError, FileNotFoundError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"id": session.id, "adapter": session.adapter, "ws_path": f"/api/debug/sessions/{session.id}/ws"}


@router.post("/sessions/{session_id}/breakpoints")
def breakpoints(session_id: str, body: BreakpointsBody, user: User = Depends(get_current_user)) -> dict:
    session = dap.get_session(session_id)
    if not session or session.user_id != str(user.id):
        raise HTTPException(status_code=404, detail="Session not found")
    dap.set_breakpoints(session_id, body.path, body.lines)
    return {"ok": True}


@router.post("/sessions/{session_id}/command")
def command(session_id: str, body: CommandBody, user: User = Depends(get_current_user)) -> dict:
    session = dap.get_session(session_id)
    if not session or session.user_id != str(user.id):
        raise HTTPException(status_code=404, detail="Session not found")
    seq = dap.send_command(session_id, body.command, body.arguments)
    return {"ok": True, "seq": seq}


@router.delete("/sessions/{session_id}")
def stop(session_id: str, user: User = Depends(get_current_user)) -> dict:
    session = dap.get_session(session_id)
    if not session or session.user_id != str(user.id):
        raise HTTPException(status_code=404, detail="Session not found")
    dap.close_session(session_id)
    return {"ok": True}


@router.websocket("/sessions/{session_id}/ws")
async def debug_ws(websocket: WebSocket, session_id: str) -> None:
    session_token, subprotocol = websocket_session(websocket)
    await websocket.accept(subprotocol=subprotocol)
    db = SessionLocal()
    try:
        user = user_from_session_token(db, session_token)
        if not user:
            await websocket.close(code=4401)
            return
        session = dap.get_session(session_id)
        if not session or session.user_id != str(user.id):
            await websocket.close(code=4404)
            return
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[dict] = asyncio.Queue()

        def on_msg(msg: dict) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, msg)

        dap.subscribe(session_id, on_msg)
        await websocket.send_json({"type": "ready", "adapter": session.adapter})

        async def pump() -> None:
            while True:
                msg = await queue.get()
                await websocket.send_json(msg)

        task = asyncio.create_task(pump())
        try:
            while True:
                raw = await websocket.receive_text()
                payload = json.loads(raw)
                cmd = str(payload.get("command") or "")
                if cmd:
                    dap.send_command(session_id, cmd, payload.get("arguments") or {})
        except (WebSocketDisconnect, json.JSONDecodeError):
            pass
        finally:
            task.cancel()
            dap.close_session(session_id)
    finally:
        db.close()
