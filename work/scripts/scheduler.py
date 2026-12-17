"""Durable Saker schedule runner for scheduled tasks and automations."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from types import SimpleNamespace

from sqlalchemy import update

from app.database import SessionLocal
from app.enterprise.billing.service import effective_plan, feature_allowed
from app.models import AuditLogRecord, Automation, Project, ScheduledTask, WorkJob, WorkMission, WorkMissionRun
from app.services import (
    push_service,  # noqa: F401 - notifications made here also reach phones
    task_work,
)
from app.services.runtime_heartbeat import HeartbeatLoop, new_instance_id
from app.services.work_missions import process_run_event, record_schedule_error, trigger_run

logger = logging.getLogger(__name__)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _field(value: str, minimum: int, maximum: int) -> set[int]:
    result: set[int] = set()
    for part in value.strip().split(","):
        if not part:
            raise ValueError("A schedule field is empty")
        if part == "*":
            result.update(range(minimum, maximum + 1))
            continue
        if part.startswith("*/"):
            step = int(part[2:])
            if step <= 0:
                raise ValueError("Schedule steps must be positive")
            result.update(range(minimum, maximum + 1, step))
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            start, end = int(a), int(b)
            if start > end:
                raise ValueError("Schedule range is reversed")
            if start < minimum or end > maximum:
                raise ValueError("Schedule field is outside its valid range")
            result.update(range(start, end + 1))
            continue
        result.add(int(part))
    if not result or any(x < minimum or x > maximum for x in result):
        raise ValueError("Schedule field is outside its valid range")
    return result


def next_run(cron: str, after: datetime, zone: str | None = None, *, standard: bool = False) -> datetime:
    """The next time (in UTC) a five-field cron schedule fires after ``after``.

    The schedule is read in the person's time zone when one is given ("9:00" means 9:00 where they are).
    Weekdays: Scheduled tasks (missions) use standard cron (``standard=True``: 0 or 7 is Sunday, 1 is Monday);
    older automations keep their saved Monday=0 numbering so they don't move.
    """
    from zoneinfo import ZoneInfo

    parts = cron.split()
    if len(parts) != 5:
        raise ValueError("Cron must contain five fields: minute hour day month weekday")
    minutes = _field(parts[0], 0, 59)
    hours = _field(parts[1], 0, 23)
    days = _field(parts[2], 1, 31)
    months = _field(parts[3], 1, 12)
    weekdays = {d % 7 for d in _field(parts[4], 0, 7)} if standard else _field(parts[4], 0, 6)
    tz = ZoneInfo(zone) if zone else timezone.utc
    starting = _utc(after).astimezone(tz)
    for year in range(starting.year, starting.year + 6):
        for month in sorted(months):
            for day in sorted(days):
                try:
                    date = datetime(year, month, day)
                except ValueError:
                    continue
                if date.date() < starting.date():
                    continue
                weekday = (date.weekday() + 1) % 7 if standard else date.weekday()  # Python counts Monday=0
                if weekday not in weekdays:
                    continue
                for hour in sorted(hours):
                    for minute in sorted(minutes):
                        candidate = date.replace(hour=hour, minute=minute, tzinfo=tz)
                        if candidate > starting:
                            return candidate.astimezone(timezone.utc)
    raise ValueError("Could not calculate the next schedule occurrence")


def _legacy_schedule_allowed(db, row: Automation | ScheduledTask, now: datetime) -> bool:
    """Reject revoked access and stale/unowned project scope before admission."""
    reason = None
    if row.project_id and db.query(Project).filter_by(id=row.project_id, username=row.username).first() is None:
        reason = "project_access_unavailable"
    elif not feature_allowed(effective_plan(db, row.username), "automation"):
        reason = "work_entitlement_unavailable"
    if reason is None:
        return True
    row.enabled = 0
    if isinstance(row, Automation):
        row.updated_at = now
    db.add(
        AuditLogRecord(
            username=row.username,
            event="schedule.admission.blocked",
            details={
                "schedule_id": row.id,
                "schedule_kind": "automation" if isinstance(row, Automation) else "scheduled_task",
                "reason": reason,
            },
        )
    )
    return False


def _schedule_automation(db, row: Automation, now: datetime) -> None:
    if not row.schedule:
        return
    try:
        due = row.next_run_at is None or _utc(row.next_run_at) <= _utc(now)
        if not due:
            return
        next_occurrence = next_run(row.schedule, now)
        if not _legacy_schedule_allowed(db, row, now):
            db.commit()
            return
        _admit_schedule_occurrence(db, row, now, next_occurrence)
    except ValueError:
        # Invalid schedules remain visible in the UI rather than crashing the worker.
        row.enabled = 0
        row.updated_at = now
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.error("Automation admission failed (%s); occurrence retained for retry.", type(exc).__name__)


def _schedule_task(db, row: ScheduledTask, now: datetime) -> None:
    if row.next_run_at and _utc(row.next_run_at) > _utc(now):
        return
    try:
        next_occurrence = next_run(row.cron, now)
        if not _legacy_schedule_allowed(db, row, now):
            db.commit()
            return
        _admit_schedule_occurrence(db, row, now, next_occurrence)
    except ValueError:
        row.enabled = 0
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.error("Scheduled task admission failed (%s); occurrence retained for retry.", type(exc).__name__)


def _admit_schedule_occurrence(
    db, row: Automation | ScheduledTask, observed_at: datetime, following: datetime
) -> WorkJob | None:
    """CAS the due occurrence and admit Work in the same transaction.

    The update locks the schedule before planning. Competing schedulers with
    the same snapshot cannot both advance it; rollback restores the due time
    if Work admission/checkpoint/usage fails. No external execution occurs here.
    """
    model = type(row)
    due = row.next_run_at
    automatic = isinstance(row, Automation)
    goal = row.instruction if automatic else row.goal
    ready = not automatic or not row.approval_required or bool(row.approved)
    conditions = [
        model.id == row.id,
        model.username == row.username,
        model.enabled == 1,
        model.project_id == row.project_id,
        model.next_run_at == due,
    ]
    changes = {"next_run_at": following}
    if automatic:
        conditions.extend(
            [
                Automation.instruction == goal,
                Automation.schedule == row.schedule,
                Automation.approval_required == row.approval_required,
                Automation.approved == row.approved,
            ]
        )
        changes["updated_at"] = observed_at
    else:
        conditions.extend([ScheduledTask.goal == goal, ScheduledTask.cron == row.cron])
    if ready:
        changes["last_run_at"] = observed_at
    claimed = db.execute(
        update(model).where(*conditions).values(**changes).execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        db.rollback()
        db.refresh(row)
        return None
    job = None
    if ready:
        occurrence = _utc(due or observed_at).isoformat()
        job = task_work.admit(
            db,
            row.username,
            SimpleNamespace(
                goal=goal,
                project_id=row.project_id,
                approval_required=False,
                input={
                    "schedule": {
                        "id": row.id,
                        "kind": "automation" if automatic else "scheduled_task",
                        "occurrence": occurrence,
                    }
                },
            ),
            persist=False,
        )
        job.plan_json = {
            **job.plan_json,
            "schedule_source": {
                "id": row.id,
                "kind": "automation" if automatic else "scheduled_task",
                "occurrence": occurrence,
            },
        }
        db.add(
            AuditLogRecord(
                username=row.username,
                event="schedule.work.admitted",
                details={
                    "schedule_id": row.id,
                    "work_job_id": job.id,
                    "occurrence": occurrence,
                    "schedule_kind": "automation" if automatic else "scheduled_task",
                },
            )
        )
    db.commit()
    db.refresh(row)
    return job


def _schedule_mission(db, row: WorkMission, observed_at: datetime) -> None:
    if row.next_run_at is None or _utc(row.next_run_at) > _utc(observed_at):
        return
    due = row.next_run_at
    failure = (row.policy_json or {}).get("schedule_error") or {}
    due_key = ("schedule:" if row.schedule_cron else "once:") + _utc(due).isoformat()
    if failure.get("trigger_key") == due_key:
        if failure.get("exhausted"):
            return
        if failure.get("retry_after") and _utc(datetime.fromisoformat(failure["retry_after"])) > _utc(observed_at):
            return
    if not row.schedule_cron:
        from app.services.work_missions import once_due, once_key

        configured = once_due(row)
        if configured is None or configured != _utc(due):
            return
        key = once_key(configured)
        active = (
            db.query(WorkMissionRun.trigger_key)
            .join(WorkJob, WorkJob.id == WorkMissionRun.job_id)
            .filter(
                WorkMissionRun.mission_id == row.id,
                WorkJob.status.notin_(("completed", "failed", "cancelled")),
            )
            .first()
        )
        if active is not None and active[0] != key:
            return  # Preserve the due time until the preceding Run settles.
        trigger_run(db, row.username, row.id, key, observed_at=_utc(observed_at))
        db.execute(
            update(WorkMission)
            .where(
                WorkMission.id == row.id,
                WorkMission.status == "active",
                WorkMission.next_run_at == due,
            )
            .values(status="paused", next_run_at=None, last_run_at=due, updated_at=observed_at)
        )
        db.commit()
        return
    count = (
        db.query(WorkMissionRun)
        .filter(
            WorkMissionRun.mission_id == row.id,
            WorkMissionRun.trigger_key.like("schedule:%"),
        )
        .count()
    )
    cap = int((row.policy_json or {}).get("max_scheduled_runs") or 0)
    if cap <= 0 or count >= cap:
        db.execute(
            update(WorkMission)
            .where(
                WorkMission.id == row.id,
                WorkMission.status == "active",
                WorkMission.next_run_at == due,
            )
            .values(status="paused", next_run_at=None, updated_at=observed_at)
        )
        db.commit()
        return
    active_run = (
        db.query(WorkMissionRun.trigger_key)
        .join(WorkJob, WorkJob.id == WorkMissionRun.job_id)
        .filter(
            WorkMissionRun.mission_id == row.id,
            WorkJob.status.notin_(("completed", "failed", "cancelled")),
        )
        .first()
    )
    if active_run is None:
        # The due timestamp is the idempotency key. Replaying this cycle after
        # a crash returns the same Work job instead of performing another action.
        trigger_run(db, row.username, row.id, f"schedule:{_utc(due).isoformat()}", observed_at=_utc(observed_at))
        db.refresh(row)
    triggered_this_due = active_run is None or active_run[0] == f"schedule:{_utc(due).isoformat()}"
    # trigger_run may have replayed an already committed Run after a crash.
    # Count durable links, not attempted dispatches, before pausing at the cap.
    persisted_count = (
        db.query(WorkMissionRun)
        .filter(
            WorkMissionRun.mission_id == row.id,
            WorkMissionRun.trigger_key.like("schedule:%"),
        )
        .count()
    )
    reached_cap = persisted_count >= cap
    next_occurrence = None if reached_cap else next_run(row.schedule_cron, observed_at, (row.policy_json or {}).get("time_zone"),
                                                                 standard=True)
    db.execute(
        update(WorkMission)
        .where(
            WorkMission.id == row.id,
            WorkMission.status == "active",
            WorkMission.next_run_at == due,
        )
        .values(
            status="paused" if reached_cap else "active",
            next_run_at=next_occurrence,
            last_run_at=due if triggered_this_due else row.last_run_at,
            updated_at=observed_at,
        )
    )
    db.commit()


def run_scheduler_cycle(db, now: datetime | None = None) -> list[dict]:
    """Persist due work for one scheduler cycle."""

    observed_at = now or datetime.now(timezone.utc)
    for row in db.query(ScheduledTask).filter(ScheduledTask.enabled == 1).all():
        _schedule_task(db, row, observed_at)
    for row in db.query(Automation).filter(Automation.enabled == 1).all():
        _schedule_automation(db, row, observed_at)
    db.commit()
    results: list[dict] = []
    for mission in db.query(WorkMission).filter(WorkMission.status == "active").all():
        if (mission.policy_json or {}).get("event_subscription"):
            try:
                process_run_event(db, mission.username, mission.id)
            except Exception as exc:
                db.rollback()
                logger.error("Mission event evaluation failed (%s).", type(exc).__name__)
    for row in db.query(WorkMission).filter(WorkMission.status == "active", WorkMission.next_run_at.is_not(None)).all():
        mission_id, username, due = row.id, row.username, _utc(row.next_run_at)
        trigger_key = ("schedule:" if row.schedule_cron else "once:") + due.isoformat()
        try:
            _schedule_mission(db, row, observed_at)
        except Exception as exc:
            db.rollback()
            logger.error("Mission scheduling failed (%s).", type(exc).__name__)
            try:
                record_schedule_error(db, username, mission_id, due, trigger_key, _utc(observed_at))
            except Exception as record_exc:
                db.rollback()
                logger.error("Mission scheduling diagnostic failed (%s).", type(record_exc).__name__)
    try:
        from app.services import agent_loop
        agent_loop.purge_private(db, _utc(observed_at))
    except Exception as exc:
        db.rollback()
        logger.error("Private chat cleanup failed (%s).", type(exc).__name__)
    try:
        from app.services import retention
        retention.purge(db, _utc(observed_at))
    except Exception as exc:
        db.rollback()
        logger.error("Data retention cleanup failed (%s).", type(exc).__name__)
    try:
        from app.services import slack_team
        slack_team.deliver(db)
    except Exception as exc:
        db.rollback()
        logger.error("Slack replies failed (%s).", type(exc).__name__)
    try:
        from app.services import care
        care.run_due(db, _utc(observed_at))
    except Exception as exc:
        db.rollback()
        logger.error("Saker Care scheduling failed (%s).", type(exc).__name__)
    return results


def main():
    instance_id = new_instance_id()
    cycles = 0
    ticker = HeartbeatLoop(SessionLocal, instance_id, "scheduler", cycles)
    ticker.start()
    try:
        while True:
            db = SessionLocal()
            try:
                ticker.update("busy", cycles)
                run_scheduler_cycle(db)
                cycles += 1
                ticker.update("idle", cycles)
            except Exception as exc:
                db.rollback()
                # Provider/DB exception strings may include secrets. Keep the worker
                # alive and log only the exception type; errors remain in run history.
                logger.error("Scheduler cycle failed (%s); retrying next cycle", type(exc).__name__)
                ticker.update("error", cycles, error_type=type(exc).__name__, immediate=True)
            finally:
                db.close()
            time.sleep(15)
    finally:
        ticker.stop()


if __name__ == "__main__":
    main()
