from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.ai.adapters import ProviderError, complete_with_fallback, stream_complete
from app.ai.registry import list_models
from app.db import get_db
from app.deps import get_current_user, owned_project
from app.models import Conversation, Message, UsageEvent, User
from app.schemas import ChatRequest, InlineEditRequest
from app.services import files as file_service
from app.services.diffing import unified_diff
from app.services.entitlements import limits_for
from app.services.rules import load_project_rules

router = APIRouter(prefix="/api/ai", tags=["ai"])


@router.get("/models")
def models() -> dict:
    return {"models": list_models()}


@router.post("/chat")
async def chat(
    body: ChatRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    if body.project_id:
        owned_project(db, user, body.project_id)

    used = (
        db.query(UsageEvent)
        .filter(UsageEvent.user_id == user.id)
        .with_entities(UsageEvent.tokens_in, UsageEvent.tokens_out)
        .all()
    )
    total_tokens = sum((a or 0) + (b or 0) for a, b in used)
    if total_tokens >= limits_for(user)["tokens_month"]:
        raise HTTPException(status_code=403, detail="Monthly token limit reached for plan")

    conversation = None
    if body.conversation_id:
        conversation = db.get(Conversation, body.conversation_id)
        if not conversation or conversation.user_id != user.id:
            raise HTTPException(status_code=404, detail="Conversation not found")
    else:
        conversation = Conversation(
            user_id=user.id,
            project_id=body.project_id,
            surface=body.surface,
            title=body.message[:80],
            model_id=body.model_id,
        )
        db.add(conversation)
        db.flush()

    db.add(Message(conversation_id=conversation.id, role="user", content=body.message, meta={}))
    history = (
        db.query(Message)
        .filter(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.asc())
        .all()
    )
    context_bits = []
    if body.selection:
        context_bits.append(f"Selected code:\n{body.selection}")
    if body.open_files:
        context_bits.append("Open files: " + ", ".join(body.open_files))
    system = (
        "You are Kernel AI coding assistant used in Kernel IDE and Kernel Agent. "
        "Be precise. Prefer code changes with file paths. Never claim edits succeeded unless confirmed."
    )
    if body.project_id:
        rules = load_project_rules(body.project_id)
        if rules:
            system += f"\n\nProject rules:\n{rules[:6000]}"
    messages = [{"role": "system", "content": system}]
    if body.mentions and body.project_id:
        for path in body.mentions[:8]:
            try:
                context_bits.append(f"@{path}:\n{file_service.read_file(body.project_id, path)[:4000]}")
            except Exception:  # noqa: BLE001
                context_bits.append(f"@{path}: (unreadable)")
    if context_bits:
        messages.append({"role": "user", "content": "\n\n".join(context_bits)})
    for m in history:
        messages.append({"role": m.role, "content": m.content})

    try:
        result = await complete_with_fallback(body.model_id, messages)
    except ProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    db.add(Message(conversation_id=conversation.id, role="assistant", content=result.text, meta={"model": result.model_id}))
    db.add(
        UsageEvent(
            user_id=user.id,
            kind="chat",
            model_id=result.model_id,
            tokens_in=result.tokens_in,
            tokens_out=result.tokens_out,
            cost_micros=(result.tokens_in + result.tokens_out) * 2,
            meta={"conversation_id": str(conversation.id), "surface": body.surface.value},
        )
    )
    db.commit()
    return {
        "conversation_id": str(conversation.id),
        "model_id": result.model_id,
        "content": result.text,
        "tokens_in": result.tokens_in,
        "tokens_out": result.tokens_out,
    }


@router.post("/chat/stream")
async def chat_stream(
    body: ChatRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if body.project_id:
        owned_project(db, user, body.project_id)

    async def gen():
        try:
            messages = [
                {"role": "system", "content": "You are Kernel AI coding assistant."},
                {"role": "user", "content": body.message},
            ]
            async for chunk in stream_complete(body.model_id, messages):
                yield f"data: {json.dumps({'type': 'token', 'text': chunk})}\n\n"
            yield f"data: {json.dumps({'type': 'done'})}\n\n"
        except ProviderError as exc:
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc)})}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


@router.post("/inline-edit")
async def inline_edit(
    body: InlineEditRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Cursor-style Cmd+K inline edit: propose a replacement, optionally apply."""
    owned_project(db, user, body.project_id)
    original = file_service.read_file(body.project_id, body.path)
    selected = body.selection or original
    rules = load_project_rules(body.project_id)
    system = (
        "You perform inline code edits. Return ONLY the replacement code for the selected region "
        "(or full file if no selection). No markdown fences unless the code itself requires them."
    )
    if rules:
        system += f"\n\nProject rules:\n{rules[:4000]}"
    user_msg = (
        f"File: {body.path}\nInstruction: {body.instruction}\n\n"
        f"Code to edit:\n{selected}\n"
    )
    try:
        result = await complete_with_fallback(
            body.model_id,
            [{"role": "system", "content": system}, {"role": "user", "content": user_msg}],
        )
    except ProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    proposed = result.text.strip()
    if proposed.startswith("```"):
        lines = proposed.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        proposed = "\n".join(lines)

    if body.selection:
        if selected not in original:
            raise HTTPException(status_code=400, detail="Selection not found in file; refresh and retry")
        after = original.replace(selected, proposed, 1)
    else:
        after = proposed

    diff = unified_diff(body.path, original, after)
    applied = False
    if body.apply:
        file_service.write_file(body.project_id, body.path, after)
        applied = True

    db.add(
        UsageEvent(
            user_id=user.id,
            kind="inline_edit",
            model_id=result.model_id,
            tokens_in=result.tokens_in,
            tokens_out=result.tokens_out,
            cost_micros=(result.tokens_in + result.tokens_out) * 2,
            meta={"path": body.path, "applied": applied},
        )
    )
    db.commit()
    return {
        "path": body.path,
        "proposed": proposed,
        "diff": diff,
        "applied": applied,
        "model_id": result.model_id,
    }
