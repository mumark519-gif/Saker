"""Delete old chats and tasks automatically, like Claude's data controls.

The person picks how long to keep them in Settings → Privacy and data (30, 90, 180 or 365 days; or until they
delete them). The scheduler runs `purge` every cycle. A task or chat counts from when it was last used. Kept no
matter what: starred tasks, tasks still running or waiting on the person, projects, routines and Saker Care
themselves (their old runs go like other tasks), memory, and files in Artifacts.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import Chat, Conversation, UserPreference, WorkJob

CHOICES = (30, 90, 180, 365)
ACTIVE = ("running", "pending", "waiting_approval", "waiting_input", "paused")
BATCH = 200


def get_days(db: Session, username: str) -> int | None:
    row = db.query(UserPreference).filter(UserPreference.username == username).first()
    days = getattr(row, "retention_days", None) if row else None
    return days if days in CHOICES else None


def set_days(db: Session, username: str, days: int | None) -> int | None:
    if days is not None and days not in CHOICES:
        raise ValueError("Choose 30, 90, 180 or 365 days, or keep everything.")
    row = db.query(UserPreference).filter(UserPreference.username == username).first()
    if row is None:
        row = UserPreference(username=username, custom_instructions="", reply_language="auto")
        db.add(row)
    row.retention_days = days
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    return days


def purge(db: Session, now: datetime | None = None) -> int:
    """Delete what's older than each person's choice. Returns how many tasks and chats went."""
    moment = now or datetime.now(timezone.utc)
    gone = 0
    for pref in db.query(UserPreference).filter(UserPreference.retention_days.isnot(None)).all():
        days = pref.retention_days
        if days not in CHOICES:
            continue
        cutoff = (moment - timedelta(days=days)).replace(tzinfo=None)
        jobs = (db.query(WorkJob.id).filter(WorkJob.username == pref.username, WorkJob.updated_at < cutoff,
                                            WorkJob.starred.is_(False), WorkJob.status.notin_(ACTIVE))
                .limit(BATCH).all())
        ids = [j.id for j in jobs]
        if ids:
            db.query(WorkJob).filter(WorkJob.id.in_(ids)).delete(synchronize_session=False)
            gone += len(ids)
        chats = db.query(Chat.id).filter(Chat.username == pref.username, Chat.created_at < cutoff).limit(BATCH).all()
        for (chat_id,) in chats:
            newest = (db.query(Conversation.created_at).filter(Conversation.chat_id == chat_id)
                      .order_by(Conversation.created_at.desc()).first())
            if newest and newest[0] and _naive(newest[0]) >= cutoff:
                continue  # still in use
            db.query(Conversation).filter(Conversation.chat_id == chat_id).delete(synchronize_session=False)
            db.query(Chat).filter(Chat.id == chat_id).delete(synchronize_session=False)
            gone += 1
    if gone:
        db.commit()
    return gone


def _naive(value: datetime) -> datetime:
    return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value

