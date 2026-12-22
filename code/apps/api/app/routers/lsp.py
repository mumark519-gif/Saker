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
from app.services import lsp_manager as lsp

router = APIRouter(prefix="/api/lsp", tags=["lsp"])


class StartBody(BaseModel):
    project_id: uuid.UUID
    language_id: str = Field(min_length=1, max_length=64)
    path: str | None = None
    client_init: bool = False


@router.get("/servers")
def servers(user: User = Depends(get_current_user)) -> dict:
    return {"available": lsp.available_servers()}


@router.post("/sessions")
def start(
    body: StartBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    owned_project(db, user, body.project_id)
    language_id = body.language_id
    if body.path and not language_id:
        language_id = lsp.language_for_path(body.path) or ""
    try:
        session = lsp.start_session(user_id=user.id, project_id=body.project_id, language_id=language_id, client_init=body.client_init)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"id": session.id, "language_id": session.language_id, "ws_path": f"/api/lsp/sessions/{session.id}/ws"}


@router.delete("/sessions/{session_id}")
def stop(session_id: str, user: User = Depends(get_current_user)) -> dict:
    session = lsp.get_session(session_id)
    if not session or session.user_id != str(user.id):
        raise HTTPException(status_code=404, detail="Session not found")
    lsp.close_session(session_id)
    return {"ok": True}


@router.websocket("/sessions/{session_id}/ws")
async def lsp_ws(websocket: WebSocket, session_id: str) -> None:
    session_token, subprotocol = websocket_session(websocket)
    await websocket.accept(subprotocol=subprotocol)
    db = SessionLocal()
    try:
        user = user_from_session_token(db, session_token)
        if not user:
            await websocket.close(code=4401)
            return
        session = lsp.get_session(session_id)
        if not session or session.user_id != str(user.id):
            await websocket.close(code=4404)
            return
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[dict] = asyncio.Queue()

        def on_msg(msg: dict) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, msg)

        lsp.subscribe(session_id, on_msg)
        from app.services.files import project_root

        root_uri = project_root(__import__("uuid").UUID(session.project_id)).resolve().as_uri()
        await websocket.send_json(
            {"type": "ready", "language_id": session.language_id, "root_uri": root_uri, "project_id": session.project_id}
        )

        async def pump() -> None:
            while True:
                msg = await queue.get()
                await websocket.send_json(msg)

        task = asyncio.create_task(pump())
        try:
            while True:
                raw = await websocket.receive_text()
                payload = json.loads(raw)
                lsp.send_raw(session_id, payload)
        except (WebSocketDisconnect, json.JSONDecodeError):
            pass
        finally:
            task.cancel()
            lsp.close_session(session_id)
    finally:
        db.close()
