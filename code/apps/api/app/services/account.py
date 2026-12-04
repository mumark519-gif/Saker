"""Export and permanently delete a person's Saker Code data.

People can do this from Saker Code itself, and Saker Work calls the internal endpoints when someone
exports or deletes their Saker account there, so one request covers both products.

Deletion cancels an active Paddle subscription first (so nobody keeps being charged), then removes
the user row; every table that belongs to the user is removed with it (``ON DELETE CASCADE``), the
audit log keeps its entries without the user link, and project folders on disk are deleted.
"""

from __future__ import annotations

import logging
import shutil
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models import (
    AgentTask,
    BillingEvent,
    Conversation,
    CreditTransaction,
    McpServer,
    Message,
    Project,
    Subscription,
    UsageEvent,
    User,
    UserPreference,
    UserProviderKey,
)
from app.services.audit import audit

logger = logging.getLogger(__name__)


def _iso(value: Any) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else None


def export_user(db: Session, user: User) -> dict[str, Any]:
    """Everything Saker Code holds about the person, without secrets (keys and tokens are omitted)."""
    projects = db.query(Project).filter(Project.owner_id == user.id).all()
    conversations = db.query(Conversation).filter(Conversation.user_id == user.id).all()
    conv_ids = [c.id for c in conversations]
    messages = db.query(Message).filter(Message.conversation_id.in_(conv_ids)).all() if conv_ids else []
    by_conv: dict[Any, list[Message]] = {}
    for m in messages:
        by_conv.setdefault(m.conversation_id, []).append(m)
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    prefs = db.query(UserPreference).filter(UserPreference.user_id == user.id).first()
    return {
        "format": "saker-code-export",
        "version": 1,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "profile": {"email": user.email, "name": user.name, "plan": user.plan.value,
                    "email_verified": user.email_verified, "created_at": _iso(user.created_at)},
        "subscription": ({"provider": sub.provider, "status": sub.status, "plan": sub.plan.value,
                          "current_period_end": _iso(sub.current_period_end)} if sub else None),
        "preferences": prefs.data if prefs else {},
        "projects": [{"id": str(p.id), "name": p.name, "description": p.description,
                      "github_repo": p.github_repo, "created_at": _iso(p.created_at)} for p in projects],
        "conversations": [
            {"id": str(c.id), "title": c.title, "created_at": _iso(c.created_at),
             "messages": [{"role": m.role, "content": m.content, "created_at": _iso(m.created_at)}
                          for m in sorted(by_conv.get(c.id, []), key=lambda x: x.created_at or datetime.min)]}
            for c in conversations
        ],
        "agent_tasks": [{"id": str(t.id), "goal": t.goal, "status": t.status.value, "created_at": _iso(t.created_at),
                         "summary": (t.result or {}).get("summary") if isinstance(t.result, dict) else None}
                        for t in db.query(AgentTask).filter(AgentTask.user_id == user.id).all()],
        "tool_servers": [{"name": s.name, "transport": s.transport, "url": s.url, "command": s.command,
                          "tools": [t.get("name") for t in (s.tools or []) if isinstance(t, dict)]}
                         for s in db.query(McpServer).filter(McpServer.user_id == user.id).all()],
        "model_keys": [k.provider for k in db.query(UserProviderKey).filter(UserProviderKey.user_id == user.id).all()],
        "billing_events": [{"kind": e.kind, "amount_cents": e.amount_cents, "currency": e.currency,
                            "provider": e.provider, "created_at": _iso(e.created_at)}
                           for e in db.query(BillingEvent).filter(BillingEvent.user_id == user.id).all()],
        "credit_transactions": [{"kind": t.kind, "amount": t.amount, "balance_after": t.balance_after,
                                 "created_at": _iso(t.created_at)}
                                for t in db.query(CreditTransaction).filter(CreditTransaction.user_id == user.id).all()],
        "usage": [{"kind": u.kind, "model_id": u.model_id, "tokens_in": u.tokens_in, "tokens_out": u.tokens_out,
                   "created_at": _iso(u.created_at)}
                  for u in db.query(UsageEvent).filter(UsageEvent.user_id == user.id).all()],
    }


def delete_user(db: Session, user: User) -> None:
    """Permanently delete the person's Saker Code account and data. Raises if billing can't be stopped."""
    from app.services import payments
    from app.services.files import project_root

    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    if (sub and sub.provider == "paddle" and sub.provider_subscription_id
            and sub.status not in {"cancelled", "canceled"} and payments.configured()):
        # Stop billing now; refuse to delete if Paddle can't confirm, so nobody is charged for a gone account.
        payments.cancel_now(sub.provider_subscription_id)
    folders = [project_root(p.id) for p in db.query(Project).filter(Project.owner_id == user.id).all()]
    user_id = user.id
    audit(db, action="account.deleted", user_id=None, resource=str(user_id), meta={})
    db.delete(user)
    db.commit()
    for folder in folders:
        shutil.rmtree(folder, ignore_errors=True)
    logger.info("Deleted Saker Code account %s", user_id)
