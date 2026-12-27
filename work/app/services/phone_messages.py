"""Saker texts or WhatsApps people (through Twilio), so it reaches them like a teammate: Saker Care alerts, a change
that made things worse, "Saker needs you to decide", and the morning brief. Claude's agents only reach you in the app.

People add a number in Settings and confirm it with a 6-digit code: nothing is ever sent to an unconfirmed number.
"Important" (the default) sends only alerts, decisions and the brief; "everything" also sends finished tasks.
At most DAILY_LIMIT messages a day per person, so a busy day never floods a phone.

Sending piggybacks on the push hook: every Notification saved anywhere is offered here after it commits.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import requests
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.settings import settings
from app.models import PhoneContact

log = logging.getLogger(__name__)
IMPORTANT = {"care_alert", "care_regressed", "care_brief", "care_competitor", "decision_requested", "code_needs_you", "code_failed", "scheduled_done", "care_differs", "care_check_failed"}
EVERYTHING = IMPORTANT | {"care_done", "care_ideas", "care_report", "work_completed", "code_done"}
DAILY_LIMIT = 20
CODE_MINUTES = 10
MAX_ATTEMPTS = 5
E164 = re.compile(r"^\+[1-9]\d{7,14}$")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def channels() -> list[str]:
    """What this server can send: depends on which Twilio senders are set."""
    if not (settings.twilio_account_sid and settings.twilio_auth_token):
        return []
    return [c for c, sender in (("whatsapp", settings.twilio_whatsapp_from), ("sms", settings.twilio_sms_from)) if sender]


def normalize(phone: str) -> str:
    digits = re.sub(r"[\s().-]", "", phone or "")
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    if not E164.match(digits):
        raise HTTPException(422, "Enter the number with its country code, like +92 300 1234567.")
    return digits


def _hash(username: str, code: str) -> str:
    return hmac.new(settings.secret_key.encode(), f"phone:{username}:{code}".encode(), hashlib.sha256).hexdigest()


def _send(channel: str, phone: str, title: str, body: str) -> bool:
    """One message through Twilio. Returns True when Twilio accepted it."""
    sid, token = settings.twilio_account_sid, settings.twilio_auth_token
    if not sid or not token:
        return False
    data: dict[str, str] = {}
    if channel == "whatsapp":
        sender = settings.twilio_whatsapp_from or ""
        data["To"], data["From"] = f"whatsapp:{phone}", f"whatsapp:{sender.removeprefix('whatsapp:')}"
        if settings.twilio_whatsapp_template_sid:
            import json

            data["ContentSid"] = settings.twilio_whatsapp_template_sid
            data["ContentVariables"] = json.dumps({"1": title[:120], "2": body[:900]})
        else:
            data["Body"] = f"*{title}*\n{body}"[:1500]
    else:
        sender = settings.twilio_sms_from or ""
        data["To"] = phone
        data["MessagingServiceSid" if sender.startswith("MG") else "From"] = sender
        data["Body"] = f"{title}\n{body}"[:1500]
    try:
        reply = requests.post(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json", data=data,
                              auth=(sid, token), timeout=15)
    except requests.RequestException as exc:
        log.warning("Twilio unreachable (%s)", type(exc).__name__)
        return False
    if reply.status_code >= 300:
        log.warning("Twilio refused a message (%s)", reply.status_code)
        return False
    return True


def status(db: Session, username: str) -> dict[str, Any]:
    row = db.get(PhoneContact, username)
    return {"channels": channels(),
            "contact": None if row is None else {"phone": row.phone, "channel": row.channel, "level": row.level,
                                                "verified": bool(row.verified), "waiting_for_code": bool(row.code_hash)}}


def start(db: Session, username: str, phone: str, channel: str, level: str = "important") -> dict[str, Any]:
    """Save a number and send it a code. Until the code is entered, nothing else is sent there."""
    if channel not in channels():
        raise HTTPException(503, "Texts and WhatsApp messages aren't switched on for this Saker server yet.")
    phone = normalize(phone)
    level = level if level in {"important", "everything"} else "important"
    row = db.get(PhoneContact, username)
    if row is not None and row.code_expires_at and row.updated_at and \
            _now() - _aware(row.updated_at) < timedelta(seconds=30) and row.code_hash:
        raise HTTPException(429, "A code was just sent. Wait a few seconds before asking for another.")
    code = f"{secrets.randbelow(1_000_000):06d}"
    if row is None:
        row = PhoneContact(username=username, phone=phone, channel=channel, level=level)
        db.add(row)
    row.phone, row.channel, row.level, row.verified = phone, channel, level, False
    row.code_hash, row.code_expires_at, row.attempts, row.updated_at = _hash(username, code), _now() + timedelta(minutes=CODE_MINUTES), 0, _now()
    if not _send(channel, phone, "Your Saker code", f"{code} is your code to get Saker messages here. It expires in {CODE_MINUTES} minutes."):
        db.rollback()
        raise HTTPException(502, "The code couldn't be sent to that number. Check it and try again.")
    db.commit()
    return status(db, username)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def verify(db: Session, username: str, code: str) -> dict[str, Any]:
    row = db.get(PhoneContact, username)
    if row is None or not row.code_hash:
        raise HTTPException(409, "Ask for a code first.")
    if row.attempts >= MAX_ATTEMPTS or not row.code_expires_at or _aware(row.code_expires_at) < _now():
        row.code_hash = None
        db.commit()
        raise HTTPException(410, "That code has expired. Ask for a new one.")
    row.attempts += 1
    if not hmac.compare_digest(row.code_hash, _hash(username, re.sub(r"\D", "", code or ""))):
        db.commit()
        raise HTTPException(400, "That code isn't right. Check the message and try again.")
    row.verified, row.code_hash, row.code_expires_at = True, None, None
    db.commit()
    return status(db, username)


def update(db: Session, username: str, level: str) -> dict[str, Any]:
    row = db.get(PhoneContact, username)
    if row is None:
        raise HTTPException(404, "Add a number first.")
    row.level = level if level in {"important", "everything"} else "important"
    db.commit()
    return status(db, username)


def remove(db: Session, username: str) -> None:
    row = db.get(PhoneContact, username)
    if row is not None:
        db.delete(row)
        db.commit()


def wanted(row: PhoneContact, kind: str) -> bool:
    return bool(row.verified) and kind in (EVERYTHING if row.level == "everything" else IMPORTANT)


def deliver(notes: list[dict[str, Any]]) -> int:
    """Send these notifications to confirmed numbers that want them. Returns how many went out."""
    from app.database import SessionLocal

    if not notes or not channels():
        return 0
    sent = 0
    with SessionLocal() as db:
        for note in notes:
            row = db.get(PhoneContact, note["username"])
            if row is None or not wanted(row, note.get("kind") or "") or row.channel not in channels():
                continue
            today = _now().date().isoformat()
            if row.sent_day != today:
                row.sent_day, row.sent_today = today, 0
            if row.sent_today >= DAILY_LIMIT:
                continue
            link = note.get("link") or (f"{settings.public_base_url.rstrip('/')}/#/run/{note['work_job_id']}"
                                        if note.get("work_job_id") else f"{settings.public_base_url.rstrip('/')}/#/")
            if _send(row.channel, row.phone, note["title"], f"{note['message'][:900]}\n\n{link}"):
                row.sent_today += 1
                sent += 1
        db.commit()
    return sent
