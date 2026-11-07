"""In-app notices only. No email, push, provider text or execution permissions."""
import hashlib
from datetime import datetime, timezone

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models import AuditLogRecord, Notification, NotificationPreference, User, WorkApproval, WorkJob, WorkMission


def work_enabled(db: Session, username: str) -> bool:
    preference = db.query(NotificationPreference).filter_by(username=username).populate_existing().first()
    return preference is None or bool(preference.work_enabled)


def mission_notice(db: Session, mission: WorkMission, kind: str, event_key: str) -> None:
    """Caller holds the canonical Mission mutation lock; commit with its state."""
    messages = {
        "mission_deadline": ("Mission deadline reached", "New Run admission stopped and the Mission is paused. Existing Runs were not cancelled. Review the paused deadline in Routines; no completion is claimed."),
        "mission_dispatch_exhausted": ("Mission dispatch needs review", "Scheduled dispatch attempts are exhausted and the Mission is paused. Review its schedule and failure history before resuming; no new Run or completed result is confirmed."),
    }
    if kind not in messages:
        raise ValueError("Unsupported Work notification")
    if not work_enabled(db, mission.username):
        return
    key = f"{mission.id}:{kind}:{event_key}"
    if len(key) > 256:
        raise ValueError("Notification event key too long")
    identity = hashlib.sha256(f"{mission.username}\0{key}".encode()).hexdigest()
    if db.get(Notification, identity) is not None:
        return
    title, message = messages[kind]
    db.add(Notification(id=identity, username=mission.username, event_key=key, kind=kind,
                        mission_id=mission.id, title=title, message=message,
                        created_at=datetime.now(timezone.utc)))


def completed_run_notice(db: Session, job: WorkJob) -> None:
    """Stage a proof-backed notice in the runner's fenced completion transaction.

    No flush or commit here: cancellation/lease loss must roll back the notice
    together with the attempted completion. Never copy goal or provider text.
    """
    from app.services.work_proof import completion_proof_available
    with db.no_autoflush:
        if not completion_proof_available(db, job) or not work_enabled(db, job.username):
            return
        key = f"{job.id}:work_completed"
        identity = hashlib.sha256(f"{job.username}\0{key}".encode()).hexdigest()
        if db.get(Notification, identity) is not None or any(
            isinstance(row, Notification) and row.id == identity for row in db.new
        ):
            return
        db.add(Notification(id=identity, username=job.username, event_key=key,
                            kind="work_completed", work_job_id=job.id, mission_id=None,
                            title="Work run completed",
                            message="This Run passed its completion evidence gate. Open the Run to inspect its proof and saved outputs; this notice does not authorize any further action.",
                            created_at=datetime.now(timezone.utc)))


def decision_requested_notice(db: Session, job: WorkJob, approval: WorkApproval) -> None:
    """Stage an owned Decision request notice; caller commits its waiting state.

    A retained notice records a request, not the Decision's current validity.
    Goals, tool arguments and provider text must not be copied into this inbox.
    """
    with db.no_autoflush:
        if (approval.username != job.username or approval.job_id != job.id
                or approval.status != "pending" or job.status != "waiting_approval"
                or job.cancel_requested or not work_enabled(db, job.username)):
            return
        key = f"{job.id}:decision_requested:{approval.id}"
        identity = hashlib.sha256(f"{job.username}\0{key}".encode()).hexdigest()
        if db.get(Notification, identity) is not None or any(
            isinstance(row, Notification) and row.id == identity for row in db.new
        ):
            return
        db.add(Notification(id=identity, username=job.username, event_key=key,
                            kind="decision_requested", work_job_id=job.id, mission_id=None,
                            title="Work Decision requested",
                            message="A Decision was requested for this Run. Open the Run to review the exact action and its current status or expiry. This notice grants no permission and does not mean the action was performed.",
                            created_at=datetime.now(timezone.utc)))


def serialize_notice(row: Notification) -> dict:
    return {key: getattr(row, key) for key in ("id", "kind", "mission_id", "work_job_id", "title", "message", "created_at", "read_at")}


def notice_page(db: Session, username: str, offset: int, limit: int) -> dict:
    query = db.query(Notification).filter_by(username=username)
    rows = query.order_by(Notification.created_at.desc(), Notification.id.desc()).offset(offset).limit(limit + 1).all()
    return {"notifications": [serialize_notice(row) for row in rows[:limit]], "offset": offset,
            "limit": limit, "has_more": len(rows) > limit,
            "unread_count": query.filter(Notification.read_at.is_(None)).count(),
            "work_enabled": work_enabled(db, username)}


def set_work_enabled(db: Session, username: str, enabled: bool) -> bool:
    # A database guard serializes creation as well as updating a preference.
    claimed = db.execute(update(User).where(User.username == username).values(username=User.username))
    if claimed.rowcount != 1:
        raise LookupError("Account not found")
    row = db.get(NotificationPreference, username)
    if row is None:
        row = NotificationPreference(username=username)
        db.add(row)
    row.work_enabled = int(enabled)
    row.updated_at = datetime.now(timezone.utc)
    db.add(AuditLogRecord(username=username, event="notifications.work_preference_changed", details={"enabled": enabled}))
    db.commit()
    return enabled


def mark_read(db: Session, username: str, identity: str) -> dict:
    row = db.query(Notification).filter_by(id=identity, username=username).first()
    if row is None:
        raise LookupError("Notification not found")
    db.execute(update(Notification).where(Notification.id == identity, Notification.username == username,
                                         Notification.read_at.is_(None)).values(read_at=datetime.now(timezone.utc)))
    db.commit()
    db.refresh(row)
    return serialize_notice(row)
