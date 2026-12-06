"""Service-to-service endpoints.

Saker has one plan for both products and Saker Code holds the billing. Saker
Work calls this endpoint to read a person's plan by their verified email. It is
disabled unless SAKER_INTERNAL_TOKEN is set, and the caller must send the same
token.
"""
from __future__ import annotations

import hmac

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import McpServer, PlanTier, Subscription, User

router = APIRouter(prefix="/api/internal", tags=["internal"])

ACTIVE = {"active", "trialing", "past_due"}


def _require_token(x_saker_internal_token: str = Header(default="")) -> None:
    expected = get_settings().saker_internal_token
    if not expected:
        raise HTTPException(status_code=404, detail="Not found")
    if not hmac.compare_digest(x_saker_internal_token.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Invalid internal token")


@router.get("/entitlements", dependencies=[Depends(_require_token)])
def entitlements(email: str = Query(min_length=3, max_length=320), db: Session = Depends(get_db)) -> dict:
    from app.services.complimentary import complimentary_plan

    user = db.query(User).filter(func.lower(User.email) == email.strip().lower()).first()
    comp = complimentary_plan(email)
    if comp is not None and (user is None or user.plan in (PlanTier.free, PlanTier.key)):
        # Work verified this email itself before asking.
        return {"plan": comp.value, "status": "complimentary"}
    if user is None or not user.email_verified:
        return {"plan": "free", "status": "none"}
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    if user.plan == PlanTier.free or (sub is not None and sub.status not in ACTIVE):
        return _trial_entitlement(user, sub)
    return {"plan": user.plan.value, "status": sub.status if sub else "active"}


def _trial_entitlement(user: User, sub: Subscription | None) -> dict:
    """Accounts without a paid plan: a trial while it lasts, then nothing until they choose one."""
    from app.services.plans import trial_active, trial_ends_at

    ends = trial_ends_at(user)
    if ends is not None and trial_active(user):
        return {"plan": "trial", "status": "trialing", "trial_ends_at": ends.isoformat()}
    status = "trial_ended" if ends is not None else (sub.status if sub else "none")
    return {"plan": "free", "status": status, **({"trial_ends_at": ends.isoformat()} if ends is not None else {})}


# ---- Tool servers for Saker Work -------------------------------------------------------------
# People connect MCP tool servers once, in Saker Code. Saker Work uses them through these two
# endpoints, so keys and sign-in tokens never leave Saker Code. Read-only tools run directly;
# anything else needs allow_write, which Work sends only after the person approved the exact call.


def _mcp_user(db: Session, email: str) -> User | None:
    from app.services.mcp_policy import plan_allows_mcp

    user = db.query(User).filter(func.lower(User.email) == email.strip().lower()).first()
    if user is None or not user.email_verified or not plan_allows_mcp(user.plan):
        return None
    return user


def _connected(db: Session, user: User) -> list[McpServer]:
    return (
        db.query(McpServer)
        .filter(McpServer.user_id == user.id, McpServer.enabled.is_(True), McpServer.status == "connected")
        .all()
    )


@router.get("/mcp/servers", dependencies=[Depends(_require_token)])
def mcp_servers(email: str = Query(min_length=3, max_length=320), db: Session = Depends(get_db)) -> dict:
    from app.services.mcp_policy import is_read_only

    user = _mcp_user(db, email)
    if user is None:
        return {"servers": []}
    return {
        "servers": [
            {
                "name": row.name,
                "tools": [
                    {
                        "name": t.get("name"),
                        "description": t.get("description", ""),
                        "inputSchema": t.get("inputSchema") or {"type": "object"},
                        "read_only": is_read_only(t),
                    }
                    for t in (row.tools or [])
                    if isinstance(t, dict) and t.get("name")
                ],
            }
            for row in _connected(db, user)
        ]
    }


class McpCallBody(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    server: str = Field(min_length=1, max_length=120)
    tool: str = Field(min_length=1, max_length=200)
    arguments: dict[str, Any] = Field(default_factory=dict)
    allow_write: bool = False


@router.post("/mcp/call", dependencies=[Depends(_require_token)])
def mcp_call(body: McpCallBody, db: Session = Depends(get_db)) -> dict:
    from app.services import mcp_access
    from app.services.mcp_policy import is_read_only

    user = _mcp_user(db, body.email)
    if user is None:
        return {"ok": False, "error": "Tool servers aren't available on this plan."}
    row = next((r for r in _connected(db, user) if r.name == body.server), None)
    if row is None:
        return {"ok": False, "error": f"The {body.server} tool server isn't connected."}
    tool = next((t for t in (row.tools or []) if isinstance(t, dict) and t.get("name") == body.tool), None)
    if tool is None:
        return {"ok": False, "error": f"{body.server} has no tool called {body.tool}."}
    if not body.allow_write and not is_read_only(tool):
        return {"ok": False, "error": "This tool can change things, so it needs your approval first."}
    out = mcp_access.call_tool(db, row, body.tool, body.arguments)
    if out.get("ok") and isinstance(out.get("result"), dict) and out["result"].get("isError"):
        out = {"ok": False, "error": "The tool server reported an error.", "result": out["result"]}
    return out


# ---- Account export and deletion from Saker Work ------------------------------------------------


@router.get("/accounts/export", dependencies=[Depends(_require_token)])
def account_export(email: str = Query(min_length=3, max_length=320), db: Session = Depends(get_db)) -> dict:
    from app.services.account import export_user

    user = db.query(User).filter(func.lower(User.email) == email.strip().lower()).first()
    return {"found": False} if user is None else {"found": True, "data": export_user(db, user)}


class AccountDeleteBody(BaseModel):
    email: str = Field(min_length=3, max_length=320)


@router.post("/accounts/delete", dependencies=[Depends(_require_token)])
def account_delete(body: AccountDeleteBody, db: Session = Depends(get_db)) -> dict:
    from app.services import payments
    from app.services.account import delete_user

    user = db.query(User).filter(func.lower(User.email) == body.email.strip().lower()).first()
    if user is None:
        return {"ok": True, "deleted": False}
    try:
        delete_user(db, user)
    except payments.BillingError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Couldn't stop the subscription; nothing was deleted.") from exc
    return {"ok": True, "deleted": True}
