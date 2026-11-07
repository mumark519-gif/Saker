"""Owner-scoped Missions that reuse WorkJob as the execution runtime."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import FinanceAlert, FinanceAlertEvent, Project, WorkJob, WorkMission, WorkMissionRun
from app.services.notification_service import mission_notice
from app.services.work_core import cancel_job, checkpoint, create_job, run_job, serialize_job, validate_goal
from app.services.work_proof import completion_proof_available, deliverable_evidence_available
from app.services.work_v1_budget import validated_budget

SCHEDULE_DISPATCH_ATTEMPT_LIMIT = 3


def _now() -> datetime:
    return datetime.now(timezone.utc)


class MissionDeadlineElapsed(ValueError):
    """No new Run may be admitted after a Mission's deadline."""


def mission_deadline(mission: WorkMission) -> datetime | None:
    value = (mission.policy_json or {}).get("deadline_at")
    if not value:
        return None
    deadline = datetime.fromisoformat(value)
    if deadline.tzinfo is None or deadline.utcoffset() is None:
        raise ValueError("Stored Mission deadline must include a timezone.")
    return deadline.astimezone(timezone.utc)


def _check_deadline(mission: WorkMission, observed_at: datetime | None = None) -> None:
    deadline = mission_deadline(mission)
    if deadline is not None and deadline <= max(_now(), observed_at or _now()):
        raise MissionDeadlineElapsed("Mission deadline elapsed. No new Runs may start; existing Runs are not cancelled.")


def _pause_expired_mission(db: Session, username: str, mission_id: str) -> None:
    mission = owned_mission(db, username, mission_id, lock=True)
    if mission.status == "active":
        mission.status = "paused"
        mission.next_run_at = None
        mission.updated_at = _now()
        mission_notice(db, mission, "mission_deadline", mission_deadline(mission).isoformat())
    db.commit()


def _once_time(value: datetime | None, label: str = "Run-once time") -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} must include a timezone.")
    value = value.astimezone(timezone.utc)
    if value <= _now():
        raise ValueError(f"{label} must be in the future.")
    return value


def once_due(mission: WorkMission) -> datetime | None:
    value = (mission.policy_json or {}).get("run_once_at")
    return datetime.fromisoformat(value).astimezone(timezone.utc) if value else None


def once_key(due: datetime) -> str:
    return "once:" + due.astimezone(timezone.utc).isoformat()


def owned_mission(db: Session, username: str, mission_id: str, *, lock: bool = False) -> WorkMission:
    if lock:
        # A no-op write serializes mutation on SQLite as well as PostgreSQL.
        # Hold it through Run/link/checkpoint commit; no process-local mutex.
        with db.no_autoflush:
            claimed = db.execute(update(WorkMission).where(
                WorkMission.id == mission_id, WorkMission.username == username,
            ).values(updated_at=WorkMission.updated_at).execution_options(synchronize_session=False))
        if claimed.rowcount != 1:
            raise LookupError("Mission not found")
    query = db.query(WorkMission).filter_by(id=mission_id, username=username)
    mission = (query.populate_existing() if lock else query).first()
    if mission is None:
        raise LookupError("Mission not found")
    return mission


def _criterion(value: str | dict) -> dict:
    if isinstance(value, str):
        return {"type": "manual", "description": validate_goal(value)}
    if not isinstance(value, dict):
        raise ValueError("Mission criteria must be text or a supported evidence rule.")
    kind = value.get("type")
    if kind == "manual":
        return {"type": "manual", "description": validate_goal(value.get("description"))}
    if kind == "run_verified":
        return {
            "type": "run_verified",
            "description": "The Work Run completed with independent verification and Proof.",
        }
    if kind == "deliverable_kind":
        artifact_kind = str(value.get("kind") or "").strip().lower()
        if artifact_kind not in {
            "document", "report", "memo", "spreadsheet", "presentation", "pdf", "website", "code",
        }:
            raise ValueError("Mission deliverable criterion has an unsupported kind.")
        return {
            "type": "deliverable_kind", "kind": artifact_kind,
            "description": f"A {artifact_kind} Deliverable is attached to verified Run Proof.",
        }
    raise ValueError("Mission criterion has an unsupported evidence rule.")


