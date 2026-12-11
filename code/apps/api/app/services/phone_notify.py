"""Tell the person's phone when a coding agent needs them or finishes, like Claude's Remote Control.

Saker Work owns notifications (push to phones and computers, WhatsApp and texts), so Saker Code sends the event there
with the shared internal token. Best-effort and off the request path: a slow or missing Saker Work never slows a task.
"""
from __future__ import annotations

import logging
import threading

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AgentTask, User

log = logging.getLogger(__name__)


def configured() -> bool:
    s = get_settings()
    return bool(s.saker_work_url and s.saker_internal_token)


def _post(body: dict) -> None:
    s = get_settings()
    try:
        httpx.post(f"{s.saker_work_url.rstrip('/')}/api/internal/notify", json=body,
                   headers={"X-Saker-Internal-Token": s.saker_internal_token}, timeout=6)
    except Exception as exc:  # noqa: BLE001 - notifications are best-effort
        log.info("Couldn't reach Saker Work for a notification (%s)", type(exc).__name__)


def send(db: Session, task: AgentTask, kind: str, *, detail: str = "") -> None:
    if not configured() or kind not in {"code_needs_you", "code_done", "code_failed"}:
        return
    user = db.get(User, task.user_id)
    if user is None or not user.email:
        return
    goal = " ".join((task.goal or "").split())
    short = goal[:70] + ("…" if len(goal) > 70 else "")
    title, message = {
        "code_needs_you": ("Saker Code needs your OK", f"\"{short}\" wants to run: {detail[:200]}" if detail else f"\"{short}\" is waiting for you."),
        "code_done": ("Saker Code finished", f"\"{short}\" is done. Open it to see the changes."),
        "code_failed": ("Saker Code stopped", f"\"{short}\" stopped: {detail[:200]}" if detail else f"\"{short}\" stopped."),
    }[kind]
    body = {"email": user.email, "key": f"code:{task.id}:{kind}:{(detail or '')[:40]}", "kind": kind,
            "title": title, "message": message, "path": f"/app/agents/{task.project_id}"}
    threading.Thread(target=_post, args=(body,), name="saker-code-notify", daemon=True).start()
