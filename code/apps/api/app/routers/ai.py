from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.ai.adapters import ProviderError, complete_with_fallback, set_effort, stream_complete
from app.ai.registry import bind_user_keys
from app.services.provider_keys import bind_for_user, user_keys
from app.ai.registry import list_models, provider_health
from app.db import SessionLocal, get_db
from app.deps import get_optional_user, get_current_user, owned_project
from app.models import AgentSurface, AgentTask, Conversation, Message, UsageEvent, User
from app.schemas import ChatRequest, InlineCompleteRequest, InlineEditRequest
from app.services import files as file_service
from app.services.diffing import unified_diff
from app.services.credits import debit_usage, require_usage
from app.services.entitlements import limits_for
from app.services.rules import load_project_rules
from app.services.skills import list_project_skills, resolve_skills_for_prompt

router = APIRouter(prefix="/api/ai", tags=["ai"])


def _message_out(m: Message) -> dict:
    return {
        "id": str(m.id),
        "role": m.role,
        "content": m.content,
        "meta": m.meta or {},
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


def _history_text(db: Session, m: Message) -> str:
    """An agent run kept in a chat stands in for its summary when the chat continues."""
    task_id = (m.meta or {}).get("agent_task_id")
    if not task_id:
        return m.content
    try:
        task = db.get(AgentTask, uuid.UUID(str(task_id)))
    except ValueError:
        task = None
    summary = str(((task.result or {}).get("summary") if task else "") or "").strip()
    return summary or "(The agent run did not finish.)"


def _conversation_updated_at(db: Session, conversation_id: uuid.UUID, created_at):
    from sqlalchemy import func

    row = (
        db.query(func.max(Message.created_at))
        .filter(Message.conversation_id == conversation_id)
        .scalar()
    )
    return row or created_at


@router.get("/conversations")
def list_conversations(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    rows = (
        db.query(Conversation)
        .filter(Conversation.user_id == user.id)
        .order_by(Conversation.created_at.desc())
        .all()
    )
    items = []
    for c in rows:
        updated = _conversation_updated_at(db, c.id, c.created_at)
        first_user = (
            db.query(Message)
            .filter(Message.conversation_id == c.id, Message.role == "user")
            .order_by(Message.created_at.asc())
            .first()
        )
        snippet = (c.title or "").strip() or (first_user.content[:120] if first_user else "")
        items.append(
            {
                "id": str(c.id),
                "title": c.title,
                "snippet": snippet,
                "updated_at": updated.isoformat() if updated else None,
                "model_id": c.model_id,
                "surface": c.surface.value,
                "project_id": str(c.project_id) if c.project_id else None,
            }
        )
    items.sort(key=lambda x: x["updated_at"] or "", reverse=True)
    return {"conversations": items}


@router.get("/conversations/{conversation_id}")
def get_conversation(
    conversation_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    conversation = db.get(Conversation, conversation_id)
    if not conversation or conversation.user_id != user.id:
        raise HTTPException(status_code=404, detail="Conversation not found")
    messages = (
        db.query(Message)
        .filter(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.asc())
        .all()
    )
    updated = _conversation_updated_at(db, conversation.id, conversation.created_at)
    return {
        "id": str(conversation.id),
        "title": conversation.title,
        "model_id": conversation.model_id,
        "surface": conversation.surface.value,
        "project_id": str(conversation.project_id) if conversation.project_id else None,
        "created_at": conversation.created_at.isoformat() if conversation.created_at else None,
        "updated_at": updated.isoformat() if updated else None,
        "messages": [_message_out(m) for m in messages],
    }


@router.delete("/conversations/{conversation_id}")
def delete_conversation(
    conversation_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    conversation = db.get(Conversation, conversation_id)
    if not conversation or conversation.user_id != user.id:
        raise HTTPException(status_code=404, detail="Conversation not found")
    db.delete(conversation)
    db.commit()
    return {"ok": True}


class ConversationRename(BaseModel):
    title: str = Field(min_length=1, max_length=200)


@router.patch("/conversations/{conversation_id}")
def rename_conversation(
    conversation_id: uuid.UUID,
    body: ConversationRename,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    conversation = db.get(Conversation, conversation_id)
    if not conversation or conversation.user_id != user.id:
        raise HTTPException(status_code=404, detail="Conversation not found")
    conversation.title = body.title.strip()[:200]
    db.commit()
    return {"id": str(conversation.id), "title": conversation.title}


@router.post("/conversations/{conversation_id}/share")
def share_conversation(conversation_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    from app.services import org_security

    if not org_security.sharing_allowed(db, user):
        raise HTTPException(status_code=403, detail="Your team has turned off public share links.")
    """A read-only link to this chat. Anyone with it can read the chat, not your files or your account."""
    import secrets

    conversation = db.get(Conversation, conversation_id)
    if not conversation or conversation.user_id != user.id:
        raise HTTPException(status_code=404, detail="Chat not found")
    if not conversation.share_token:
        conversation.share_token = secrets.token_urlsafe(24)
        db.commit()
    return {"token": conversation.share_token, "path": f"/share/{conversation.share_token}"}


@router.delete("/conversations/{conversation_id}/share")
def unshare_conversation(conversation_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    conversation = db.get(Conversation, conversation_id)
    if not conversation or conversation.user_id != user.id:
        raise HTTPException(status_code=404, detail="Chat not found")
    conversation.share_token = None
    db.commit()
    return {"ok": True}


@router.get("/shared/{token}")
def shared_conversation(token: str, db: Session = Depends(get_db)) -> dict:
    """The public, read-only view of a shared chat. No sign-in."""
    if not token or len(token) > 64:
        raise HTTPException(status_code=404, detail="This link doesn't work anymore.")
    conversation = db.query(Conversation).filter(Conversation.share_token == token).first()
    if not conversation:
        raise HTTPException(status_code=404, detail="This link doesn't work anymore.")
    rows = db.query(Message).filter(Message.conversation_id == conversation.id).order_by(Message.created_at.asc()).all()
    messages = []
    for m in rows:
        if m.role not in {"user", "assistant"}:
            continue
        text = _history_text(db, m)
        if m.role == "user":
            text = text.split("\n\nAttachments:\n", 1)[0]
        messages.append({"role": m.role, "content": text})
    return {"title": conversation.title, "created_at": conversation.created_at.isoformat() if conversation.created_at else None,
            "messages": messages}


@router.post("/conversations/{conversation_id}/undo-last")
def undo_last_turn(
    conversation_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Remove the last question and its answer, so "Try again" replaces them instead of adding a copy."""
    conversation = db.get(Conversation, conversation_id)
    if not conversation or conversation.user_id != user.id:
        raise HTTPException(status_code=404, detail="Conversation not found")
    # Same order the chat shows, so the last two are exactly what the person sees at the bottom.
    ordered = (db.query(Message).filter(Message.conversation_id == conversation.id)
               .order_by(Message.created_at.asc()).all())
    rows = list(reversed(ordered[-2:]))
    if len(rows) < 2 or rows[0].role != "assistant" or rows[1].role != "user":
        raise HTTPException(status_code=409, detail="There's nothing to try again.")
    text = rows[1].content
    for row in rows:
        db.delete(row)
    db.commit()
    return {"text": text}


class AgentTurn(BaseModel):
    task_id: uuid.UUID
    text: str = Field(min_length=1, max_length=20_000)
    conversation_id: uuid.UUID | None = None


@router.post("/conversations/agent-turn")
def record_agent_turn(
    body: AgentTurn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Keep an agent run inside the chat it started from, so it shows in Recents and reopens with the chat."""
    task = db.get(AgentTask, body.task_id)
    if not task or task.user_id != user.id:
        raise HTTPException(status_code=404, detail="Task not found")
    if body.conversation_id:
        conversation = db.get(Conversation, body.conversation_id)
        if not conversation or conversation.user_id != user.id:
            raise HTTPException(status_code=404, detail="Conversation not found")
    else:
        conversation = Conversation(user_id=user.id, project_id=task.project_id, surface=AgentSurface.agent,
                                    title=body.text.strip()[:80] or "New chat", model_id=task.model_id)
        db.add(conversation)
        db.flush()
    db.add(Message(conversation_id=conversation.id, role="user", content=body.text))
    db.add(Message(conversation_id=conversation.id, role="assistant", content="", meta={"agent_task_id": str(task.id)}))
    db.commit()
    return {"conversation_id": str(conversation.id)}


@router.get("/models")
def models(db: Session = Depends(get_db), user: User | None = Depends(get_optional_user)) -> dict:
    # Signed-in users see models as available when they've added their own key.
    bind_for_user(db, user.id if user else None)
    try:
        from app.services.credits import _plan_of

        return {"models": list_models(_plan_of(user) if user else None)}
    finally:
        bind_user_keys({})


@router.get("/providers/health")
async def providers_health(user: User = Depends(get_current_user)) -> dict:
    return {"providers": await provider_health()}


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
        "You are Saker Code, the coding assistant made by Falcon, used in chat, the Agent and Saker Editor. "
        "Be warm, direct and expert. For greetings and small talk, just reply naturally in a sentence or two. "
        "Lead with the answer, then the detail; use code blocks with the language and file path when you show code. "
        "Match length to the question. Never claim edits succeeded unless confirmed. "
        "Reply in the language of the person's latest message. Write math in LaTeX with $...$ inline and $$...$$ for display."
    )
    if body.project_id:
        rules = load_project_rules(body.project_id)
        if rules:
            system += f"\n\nProject rules:\n{rules[:6000]}"
        skills = list_project_skills(body.project_id)
        skill_lines = "\n".join(
            f"- {s.get('invoke') or s.get('name')}: {s.get('description')}" for s in skills[:12]
        )
        if skill_lines:
            system += f"\n\nAvailable skills:\n{skill_lines}"
        skill_bodies = resolve_skills_for_prompt(body.project_id, body.message or "")
        if skill_bodies:
            system += f"\n\nActive skill instructions:\n{skill_bodies}"
    from app.services import shared_memory
    system += shared_memory.prompt(user.email)
    from app.services import personal
    system += personal.prompt(db, user.id)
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
        messages.append({"role": m.role, "content": _history_text(db, m)})

    if body.attachments and len(messages) > 1 and messages[-1]["role"] == "user":
        from app.services import attachments as attach_service

        extra, images = attach_service.load(user.id, body.project_id, body.attachments)
        messages[-1] = {**messages[-1], "content": messages[-1]["content"] + extra, **({"images": images} if images else {})}

    try:
        require_usage(db, user, getattr(body, "model_id", None))  # 5-hour and weekly limits
        set_effort(body.effort)
    except PermissionError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    try:
        bind_for_user(db, user.id)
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
    try:
        debit_usage(
            db,
            user,
            model_id=result.model_id,
            tokens_in=result.tokens_in,
            tokens_out=result.tokens_out,
            idempotency_key=f"chat:{conversation.id}:{result.tokens_in}:{result.tokens_out}:{len(result.text)}",
            meta={"surface": body.surface.value},
        )
    except PermissionError as exc:
        raise HTTPException(status_code=402, detail=str(exc)) from exc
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
    """SSE stream that persists the conversation the same way as /chat."""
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

    attach_note = ""
    if body.attachments:
        attach_note = "\n\nAttachments:\n" + "\n".join(f"- {a}" for a in body.attachments[:12])
    mode_prefix = ""
    if body.mode in {"ask", "plan", "review"}:
        mode_prefix = f"[{body.mode.upper()} MODE — read-only guidance]\n"

    db.add(Message(conversation_id=conversation.id, role="user", content=body.message + attach_note, meta={"attachments": body.attachments, "mode": body.mode}))
    history = (
        db.query(Message)
        .filter(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.asc())
        .all()
    )
    system = (
        "You are Saker Code, the coding assistant made by Falcon, used in chat, the Agent and Saker Editor. "
        "Be warm, direct and expert. For greetings and small talk, just reply naturally in a sentence or two. "
        "Lead with the answer, then the detail; use code blocks with the language and file path when you show code. "
        "Match length to the question. Never claim edits succeeded unless confirmed. "
        "Reply in the language of the person's latest message. Write math in LaTeX with $...$ inline and $$...$$ for display."
    )
    if body.project_id:
        rules = load_project_rules(body.project_id)
        if rules:
            system += f"\n\nProject rules:\n{rules[:6000]}"
        skills = list_project_skills(body.project_id)
        skill_lines = "\n".join(
            f"- {s.get('invoke') or s.get('name')}: {s.get('description')}" for s in skills[:12]
        )
        if skill_lines:
            system += f"\n\nAvailable skills:\n{skill_lines}"
        skill_bodies = resolve_skills_for_prompt(body.project_id, body.message or "")
        if skill_bodies:
            system += f"\n\nActive skill instructions:\n{skill_bodies}"
    from app.services import shared_memory
    system += shared_memory.prompt(user.email)
    from app.services import personal
    system += personal.prompt(db, user.id)
    messages = [{"role": "system", "content": system}]
    context_bits = []
    if body.selection:
        context_bits.append(f"Selected code:\n{body.selection}")
    if body.open_files:
        context_bits.append("Open files: " + ", ".join(body.open_files))
    if body.mentions and body.project_id:
        for path in body.mentions[:8]:
            try:
                context_bits.append(f"@{path}:\n{file_service.read_file(body.project_id, path)[:4000]}")
            except Exception:  # noqa: BLE001
                context_bits.append(f"@{path}: (unreadable)")
    if context_bits:
        messages.append({"role": "user", "content": "\n\n".join(context_bits)})
    for m in history:
        role = m.role if m.role in {"user", "assistant", "system"} else "user"
        text = _history_text(db, m)
        content = text if m != history[-1] else mode_prefix + text
        messages.append({"role": role, "content": content})

    if body.attachments and len(messages) > 1 and messages[-1]["role"] == "user":
        from app.services import attachments as attach_service

        extra, images = attach_service.load(user.id, body.project_id, body.attachments)
        messages[-1] = {**messages[-1], "content": messages[-1]["content"] + extra, **({"images": images} if images else {})}

    try:
        require_usage(db, user, getattr(body, "model_id", None))  # 5-hour and weekly limits, before anything streams
        set_effort(body.effort)
    except PermissionError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    conversation_id = conversation.id
    model_id = body.model_id
    user_id = user.id
    surface = body.surface.value
    db.commit()

    user_message = body.message

    own_keys = user_keys(db, user.id)

    async def gen():
        set_effort(body.effort)  # the response streams in its own context
        assembled: list[str] = []
        try:
            yield f"data: {json.dumps({'type': 'meta', 'conversation_id': str(conversation_id), 'model_id': model_id})}\n\n"
            bind_user_keys(own_keys)
            async for chunk in stream_complete(model_id, messages):
                assembled.append(chunk)
                yield f"data: {json.dumps({'type': 'token', 'text': chunk})}\n\n"
            text = "".join(assembled)
            tokens_in = max(1, len(user_message) // 4)
            tokens_out = max(1, len(text) // 4)
            with SessionLocal() as sdb:
                from app.models import User as UserModel

                sdb.add(Message(conversation_id=conversation_id, role="assistant", content=text, meta={"model": model_id, "streamed": True}))
                sdb.add(
                    UsageEvent(
                        user_id=user_id,
                        kind="chat",
                        model_id=model_id,
                        tokens_in=tokens_in,
                        tokens_out=tokens_out,
                        cost_micros=max(1, (len(user_message) + len(text)) // 2),
                        meta={"conversation_id": str(conversation_id), "surface": surface, "streamed": True},
                    )
                )
                u = sdb.get(UserModel, user_id)
                if u:
                    try:
                        debit_usage(
                            sdb,
                            u,
                            model_id=model_id,
                            tokens_in=tokens_in,
                            tokens_out=tokens_out,
                            idempotency_key=f"stream:{conversation_id}:{tokens_in}:{tokens_out}",
                            meta={"surface": surface, "streamed": True},
                        )
                    except PermissionError as exc:
                        yield f"data: {json.dumps({'type': 'error', 'message': str(exc)})}\n\n"
                        return
                sdb.commit()
            yield f"data: {json.dumps({'type': 'done', 'conversation_id': str(conversation_id), 'content': text, 'model_id': model_id})}\n\n"
        except ProviderError as exc:
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc)})}\n\n"
        except Exception as exc:  # noqa: BLE001
            yield f"data: {json.dumps({'type': 'error', 'message': f'stream failed: {exc}'})}\n\n"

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
        bind_for_user(db, user.id)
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
    checkpoint_task_id: str | None = None
    if body.apply:
        from app.services.checkpoints import save_file_checkpoint
        from app.services.diffing import list_change_hunks

        checkpoint_task_id = str(uuid.uuid4())
        save_file_checkpoint(body.project_id, uuid.UUID(checkpoint_task_id), body.path, original)
        file_service.write_file(body.project_id, body.path, after)
        applied = True
        hunks = list_change_hunks(original, after)
    else:
        from app.services.diffing import list_change_hunks

        hunks = list_change_hunks(original, after)

    db.add(
        UsageEvent(
            user_id=user.id,
            kind="inline_edit",
            model_id=result.model_id,
            tokens_in=result.tokens_in,
            tokens_out=result.tokens_out,
            cost_micros=(result.tokens_in + result.tokens_out) * 2,
            meta={"path": body.path, "applied": applied, "checkpoint_task_id": checkpoint_task_id},
        )
    )
    db.commit()
    return {
        "path": body.path,
        "proposed": proposed,
        "diff": diff,
        "applied": applied,
        "model_id": result.model_id,
        "before": original,
        "after": after,
        "checkpoint_task_id": checkpoint_task_id,
        "hunks": [
            {"index": h["index"], "tag": h["tag"], "before": h["before"][:2000], "after": h["after"][:2000]}
            for h in hunks
        ],
    }


@router.post("/inline-complete")
async def inline_complete(
    body: InlineCompleteRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Ghost-text Tab completion (FIM-style). Returns empty insert when provider unavailable."""
    owned_project(db, user, body.project_id)
    prefix = body.prefix[-8000:]
    suffix = body.suffix[:4000]
    system = (
        "You are a code completion engine. Continue the code at the cursor. "
        "Return ONLY the insertion text to place between PREFIX and SUFFIX. "
        "No markdown fences, no explanations, no repeating the prefix."
    )
    user_msg = f"File: {body.path}\n\n<<<PREFIX>>>\n{prefix}\n<<<SUFFIX>>>\n{suffix}\n<<<END>>>"
    try:
        bind_for_user(db, user.id)
        result = await complete_with_fallback(
            body.model_id,
            [{"role": "system", "content": system}, {"role": "user", "content": user_msg}],
        )
    except ProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    insert = result.text.strip()
    if insert.startswith("```"):
        lines = insert.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        insert = "\n".join(lines)
    # Hard cap for ghost text UX
    if len(insert) > body.max_tokens * 8:
        insert = insert[: body.max_tokens * 8]

    db.add(
        UsageEvent(
            user_id=user.id,
            kind="inline_complete",
            model_id=result.model_id,
            tokens_in=result.tokens_in,
            tokens_out=result.tokens_out,
            cost_micros=(result.tokens_in + result.tokens_out) * 1,
            meta={"path": body.path},
        )
    )
    db.commit()
    return {"insert": insert, "model_id": result.model_id, "path": body.path}