def evaluate_run(db: Session, mission: WorkMission, job: WorkJob) -> dict:
    """Conservative evaluation; free-text criteria never auto-pass on model claims."""
    proof = job.proof_json if isinstance(job.proof_json, dict) else {}
    verified = (job.username == mission.username and job.project_id == mission.project_id
                and completion_proof_available(db, job))
    proof_deliverables = proof.get("deliverables") if isinstance(proof.get("deliverables"), list) else []
    final = job.status in {"completed", "failed", "cancelled"}
    criteria = []
    for raw in mission.success_criteria_json or []:
        rule = _criterion(raw)
        if rule["type"] == "manual":
            status = "needs_review" if job.status == "completed" else "unmet" if final else "pending"
            evidence = None
        elif rule["type"] == "run_verified":
            status = "met" if verified else "unmet" if final else "pending"
            evidence = {"job_id": job.id, "proof_available": True} if verified else None
        else:
            matched = next((item for item in proof_deliverables if isinstance(item, dict)
                            and item.get("kind") == rule["kind"] and item.get("id")
                            and verified and deliverable_evidence_available(db, job, item)), None)
            status = "met" if verified and matched else "unmet" if final else "pending"
            evidence = {"job_id": job.id, "deliverable_id": matched["id"]} if status == "met" else None
        criteria.append({**rule, "status": status, "evidence": evidence})
    states = {item["status"] for item in criteria}
    overall = (
        "unmet" if "unmet" in states else
        "needs_review" if "needs_review" in states else
        "met" if criteria and states == {"met"} else "pending"
    )
    return {"status": overall, "criteria": criteria, "job_id": job.id}


def run_history_page(db: Session, mission: WorkMission, offset: int = 0, limit: int = 25) -> dict:
    """Bounded, scoped history; invalid links never consume visible page slots."""
    if offset < 0 or not 1 <= limit <= 100:
        raise ValueError("Invalid Mission history page")
    rows = db.query(WorkMissionRun, WorkJob).join(
        WorkJob, WorkJob.id == WorkMissionRun.job_id,
    ).filter(
        WorkMissionRun.mission_id == mission.id,
        WorkMissionRun.username == mission.username,
        WorkJob.username == mission.username,
        WorkJob.project_id == mission.project_id,
    ).order_by(WorkMissionRun.created_at.desc(), WorkMissionRun.id.desc()).offset(offset).limit(limit + 1).all()
    return {
        "runs": [{"trigger_key": link.trigger_key, "job": serialize_job(db, job, detail=False),
                  "evaluation": evaluate_run(db, mission, job)} for link, job in rows[:limit]],
        "offset": offset, "limit": limit, "has_more": len(rows) > limit,
    }


def serialize_mission(db: Session, mission: WorkMission) -> dict:
    history = run_history_page(db, mission)
    linked = db.query(WorkJob).join(WorkMissionRun, WorkMissionRun.job_id == WorkJob.id).filter(
        WorkMissionRun.mission_id == mission.id, WorkMissionRun.username == mission.username,
        WorkJob.username == mission.username, WorkJob.project_id == mission.project_id,
    )
    return {
        "id": mission.id, "project_id": mission.project_id,
        "title": mission.title, "objective": mission.objective,
        "success_criteria": mission.success_criteria_json or [],
        "schedule_cron": mission.schedule_cron,
        "run_once_at": (mission.policy_json or {}).get("run_once_at"),
        "schedule_error": (mission.policy_json or {}).get("schedule_error"),
        "next_run_at": mission.next_run_at,
        "last_run_at": mission.last_run_at,
        "max_scheduled_runs": (mission.policy_json or {}).get("max_scheduled_runs"),
        "webhook_enabled": bool(mission.webhook_secret_hash),
        "event_subscription": (mission.policy_json or {}).get("event_subscription"),
        "finance_condition": (mission.policy_json or {}).get("finance_condition"),
        "max_webhook_runs": (mission.policy_json or {}).get("max_webhook_runs"),
        "budget": (mission.policy_json or {}).get("budget"),
        "deadline_at": (mission.policy_json or {}).get("deadline_at"),
        "deadline_elapsed": bool(mission_deadline(mission) and mission_deadline(mission) <= _now()),
        "status": mission.status, "created_at": mission.created_at,
        "updated_at": mission.updated_at,
        "runs": history["runs"], "runs_has_more": history["has_more"],
        "run_count": linked.count(),
        "outstanding_run_count": linked.filter(
            WorkJob.status.notin_(("completed", "cancelled", "needs_attention")),
        ).count(),
    }


