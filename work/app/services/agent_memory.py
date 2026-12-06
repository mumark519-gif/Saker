"""Saker's memory: short facts about the person that carry across chats.

Stored in the existing ``memories`` table (category "saker"). The person can see, edit, delete,
clear and turn off memory in Settings; Saker adds to it with the ``remember`` tool.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import Memory

CATEGORY = "saker"
MAX_ITEMS = 200
MAX_CHARS = 500
PROMPT_ITEMS = 60

# Never kept, even if asked: secrets and identifiers that would hurt if leaked.
_BLOCKED = [
    (re.compile(r"\b(?:\d[ -]?){13,19}\b"), "card or account numbers"),
    (re.compile(r"(?i)\b(password|passcode|pin|api[_ -]?key|secret key|token)\b\s*(is|:|=)"), "passwords or keys"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "ID numbers"),
]


SETTING = "saker-setting"
OFF_KEY = "saker:memory_off"


def enabled(db: Session, username: str) -> bool:
    """Memory is on unless the person turned it off (kept as one row in the same table)."""
    return db.query(Memory).filter(Memory.username == username, Memory.key == OFF_KEY).first() is None


def set_enabled(db: Session, username: str, on: bool) -> None:
    row = db.query(Memory).filter(Memory.username == username, Memory.key == OFF_KEY).first()
    if on and row:
        db.delete(row)
    elif not on and not row:
        db.add(Memory(username=username, key=OFF_KEY, value="off", category=SETTING))
    db.commit()


def _rows(db: Session, username: str):
    return (db.query(Memory).filter(Memory.username == username, Memory.category == CATEGORY)
            .order_by(Memory.updated_at.desc()).all())


def items(db: Session, username: str) -> list[dict]:
    return [{"id": m.id, "text": m.value or "", "updated_at": m.updated_at.isoformat() if m.updated_at else None}
            for m in _rows(db, username)]


def check(text: str) -> str:
    text = " ".join((text or "").split())
    if not text:
        raise ValueError("Write something to remember.")
    if len(text) > MAX_CHARS:
        raise ValueError(f"Keep a memory under {MAX_CHARS} characters.")
    for pattern, what in _BLOCKED:
        if pattern.search(text):
            raise ValueError(f"Saker doesn't keep {what} in memory.")
    return text


def add(db: Session, username: str, text: str) -> dict:
    text = check(text)
    rows = _rows(db, username)
    same = next((m for m in rows if (m.value or "").strip().lower() == text.lower()), None)
    if same:
        same.updated_at = datetime.now(timezone.utc)
        db.commit()
        return {"id": same.id, "text": same.value}
    if len(rows) >= MAX_ITEMS:
        raise ValueError("Memory is full. Delete some memories in Settings first.")
    row = Memory(username=username, key=f"saker:{uuid.uuid4().hex}", value=text, category=CATEGORY, importance=5, confidence=100)
    db.add(row)
    db.commit()
    return {"id": row.id, "text": row.value}


def update(db: Session, username: str, memory_id: int, text: str) -> dict:
    row = _one(db, username, memory_id)
    row.value = check(text)
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"id": row.id, "text": row.value}


def delete(db: Session, username: str, memory_id: int) -> None:
    db.delete(_one(db, username, memory_id))
    db.commit()


def clear(db: Session, username: str) -> int:
    n = db.query(Memory).filter(Memory.username == username, Memory.category == CATEGORY).delete(synchronize_session=False)
    db.commit()
    return n


def forget_matching(db: Session, username: str, text: str) -> int:
    """Delete memories that contain the given words (the agent's ``forget``)."""
    words = [w for w in re.findall(r"\w+", (text or "").lower()) if len(w) > 2]
    if not words:
        return 0
    gone = 0
    for m in _rows(db, username):
        value = (m.value or "").lower()
        if all(w in value for w in words):
            db.delete(m)
            gone += 1
    db.commit()
    return gone


def _one(db: Session, username: str, memory_id: int) -> Memory:
    row = db.query(Memory).filter(Memory.id == memory_id, Memory.username == username, Memory.category == CATEGORY).first()
    if not row:
        raise LookupError("That memory doesn't exist.")
    return row


def prompt(db: Session, username: str) -> str:
    """What Saker knows about the person, for the system prompt. Empty when memory is off or empty."""
    if not enabled(db, username):
        return ""
    rows = _rows(db, username)[:PROMPT_ITEMS]
    if not rows:
        return ("\n\nMemory: you can remember lasting facts about this person with the remember tool "
                "(nothing is saved yet).")
    lines = "\n".join(f"- {m.value}" for m in rows)
    return (
        "\n\nWhat you remember about this person (from earlier chats; they can edit this in Settings):\n"
        f"{lines}\n"
        "Use these only where they actually change your answer. Don't mention that you remember them or list them back "
        "unless asked. If something here is contradicted by what they say now, trust what they say now and update memory."
    )
