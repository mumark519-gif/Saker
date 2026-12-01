from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import User, UserPreference

MAX_CUSTOM_INSTRUCTIONS = 4000


class PreferenceError(ValueError):
    """Raised when account preferences cannot be stored as requested."""


def _serialize(row: UserPreference | None) -> dict[str, str | None]:
    return {
        "custom_instructions": (row.custom_instructions if row else "") or "",
        "updated_at": row.updated_at.isoformat() if row and row.updated_at else None,
    }


def get_preferences(db: Session, username: str) -> dict[str, str | None]:
    row = db.query(UserPreference).filter(UserPreference.username == username).first()
    return _serialize(row)


def set_custom_instructions(db: Session, username: str, instructions: str) -> dict[str, str | None]:
    if db.query(User).filter(User.username == username).first() is None:
        raise LookupError("Account not found")
    text = str(instructions or "").strip()
    if len(text) > MAX_CUSTOM_INSTRUCTIONS:
        raise PreferenceError(f"Custom instructions cannot exceed {MAX_CUSTOM_INSTRUCTIONS} characters.")
    row = db.query(UserPreference).filter(UserPreference.username == username).first()
    now = datetime.now(timezone.utc)
    if row is None:
        row = UserPreference(username=username, custom_instructions=text, updated_at=now)
        db.add(row)
    else:
        row.custom_instructions = text
        row.updated_at = now
    db.commit()
    db.refresh(row)
    return _serialize(row)