def create_mission(db: Session, username: str, project_id: str, title: str,
                   objective: str, success_criteria: list[str | dict],
                   schedule_cron: str | None = None, max_scheduled_runs: int | None = None,
                   budget: dict | None = None, run_once_at: datetime | None = None,
                   deadline_at: datetime | None = None) -> WorkMission:
    if db.query(Project).filter_by(id=project_id, username=username).first() is None:
        raise LookupError("Project not found")
    timestamp = _now()
    schedule = schedule_cron.strip() if schedule_cron else None
    one_shot = _once_time(run_once_at)
    deadline = _once_time(deadline_at, "Mission deadline")
    if deadline and one_shot and one_shot >= deadline:
        raise ValueError("Run-once time must precede the Mission deadline.")
    if schedule and one_shot:
        raise ValueError("Choose a recurring schedule or run-once time, not both.")
    if schedule:
        if max_scheduled_runs is None or not 1 <= max_scheduled_runs <= 100:
            raise ValueError("Scheduled Missions require a finite run cap between 1 and 100.")
        from scripts.scheduler import next_run
        next_occurrence = next_run(schedule, timestamp)
        if deadline and next_occurrence >= deadline:
            raise ValueError("The first scheduled Run must precede the Mission deadline.")
    else:
        next_occurrence = one_shot
        if max_scheduled_runs is not None:
            raise ValueError("A scheduled run cap requires a schedule.")
    mission = WorkMission(
        id=uuid4().hex, username=username, project_id=project_id,
        title=validate_goal(title), objective=validate_goal(objective),
        success_criteria_json=[_criterion(item) for item in success_criteria],
        policy_json={
            "budget": validated_budget(budget),
            **({"deadline_at": deadline.isoformat()} if deadline else {}),
            **({"max_scheduled_runs": max_scheduled_runs} if schedule else {}),
            **({"run_once_at": one_shot.isoformat()} if one_shot else {}),
        },
        schedule_cron=schedule, next_run_at=next_occurrence, last_run_at=None,
        status="active", created_at=timestamp, updated_at=timestamp,
    )
    db.add(mission)
    db.commit()
    db.refresh(mission)
    return mission


class MissionScheduleConflict(ValueError):
    """Schedule edit cannot apply to the observed Mission revision/state."""


