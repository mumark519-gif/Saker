"""Conversation references are task context, never execution authority."""
from fastapi import HTTPException

from app.models import AuditLogRecord, Chat, NewsStory


def owned_chat(db, username, chat_id):
    row = db.query(Chat).filter_by(id=chat_id, username=username).first()
    if row is None:
        raise HTTPException(404, "Chat not found")
    return row


def serialize_context(row):
    return {key: (row.context_json or {}).get(key) for key in ("finance_symbol", "news_story_id")}


def update_context(db, username, row, changes):
    # Validate every reference before changing any persisted field.
    story_id = changes.get("news_story_id")
    if story_id and db.get(NewsStory, story_id) is None:
        raise HTTPException(404, "News story not found")
    normalized = dict(changes)
    if "finance_symbol" in normalized:
        normalized["finance_symbol"] = normalized["finance_symbol"].upper() if normalized["finance_symbol"] else None
    previous = serialize_context(row)
    if any(previous[key] != value for key, value in normalized.items()):
        row.context_json = {**(row.context_json or {}), **normalized}
        db.add(AuditLogRecord(username=username, event="chat.context_updated",
                              details={"chat_id": row.id, **normalized}))
        db.commit()
    return serialize_context(row)


def set_company(db, username, row, symbol):
    return update_context(db, username, row, {"finance_symbol": symbol})


def apply_request_context(db, username, request):
    if request.incognito:
        return  # Neither read persisted references nor save temporary choices.
    row = owned_chat(db, username, request.chat_id)
    changes = {key: getattr(request, key) for key in ("finance_symbol", "news_story_id")
               if key in request.model_fields_set}
    saved = update_context(db, username, row, changes)
    for key, value in saved.items():
        setattr(request, key, value)
