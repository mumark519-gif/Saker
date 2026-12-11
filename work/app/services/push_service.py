"""Push notifications: every in-app notification also reaches the person's phones and computers.

Any code that adds a ``Notification`` gets this for free: new notifications are collected when the
session flushes and sent after it commits, on a background thread, so a slow push service never
holds up a request or a task. Devices that are gone (HTTP 404/410) are removed.
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.core.settings import settings
from app.models import Notification, PushSubscription

log = logging.getLogger(__name__)
MAX_DEVICES = 10
_PENDING = "saker_push_pending"


def configured() -> bool:
    return bool(settings.vapid_public_key and settings.vapid_private_key)


def public_key() -> str | None:
    return settings.vapid_public_key if configured() else None


def _hash(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode()).hexdigest()


def subscribe(db: Session, username: str, endpoint: str, p256dh: str, auth: str, device: str = "") -> dict[str, Any]:
    if not configured():
        raise HTTPException(503, "Push notifications aren't set up on this server yet.")
    if not endpoint.startswith("https://"):
        raise HTTPException(422, "That device can't get notifications.")
    found = db.query(PushSubscription).filter(PushSubscription.endpoint_hash == _hash(endpoint)).first()
    if found is not None:
        found.username, found.p256dh, found.auth, found.device = username, p256dh, auth, device[:120]
    else:
        mine = (db.query(PushSubscription).filter(PushSubscription.username == username)
                .order_by(PushSubscription.created_at).all())
        for old in mine[: max(0, len(mine) - MAX_DEVICES + 1)]:
            db.delete(old)
        db.add(PushSubscription(id=uuid4().hex, username=username, endpoint=endpoint, endpoint_hash=_hash(endpoint),
                                p256dh=p256dh, auth=auth, device=device[:120], created_at=datetime.now(timezone.utc)))
    db.commit()
    return {"ok": True}


def unsubscribe(db: Session, username: str, endpoint: str) -> None:
    db.query(PushSubscription).filter(PushSubscription.endpoint_hash == _hash(endpoint),
                                      PushSubscription.username == username).delete()
    db.commit()


def devices(db: Session, username: str) -> int:
    return db.query(PushSubscription).filter(PushSubscription.username == username).count()


def _link(note: dict[str, Any]) -> str:
    if note.get("link"):
        return str(note["link"])
    base = settings.public_base_url.rstrip("/")
    if note.get("work_job_id"):
        return f"{base}/#/run/{note['work_job_id']}"
    return f"{base}/#/"


def payload(note: dict[str, Any]) -> str:
    return json.dumps({"title": note["title"], "body": note["message"][:300], "url": _link(note), "tag": note["id"][:64]})


def _send_one(sub: PushSubscription, body: str) -> int | None:
    """Send to one device. Returns the HTTP status when the push service refused it, else None."""
    from pywebpush import WebPushException, webpush

    try:
        webpush(subscription_info={"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}},
                data=body, vapid_private_key=settings.vapid_private_key,
                vapid_claims={"sub": settings.vapid_subject}, ttl=24 * 3600, timeout=10)
    except WebPushException as exc:
        return getattr(exc.response, "status_code", None) or 500
    return None


def deliver(notes: list[dict[str, Any]]) -> int:
    """Send these notifications to each owner's devices. Returns how many pushes went out."""
    from app.database import SessionLocal

    if not notes or not configured():
        return 0
    sent = 0
    with SessionLocal() as db:
        for note in notes:
            for sub in db.query(PushSubscription).filter(PushSubscription.username == note["username"]).all():
                try:
                    status = _send_one(sub, payload(note))
                except Exception as exc:  # noqa: BLE001 - one device never stops the others
                    log.warning("Push failed (%s)", type(exc).__name__)
                    continue
                if status in (404, 410):
                    db.delete(sub)  # the device unsubscribed or the app was removed
                elif status is None:
                    sub.last_sent_at = datetime.now(timezone.utc)
                    sent += 1
        db.commit()
    return sent


def test(db: Session, username: str) -> dict[str, Any]:
    if not configured():
        raise HTTPException(503, "Push notifications aren't set up on this server yet.")
    if not devices(db, username):
        raise HTTPException(409, "Turn on notifications on this device first.")
    note = {"id": uuid4().hex, "username": username, "title": "Notifications are on",
            "message": "This is how Saker reaches you when a task needs you or finishes.", "work_job_id": None}
    return {"sent": deliver([note])}


# ------------------------------------------------------------------ every new Notification, after commit

@event.listens_for(Session, "after_flush")
def _collect(session: Session, _ctx) -> None:
    new = [o for o in session.new if isinstance(o, Notification)]
    if new:
        session.info.setdefault(_PENDING, []).extend(
            {"id": n.id, "username": n.username, "title": n.title, "message": n.message, "work_job_id": n.work_job_id,
             "kind": n.kind, "link": getattr(n, "_link", None)}
            for n in new)


def _deliver_everywhere(notes: list[dict[str, Any]]) -> None:
    """Phones and computers (push), then texts and WhatsApp for the ones people asked for."""
    from app.services import phone_messages

    for send in (deliver, phone_messages.deliver):
        try:
            send(notes)
        except Exception as exc:  # noqa: BLE001 - one channel failing never stops another
            log.warning("Notification delivery failed (%s)", type(exc).__name__)


@event.listens_for(Session, "after_commit")
def _send_after_commit(session: Session) -> None:
    from app.services import phone_messages

    notes = session.info.pop(_PENDING, None)
    if notes and (configured() or phone_messages.channels()):
        threading.Thread(target=_deliver_everywhere, args=(notes,), name="saker-push", daemon=True).start()


@event.listens_for(Session, "after_rollback")
def _forget(session: Session) -> None:
    session.info.pop(_PENDING, None)