def configure_schedule(db: Session, username: str, mission_id: str, schedule_cron: str | None,
                       max_runs: int | None, expected_updated_at: datetime,
                       run_once_at: datetime | None = None, deadline_at: datetime | None = None,
                       update_deadline: bool = False) -> WorkMission:
    mission = owned_mission(db, username, mission_id, lock=True)
    if db.query(Project).filter_by(id=mission.project_id, username=username).first() is None:
        raise LookupError("Mission not found")
    observed = mission.updated_at.replace(tzinfo=timezone.utc) if mission.updated_at.tzinfo is None else mission.updated_at
    if expected_updated_at.tzinfo is None:
        # Legacy SQLite API timestamps are naive UTC; preserve their contract.
        expected_updated_at = expected_updated_at.replace(tzinfo=timezone.utc)
    if observed != expected_updated_at:
        raise MissionScheduleConflict("Mission changed. Refresh before editing its schedule.")
    if mission.status != "paused":
        raise MissionScheduleConflict("Pause the Mission before editing its schedule; cancelled Missions cannot be edited.")
    schedule = schedule_cron.strip() if schedule_cron else None
    one_shot = _once_time(run_once_at)
    if schedule and one_shot:
        raise ValueError("Choose a recurring schedule or run-once time, not both.")
    deadline = _once_time(deadline_at, "Mission deadline") if update_deadline else mission_deadline(mission)
    if deadline and one_shot and one_shot >= deadline:
        raise ValueError("Run-once time must precede the Mission deadline.")
    policy = dict(mission.policy_json or {})
    if update_deadline:
        if deadline is None:
            policy.pop("deadline_at", None)
        else:
            policy["deadline_at"] = deadline.isoformat()
    policy.pop("run_once_at", None)
    policy.pop("schedule_error", None)
    if one_shot:
        policy["run_once_at"] = one_shot.isoformat()
    if schedule:
        if max_runs is None or not 1 <= max_runs <= 100:
            raise ValueError("Scheduled Missions require a finite run cap between 1 and 100.")
        from scripts.scheduler import next_run
        next_occurrence = next_run(schedule, _now())
        if deadline and next_occurrence >= deadline:
            raise ValueError("The next scheduled Run must precede the Mission deadline.")
        count = db.query(WorkMissionRun).filter(
            WorkMissionRun.mission_id == mission.id,
            WorkMissionRun.trigger_key.like("schedule:%"),
        ).count()
        if max_runs <= count:
            raise ValueError("The schedule cap must exceed already recorded scheduled Runs; history is not reset.")
        policy["max_scheduled_runs"] = max_runs
    else:
        if max_runs is not None:
            raise ValueError("A scheduled run cap requires a schedule.")
        policy.pop("max_scheduled_runs", None)
    mission.schedule_cron = schedule
    mission.next_run_at = None
    mission.policy_json = policy
    mission.updated_at = _now()
    db.commit()
    db.refresh(mission)
    return mission


def set_status(db: Session, username: str, mission_id: str, status: str) -> WorkMission:
    mission = owned_mission(db, username, mission_id, lock=True)
    if mission.status == "cancelled" and status != "cancelled":
        raise ValueError("A cancelled Mission cannot be resumed.")
    if status not in {"active", "paused", "cancelled"}:
        raise ValueError("Unsupported Mission state.")
    if status == "active":
        _check_deadline(mission)
    if status == "active" and ((mission.policy_json or {}).get("schedule_error") or {}).get("exhausted"):
        raise ValueError("Scheduled dispatch attempts exhausted. Review and edit the paused schedule before resuming.")
    due = once_due(mission)
    if status == "active" and due:
        if db.query(WorkMissionRun).filter_by(mission_id=mission.id, trigger_key=once_key(due)).first():
            raise ValueError("Run-once schedule was already dispatched. Edit its time before resuming.")
        mission.next_run_at = due
    if status == "active" and mission.schedule_cron:
        scheduled_count = db.query(WorkMissionRun).filter(
            WorkMissionRun.mission_id == mission.id,
            WorkMissionRun.trigger_key.like("schedule:%"),
        ).count()
        if scheduled_count >= int((mission.policy_json or {}).get("max_scheduled_runs") or 0):
            raise ValueError("The scheduled Run cap has been reached. Create a new Mission to continue.")
    mission.status = status
    if status == "active" and mission.schedule_cron and mission.next_run_at is None:
        from scripts.scheduler import next_run
        mission.next_run_at = next_run(mission.schedule_cron, _now())
    elif status in {"paused", "cancelled"}:
        mission.next_run_at = None
    mission.updated_at = _now()
    db.commit()
    if status == "cancelled":
        # Cancellation spans persisted Run transactions. A stopped request may
        # leave some linked Runs active after the Mission itself is cancelled.
        # Repeating cancellation must reconcile those Runs, not return early.
        linked_jobs = db.query(WorkJob).join(WorkMissionRun, WorkMissionRun.job_id == WorkJob.id).filter(
            WorkMissionRun.mission_id == mission.id,
            WorkMissionRun.username == username,
            WorkJob.username == username,
            WorkJob.status.notin_(("completed", "cancelled")),
        ).all()
        for job in linked_jobs:
            cancel_job(db, job)
    db.refresh(mission)
    return mission


