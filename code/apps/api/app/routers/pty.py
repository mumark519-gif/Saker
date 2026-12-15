from __future__ import annotations

import asyncio
import json
import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import SessionLocal, get_db
from app.deps import (
    get_current_user,
    owned_project,
    user_from_session_token,
    websocket_session,
)
from app.models import User
from app.services import pty_sessions as pty

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/pty", tags=["pty"])


class CreatePtyBody(BaseModel):
    project_id: uuid.UUID
    cols: int = Field(default=80, ge=20, le=400)
    rows: int = Field(default=24, ge=5, le=200)
    shell: str | None = None
    sandbox_id: str | None = None


@router.get("/sessions")
def list_sessions(user: User = Depends(get_current_user)) -> dict:
    return {"sessions": pty.list_sessions(str(user.id))}


@router.post("/sessions")
def create_session(
    body: CreatePtyBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    owned_project(db, user, body.project_id)
    container = None
    if body.sandbox_id:
        from app.services.sandbox_fleet import get_instance

        inst = get_instance(body.sandbox_id)
        if not inst or inst.user_id != str(user.id) or inst.status != "running":
            raise HTTPException(status_code=400, detail="Sandbox not running for PTY")
        container = inst.container_id or inst.labels.get("name")
    try:
        session = pty.create_session(
            user_id=user.id,
            project_id=body.project_id,
            cols=body.cols,
            rows=body.rows,
            shell=body.shell,
            sandbox_container=container,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=str(exc) or "The terminal couldn't open. Try again.") from exc
    return {
        "id": session.id,
        "mode": session.mode,
        "cols": session.cols,
        "rows": session.rows,
        "cwd": session.cwd,
        "ws_path": f"/api/pty/sessions/{session.id}/ws",
    }


@router.delete("/sessions/{session_id}")
def delete_session(session_id: str, user: User = Depends(get_current_user)) -> dict:
    session = pty.get_session(session_id)
    if not session or session.user_id != str(user.id):
        raise HTTPException(status_code=404, detail="Session not found")
    pty.close_session(session_id)
    return {"ok": True}


@router.websocket("/sessions/{session_id}/ws")
async def pty_ws(websocket: WebSocket, session_id: str) -> None:
    session_token, subprotocol = websocket_session(websocket)
    await websocket.accept(subprotocol=subprotocol)
    db = SessionLocal()
    try:
        user = user_from_session_token(db, session_token)
        if not user:
            await websocket.send_json({"type": "error", "message": "Unauthorized"})
            await websocket.close(code=4401)
            return
        session = pty.get_session(session_id)
        if not session or session.user_id != str(user.id):
            await websocket.send_json({"type": "error", "message": "Session not found"})
            await websocket.close(code=4404)
            return

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[bytes] = asyncio.Queue()

        def on_out(data: bytes) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, data)

        pty.subscribe(session_id, on_out)
        await websocket.send_json({"type": "ready", "mode": session.mode, "id": session_id})

        async def pump_out() -> None:
            while True:
                data = await queue.get()
                await websocket.send_bytes(data)

        out_task = asyncio.create_task(pump_out())
        try:
            while True:
                message = await websocket.receive()
                if message.get("type") == "websocket.disconnect":
                    break
                if message.get("bytes") is not None:
                    pty.write_stdin(session_id, message["bytes"])
                elif message.get("text") is not None:
                    text = message["text"]
                    if text.startswith("{"):
                        try:
                            payload = json.loads(text)
                        except json.JSONDecodeError:
                            pty.write_stdin(session_id, text.encode("utf-8"))
                            continue
                        if payload.get("type") == "resize":
                            pty.resize(session_id, int(payload.get("cols") or 80), int(payload.get("rows") or 24))
                        elif payload.get("type") == "input":
                            pty.write_stdin(session_id, str(payload.get("data") or "").encode("utf-8"))
                    else:
                        pty.write_stdin(session_id, text.encode("utf-8"))
        except WebSocketDisconnect:
            pass
        finally:
            out_task.cancel()
            # Closing the panel or the page only detaches: the shell and its output stay for when it's opened again.
            pty.unsubscribe(session_id, on_out)
    finally:
        db.close()
