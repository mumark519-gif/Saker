"""Fire enabled automations by trigger (on_open / schedule). Manual runs stay on the HTTP route."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from app.ai.registry import resolve_model_id
from app.models import AgentSurface, AgentTask, AgentTaskStatus, Automation, Project, User
from app.services.entitlements import limits_for
from app.services.files import project_root
from app.services.queue import assert_can_enqueue, enqueue_task

logger = logging.getLogger(__name__)


def _schedule_stamp_path(user_id: uuid.UUID, automation_id: uuid.UUID) -> Path:
    base = Path("data") / "automation-stamps" / str(user_id)
    base.mkdir(parents=True, exist_ok=True)
    return base / f"{automation_id}.json"


def _last_fired(user_id: uuid.UUID, automation_id: uuid.UUID) -> datetime | None:
    path = _schedule_stamp_path(user_id, automation_id)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return datetime.fromisoformat(data["at"])
    except Exception:  # noqa: BLE001
        return None


def _mark_fired(user_id: uuid.UUID, automation_id: uuid.UUID) -> None:
    path = _schedule_stamp_path(user_id, automation_id)
    path.write_text(json.dumps({"at": datetime.now(timezone.utc).isoformat()}), encoding="utf-8")


def enqueue_automation(
    db: Session,
    row: Automation,
    *,
    project_id: uuid.UUID | None = None,
    model_id: str | None = None,
) -> dict | None:
    if not row.enabled:
        return None
    user = db.get(User, row.user_id)
    if not user:
        return None
    pid = project_id or row.project_id
    if not pid:
        proj = db.query(Project).filter(Project.user_id == user.id).order_by(Project.created_at.desc()).first()
        if not proj:
            return None
        pid = proj.id
    try:
        assert_can_enqueue(db, user)
    except Exception as exc:  # noqa: BLE001
        logger.info("automation skip entitlement user=%s: %s", user.id, exc)
        return None
    lim = limits_for(user)
    goal = (row.prompt or "").strip() or f"Run automation: {row.name}"
    task = AgentTask(
        user_id=user.id,
        project_id=pid,
        surface=AgentSurface.agent,
        goal=goal,
        model_id=resolve_model_id(model_id),
        status=AgentTaskStatus.queued,
        cloud=True,
        context={
            "mode": "agent",
            "automation_id": str(row.id),
            "automation_name": row.name,
            "automation_trigger": row.trigger,
        },
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    enqueue_task(db, task)
    _mark_fired(user.id, row.id)
    return {
        "ok": True,
        "task_id": str(task.id),
        "automation_id": str(row.id),
        "project_id": str(pid),
        "max_execution_seconds": lim.get("max_execution_seconds"),
    }


def fire_on_open(db: Session, user_id: uuid.UUID, project_id: uuid.UUID) -> list[dict]:
    rows = (
        db.query(Automation)
        .filter(
            Automation.user_id == user_id,
            Automation.enabled.is_(True),
            Automation.trigger == "on_open",
        )
        .all()
    )
    out: list[dict] = []
    for row in rows:
        # Dedupe: at most once per hour per automation when opening projects
        last = _last_fired(user_id, row.id)
        if last and (datetime.now(timezone.utc) - last).total_seconds() < 3600:
            continue
        if row.project_id and row.project_id != project_id:
            continue
        result = enqueue_automation(db, row, project_id=project_id)
        if result:
            out.append(result)
    return out


def fire_due_schedules(db: Session, *, min_interval_seconds: int = 3600) -> list[dict]:
    """Enqueue schedule-trigger automations that have not run within min_interval_seconds."""
    rows = (
        db.query(Automation)
        .filter(Automation.enabled.is_(True), Automation.trigger == "schedule")
        .all()
    )
    out: list[dict] = []
    now = datetime.now(timezone.utc)
    for row in rows:
        last = _last_fired(row.user_id, row.id)
        if last and (now - last).total_seconds() < min_interval_seconds:
            continue
        # Prefer bound project; else user latest
        result = enqueue_automation(db, row)
        if result:
            out.append(result)
    return out


def ensure_project_workspace(project_id: uuid.UUID) -> None:
    """Touch project root so on_open paths that assume workspace exist don't fail closed."""
    try:
        project_root(project_id).mkdir(parents=True, exist_ok=True)
    except Exception:  # noqa: BLE001
        pass