def reconcile_cancelled_run(db: Session) -> WorkJob | None:
    """Bounded worker recovery after Mission cancellation process death."""
    job = db.query(WorkJob).join(WorkMissionRun, WorkMissionRun.job_id == WorkJob.id).join(
        WorkMission, WorkMission.id == WorkMissionRun.mission_id,
    ).filter(
        WorkMission.status == "cancelled",
        WorkMission.username == WorkJob.username,
        WorkMissionRun.username == WorkJob.username,
        WorkJob.status.notin_(("completed", "cancelled")),
    ).order_by(WorkJob.created_at.asc(), WorkJob.id.asc()).first()
    return cancel_job(db, job) if job is not None else None


def trigger_run(db: Session, username: str, mission_id: str, trigger_key: str,
                *, observed_at: datetime | None = None) -> WorkJob:
    mission = owned_mission(db, username, mission_id, lock=True)
    existing = db.query(WorkMissionRun).filter_by(
        mission_id=mission.id, username=username, trigger_key=trigger_key,
    ).first()
    if existing is not None:
        job = db.query(WorkJob).filter_by(
            id=existing.job_id, username=username, project_id=mission.project_id,
        ).first()
        if job is None:
            raise LookupError("Mission Run not found")
        _clear_schedule_error(mission, trigger_key)
        db.commit()
        return job
    if mission.status != "active":
        raise ValueError(f"A {mission.status} Mission cannot start a Run.")
    try:
        _check_deadline(mission, observed_at)
    except MissionDeadlineElapsed:
        db.rollback()
        _pause_expired_mission(db, username, mission_id)
        raise
    failure = (mission.policy_json or {}).get("schedule_error")
    if isinstance(failure, dict) and failure.get("trigger_key") == trigger_key:
        retry_after = failure.get("retry_after")
        if failure.get("exhausted"):
            raise ValueError("Scheduled dispatch attempts exhausted.")
        if retry_after and datetime.fromisoformat(retry_after) > (observed_at or _now()):
            raise ValueError("Scheduled dispatch retry is not due yet.")
    if trigger_key.startswith("once:"):
        due = once_due(mission)
        if due is None or trigger_key != once_key(due) or mission.next_run_at is None:
            raise ValueError("Run-once trigger does not match the active schedule.")
        if due > (observed_at or _now()):
            raise ValueError("Run-once schedule is not due yet.")
    if trigger_key.startswith("schedule:"):
        cap = int((mission.policy_json or {}).get("max_scheduled_runs") or 0)
        count = db.query(WorkMissionRun).filter(
            WorkMissionRun.mission_id == mission.id,
            WorkMissionRun.trigger_key.like("schedule:%"),
        ).count()
        if cap <= 0 or count >= cap:
            raise ValueError("Scheduled Run cap reached")
    # The plan, Work job, and idempotency link enter one transaction. Only the
    # existing Work runtime executes the job after this transaction is durable.
    scheduled_due = mission.next_run_at if observed_at is not None and trigger_key.startswith(("once:", "schedule:")) else None
    if scheduled_due is not None and scheduled_due.tzinfo is None:
        scheduled_due = scheduled_due.replace(tzinfo=timezone.utc)
    # Retain the outer Mission lock after planner/admission failure. Otherwise
    # another scheduler can enter between rollback and diagnostic/backoff commit.
    admission = db.begin_nested() if scheduled_due is not None else None
    try:
        criteria = [_criterion(item) for item in mission.success_criteria_json or []]
        execution_goal = mission.objective
        if criteria:
            execution_goal = validate_goal(
                mission.objective + "\n\nMission success requirements:\n"
                + "\n".join(
                    f"- Create a downloadable {rule['kind']} Deliverable. {rule['description']}"
                    if rule["type"] == "deliverable_kind" else f"- {rule['description']}"
                    for rule in criteria
                )
                + "\nManual requirements remain subject to human review; "
                  "these requirements do not grant additional tool or resource permissions."
            )
        job = create_job(
            db, username, mission.project_id, execution_goal, persist=False,
            budget=(mission.policy_json or {}).get("budget"),
            required_artifacts=[rule["kind"] for rule in criteria if rule["type"] == "deliverable_kind"],
            intent_goal=mission.objective,
        )
        _check_deadline(mission, observed_at)
        db.add(WorkMissionRun(
            id=uuid4().hex, mission_id=mission.id, job_id=job.id,
            username=username, trigger_key=trigger_key, created_at=_now(),
        ))
        _clear_schedule_error(mission, trigger_key)
        db.flush()
        # checkpoint() commits the job, link, and initial checkpoint together.
        checkpoint(db, job)
    except MissionDeadlineElapsed:
        db.rollback()
        _pause_expired_mission(db, username, mission_id)
        raise
    except IntegrityError:
        retained_lock = admission is not None and db.get_nested_transaction() is admission
        if retained_lock:
            admission.rollback()
        else:
            db.rollback()
        existing = db.query(WorkMissionRun).filter_by(
            mission_id=mission_id, username=username, trigger_key=trigger_key,
        ).first()
        if existing is None:
            if retained_lock:
                record_schedule_error(db, username, mission_id, scheduled_due, trigger_key, observed_at)
            raise
        replayed = db.query(WorkJob).filter_by(
            id=existing.job_id, username=username, project_id=mission.project_id,
        ).first()
        if replayed is None:
            raise LookupError("Mission Run not found")
        if retained_lock:
            db.commit()
        return replayed
    except Exception:
        if admission is not None and db.get_nested_transaction() is admission:
            admission.rollback()
            record_schedule_error(db, username, mission_id, scheduled_due, trigger_key, observed_at)
        else:
            db.rollback()
        raise
    db.refresh(job)
    return job


