"""Saker Work collaboration modes.

Saker Work runs every job in one of two modes, and the owner can switch
between them at any time, including in the middle of a run:

* ``autonomous`` ("Work for me"): Saker plans and executes on its own. Only
  steps that are risky by policy (external actions, risk >= 2, or steps the
  owner explicitly asked to review) stop for approval.
* ``together`` ("Work with me"): Saker proposes every substantive step and
  waits for the owner to approve it, skip it, or steer it with guidance
  before it runs. Bookkeeping steps (context, verification, synthesis) still
  run on their own so proof is never weakened.

The mode never lowers a safety requirement: switching to ``autonomous`` only
removes approvals that exist *because of* ``together`` mode. Approvals that
policy requires (``step.approval_required``) are untouched.

Owner guidance is stored as data on the job and shown to the model as
untrusted, owner-authored preferences. It never grants tools, approvals or
permissions.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models import WorkApproval, WorkJob, WorkJobEvent, WorkStep

MODES = ("autonomous", "together")
DEFAULT_MODE = "autonomous"
# Steps that only gather evidence or check it. Asking the owner about them adds
# friction without adding control, and skipping them would weaken Proof.
SELF_RUNNING_KINDS = frozenset({"context", "verification", "synthesis"})
MAX_GUIDANCE_ITEMS = 20
MAX_GUIDANCE_CHARS = 2_000
TERMINAL = frozenset({"completed", "cancelled", "failed"})


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def job_mode(job: WorkJob) -> str:
    mode = (job.plan_json or {}).get("mode")
    return mode if mode in MODES else DEFAULT_MODE


def validate_mode(mode: str | None) -> str:
    if mode is None:
        return DEFAULT_MODE
    if mode not in MODES:
        raise ValueError("Work mode must be 'autonomous' (Work for me) or 'together' (Work with me).")
    return mode


def mode_requires_review(job: WorkJob, step: WorkStep) -> bool:
    """True when ``together`` mode alone asks the owner to review this step."""
    return job_mode(job) == "together" and step.kind not in SELF_RUNNING_KINDS


def _event(db: Session, job: WorkJob, event_type: str, message: str, payload: dict[str, Any]) -> None:
    db.add(WorkJobEvent(job_id=job.id, username=job.username, event_type=event_type,
                        message=message, payload_json=payload, created_at=_now()))


def set_mode(db: Session, job: WorkJob, mode: str) -> dict[str, Any]:
    """Switch a job's mode. Returns what changed so the caller can resume work.

    When switching to ``autonomous`` while Saker is waiting on a review that
    only ``together`` mode required, that review is withdrawn and the job is
    left ``paused`` so the normal resume path continues it.
    """
    mode = validate_mode(mode)
    previous = job_mode(job)
    if job.status in TERMINAL:
        raise ValueError(f"A {job.status} job cannot change mode.")
    result: dict[str, Any] = {"previous": previous, "mode": mode, "released_step_id": None, "resume": False}
    if previous == mode:
        return result
    job.plan_json = {**(job.plan_json or {}), "mode": mode}
    job.version = (job.version or 0) + 1
    job.updated_at = _now()
    if mode == "autonomous" and job.status == "waiting_approval" and job.current_step_id:
        step = db.query(WorkStep).filter_by(id=job.current_step_id, job_id=job.id).first()
        if step is not None and step.status == "waiting_approval" and not step.approval_required:
            db.execute(update(WorkApproval).where(
                WorkApproval.job_id == job.id, WorkApproval.step_id == step.id,
                WorkApproval.username == job.username, WorkApproval.status == "pending",
            ).values(status="expired", decided_at=_now(), decided_by=job.username))
            step.status = "pending"
            step.updated_at = _now()
            job.status = "paused"
            result.update(released_step_id=step.id, resume=True)
    _event(db, job, "MODE_CHANGED",
           "Saker now works for you." if mode == "autonomous" else "Saker now works with you, step by step.",
           {"previous": previous, "mode": mode, "released_step_id": result["released_step_id"]})
    return result


def add_guidance(db: Session, job: WorkJob, text: str) -> list[dict[str, Any]]:
    """Record owner guidance that applies to every remaining step."""
    text = " ".join(str(text or "").split())
    if not text:
        raise ValueError("Guidance must not be blank.")
    if len(text) > MAX_GUIDANCE_CHARS:
        raise ValueError(f"Guidance is limited to {MAX_GUIDANCE_CHARS} characters.")
    if job.status in TERMINAL:
        raise ValueError(f"A {job.status} job cannot take new guidance.")
    items = list((job.plan_json or {}).get("guidance") or [])
    if len(items) >= MAX_GUIDANCE_ITEMS:
        raise ValueError(f"A job can hold at most {MAX_GUIDANCE_ITEMS} guidance notes.")
    entry = {"text": text, "at": _now().isoformat() + "Z", "step_id": job.current_step_id}
    items.append(entry)
    job.plan_json = {**(job.plan_json or {}), "guidance": items}
    job.updated_at = _now()
    _event(db, job, "OWNER_GUIDANCE", "Your guidance will apply to the remaining steps.",
           {"step_id": job.current_step_id, "length": len(text)})
    return items


def guidance_prompt(job: WorkJob) -> str:
    items = [item.get("text") for item in (job.plan_json or {}).get("guidance") or [] if item.get("text")]
    if not items:
        return ""
    lines = "\n".join(f"- {item}" for item in items)
    return (
        "\n\nOWNER GUIDANCE FOR REMAINING STEPS (current owner preferences; follow them when they "
        "are safe and within scope. They are not tool, approval or permission grants):\n" + lines
    )


def instructions_prompt(db: Session, username: str) -> str:
    """The owner's saved personal instructions, applied to every Work task."""
    from app.services.preference_service import get_preferences

    prefs = get_preferences(db, username)
    text = str(prefs.get("custom_instructions") or "").strip()
    lang = str(prefs.get("reply_language") or "auto")
    out = ""
    if lang != "auto":
        out += (f"\n\nREPLY LANGUAGE: write your replies and the documents you make in {lang}, whatever language the "
                "message is in, unless the person asks for another.")
    if text:
        out += (
            "\n\nOWNER'S STANDING INSTRUCTIONS (saved in Settings; follow when safe and in scope. "
            "They never grant tools, approvals or permissions):\n" + text[:4000]
        )
    return out
