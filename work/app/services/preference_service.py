from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import User, UserPreference

MAX_CUSTOM_INSTRUCTIONS = 4000
# Same list as Saker Code's Settings (code/apps/api/app/services/personal.py).
LANGUAGES = {
    "auto", "English", "Urdu", "Arabic", "Hindi", "Bengali", "Punjabi", "Pashto", "Persian", "Turkish", "Spanish",
    "Portuguese", "French", "German", "Italian", "Dutch", "Russian", "Ukrainian", "Polish", "Chinese (Simplified)",
    "Chinese (Traditional)", "Japanese", "Korean", "Indonesian", "Malay", "Vietnamese", "Thai", "Filipino", "Swahili",
}


class PreferenceError(ValueError):
    """Raised when account preferences cannot be stored as requested."""


def _serialize(row: UserPreference | None) -> dict[str, str | None]:
    return {
        "custom_instructions": (row.custom_instructions if row else "") or "",
        "reply_language": (getattr(row, "reply_language", None) if row else None) or "auto",
        "updated_at": row.updated_at.isoformat() if row and row.updated_at else None,
    }


def get_preferences(db: Session, username: str) -> dict[str, str | None]:
    row = db.query(UserPreference).filter(UserPreference.username == username).first()
    return _serialize(row)


def set_custom_instructions(db: Session, username: str, instructions: str,
                            reply_language: str | None = None) -> dict[str, str | None]:
    if db.query(User).filter(User.username == username).first() is None:
        raise LookupError("Account not found")
    text = str(instructions or "").strip()
    if len(text) > MAX_CUSTOM_INSTRUCTIONS:
        raise PreferenceError(f"Custom instructions cannot exceed {MAX_CUSTOM_INSTRUCTIONS} characters.")
    if reply_language is not None and reply_language not in LANGUAGES:
        raise PreferenceError("Pick a language from the list.")
    row = db.query(UserPreference).filter(UserPreference.username == username).first()
    now = datetime.now(timezone.utc)
    if row is None:
        row = UserPreference(username=username, custom_instructions=text, reply_language=reply_language or "auto",
                             updated_at=now)
        db.add(row)
    else:
        row.custom_instructions = text
        if reply_language is not None:
            row.reply_language = reply_language
        row.updated_at = now
    db.commit()
    db.refresh(row)
    return _serialize(row)