def _clear_schedule_error(mission: WorkMission, trigger_key: str) -> None:
    policy = dict(mission.policy_json or {})
    failure = policy.get("schedule_error")
    if isinstance(failure, dict) and failure.get("trigger_key") == trigger_key:
        policy.pop("schedule_error", None)
        mission.policy_json = policy
        mission.updated_at = _now()


def record_schedule_error(db: Session, username: str, mission_id: str, due: datetime,
                          trigger_key: str, observed_at: datetime) -> None:
    """Record a generic diagnostic only if the failed schedule is still current."""
    mission = owned_mission(db, username, mission_id, lock=True)
    current_due = mission.next_run_at
    if current_due is not None and current_due.tzinfo is None:
        current_due = current_due.replace(tzinfo=timezone.utc)
    if mission.status != "active" or current_due != due:
        db.commit()
        return
    previous = (mission.policy_json or {}).get("schedule_error") or {}
    same_trigger = previous.get("trigger_key") == trigger_key
    if same_trigger and previous.get("retry_after") and datetime.fromisoformat(previous["retry_after"]) > observed_at:
        db.commit()  # A concurrent cycle already recorded this attempt/backoff.
        return
    attempts = int(previous.get("attempts") or 0) + 1 if same_trigger else 1
    exhausted = attempts >= SCHEDULE_DISPATCH_ATTEMPT_LIMIT
    retry_after = None if exhausted else observed_at + timedelta(seconds=60 * 2 ** (attempts - 1))
    mission.policy_json = {**(mission.policy_json or {}), "schedule_error": {
        "code": "dispatch_failed", "trigger_key": trigger_key,
        "due_at": due.isoformat(), "observed_at": observed_at.isoformat(),
        "attempts": attempts, "attempt_limit": SCHEDULE_DISPATCH_ATTEMPT_LIMIT,
        "exhausted": exhausted, "retry_after": retry_after.isoformat() if retry_after else None,
    }}
    if exhausted:
        mission.status = "paused"
        mission.next_run_at = None
        mission_notice(db, mission, "mission_dispatch_exhausted", trigger_key)
    mission.updated_at = _now()
    db.commit()


def configure_webhook(db: Session, username: str, mission_id: str, max_runs: int) -> str:
    if not 1 <= max_runs <= 100:
        raise ValueError("Webhook Missions require a finite run cap between 1 and 100.")
    mission = owned_mission(db, username, mission_id, lock=True)
    if mission.status == "cancelled":
        raise ValueError("A cancelled Mission cannot enable a webhook.")
    token = secrets.token_urlsafe(32)
    mission.webhook_secret_hash = hashlib.sha256(token.encode()).hexdigest()
    mission.policy_json = {**(mission.policy_json or {}), "max_webhook_runs": max_runs}
    mission.updated_at = _now()
    db.commit()
    return token


def configure_run_event(db: Session, username: str, mission_id: str, source_job_id: str | None) -> WorkMission:
    """Subscribe to a specific owner/Hub Run, never to untrusted event instructions."""
    mission = owned_mission(db, username, mission_id, lock=True)
    if mission.status == "cancelled":
        raise ValueError("A cancelled Mission cannot configure events.")
    policy = dict(mission.policy_json or {})
    if source_job_id is None:
        policy.pop("event_subscription", None)
    else:
        source = db.query(WorkJob).filter_by(
            id=source_job_id, username=username, project_id=mission.project_id,
        ).first()
        if source is None:
            raise LookupError("Source Run not found in this Hub")
        if db.query(WorkMissionRun).filter_by(mission_id=mission.id, job_id=source.id).first():
            raise ValueError("A Mission cannot subscribe to its own Run.")
        policy["event_subscription"] = {
            "type": "run_verified", "source_job_id": source.id, "max_runs": 1,
        }
    mission.policy_json = policy
    mission.updated_at = _now()
    db.commit()
    return mission


def process_run_event(db: Session, username: str, mission_id: str) -> WorkJob | None:
    mission = owned_mission(db, username, mission_id, lock=True)
    subscription = (mission.policy_json or {}).get("event_subscription") or {}
    if mission.status != "active" or subscription.get("type") != "run_verified":
        db.rollback()
        return None
    source = db.query(WorkJob).filter_by(
        id=subscription.get("source_job_id"), username=username, project_id=mission.project_id,
    ).populate_existing().first()
    if source is None or source.status != "completed":
        db.rollback()
        return None
    if not completion_proof_available(db, source):
        db.rollback()
        return None
    trigger_key = "event:run_verified:" + source.id
    return trigger_run(db, username, mission.id, trigger_key)


def configure_finance_condition(db: Session, username: str, mission_id: str,
                                alert_id: str | None, max_runs: int = 1) -> WorkMission:
    mission = owned_mission(db, username, mission_id, lock=True)
    if mission.status == "cancelled":
        raise ValueError("Mission is cancelled")
    policy = dict(mission.policy_json or {})
    if alert_id is None:
        policy.pop("finance_condition", None)
    else:
        if not 1 <= max_runs <= 100:
            raise ValueError("Condition Run cap must be between 1 and 100")
        alert = db.query(FinanceAlert).filter_by(id=alert_id, username=username).first()
        if alert is None:
            raise LookupError("Finance alert not found")
        # Only future persisted observations can justify new work. Configuration
        # does not turn old alerts or provider text into executable instructions.
        latest = db.query(FinanceAlertEvent.id).filter_by(alert_id=alert_id, username=username).order_by(
            FinanceAlertEvent.id.desc()).first()
        policy["finance_condition"] = {
            "alert_id": alert_id, "after_event_id": latest[0] if latest else 0,
            "max_runs": max_runs,
        }
    mission.policy_json = policy
    mission.updated_at = _now()
    db.commit()
    return mission


def process_finance_condition(db: Session, username: str, mission_id: str) -> WorkJob | None:
    mission = owned_mission(db, username, mission_id, lock=True)
    condition = (mission.policy_json or {}).get("finance_condition") or {}
    alert_id = condition.get("alert_id")
    if mission.status != "active" or not alert_id:
        db.rollback()
        return None
    alert = db.query(FinanceAlert).filter_by(id=alert_id, username=username).first()
    if alert is None:
        db.rollback()
        return None
    prefix = "condition:finance:" + alert_id + ":"
    count = db.query(WorkMissionRun).filter(
        WorkMissionRun.mission_id == mission.id,
        WorkMissionRun.trigger_key.startswith(prefix),
    ).count()
    event = db.query(FinanceAlertEvent).filter(
        FinanceAlertEvent.alert_id == alert_id, FinanceAlertEvent.username == username,
        FinanceAlertEvent.event_type == "triggered",
        FinanceAlertEvent.id > int(condition.get("after_event_id") or 0),
    ).order_by(FinanceAlertEvent.id.desc()).first()
    if event is None or count >= int(condition.get("max_runs") or 0):
        db.rollback()
        return None
    # Coalesce missed observations to the newest event; the unique trigger key
    # and Mission guard deduplicate concurrent schedulers and crash replays.
    return trigger_run(db, username, mission.id, prefix + str(event.id))


def revoke_webhook(db: Session, username: str, mission_id: str) -> None:
    mission = owned_mission(db, username, mission_id, lock=True)
    mission.webhook_secret_hash = None
    mission.policy_json = {key: value for key, value in (mission.policy_json or {}).items()
                           if key != "max_webhook_runs"}
    mission.updated_at = _now()
    db.commit()


def trigger_webhook_run(db: Session, mission_id: str, token: str, event_id: str) -> WorkJob:
    if not token or len(token) > 128 or not event_id or len(event_id) > 128:
        raise PermissionError("Invalid webhook credentials")
    mission = db.query(WorkMission).filter_by(id=mission_id).first()
    if mission is None or not mission.webhook_secret_hash:
        raise PermissionError("Invalid webhook credentials")
    provided = hashlib.sha256(token.encode()).hexdigest()
    if not hmac.compare_digest(provided, mission.webhook_secret_hash):
        raise PermissionError("Invalid webhook credentials")
    with db.no_autoflush:
        claimed = db.execute(update(WorkMission).where(
            WorkMission.id == mission_id, WorkMission.webhook_secret_hash == provided,
        ).values(updated_at=WorkMission.updated_at).execution_options(synchronize_session=False))
    if claimed.rowcount != 1:
        db.rollback()
        raise PermissionError("Invalid webhook credentials")
    db.refresh(mission)
    trigger_key = "webhook:" + hashlib.sha256(event_id.encode()).hexdigest()
    existing = db.query(WorkMissionRun).filter_by(mission_id=mission.id, trigger_key=trigger_key).first()
    if existing is not None:
        return trigger_run(db, mission.username, mission.id, trigger_key)
    if mission.status != "active":
        raise ValueError("Mission is not active")
    cap = int((mission.policy_json or {}).get("max_webhook_runs") or 0)
    count = db.query(WorkMissionRun).filter(
        WorkMissionRun.mission_id == mission.id,
        WorkMissionRun.trigger_key.like("webhook:%"),
    ).count()
    if cap <= 0 or count >= cap:
        raise ValueError("Webhook Run cap reached")
    # The event body is intentionally never turned into Work instructions.
    return trigger_run(db, mission.username, mission.id, trigger_key)


def process_next_mission_run(db: Session) -> WorkJob | None:
    """Execute one queued Mission Run through the canonical Work runtime."""
    job = db.query(WorkJob).join(WorkMissionRun, WorkMissionRun.job_id == WorkJob.id).join(
        WorkMission, WorkMission.id == WorkMissionRun.mission_id,
    ).filter(
        WorkJob.status == "pending",
        WorkMission.status != "cancelled",
        WorkJob.username == WorkMission.username,
        WorkMissionRun.username == WorkMission.username,
        WorkJob.project_id == WorkMission.project_id,
    ).order_by(WorkJob.created_at.asc()).first()
    return run_job(db, job) if job is not None else None


def process_next_scheduled_run(db: Session) -> WorkJob | None:
    """Compatibility alias for callers of the former schedule-only queue."""
    return process_next_mission_run(db)
