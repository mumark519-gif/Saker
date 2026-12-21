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
    """The person's plan and where they stand on their 5-hour and weekly limits (Work verified the email)."""
    from app.services.complimentary import apply as apply_complimentary

    user = apply_complimentary(db, _account(db, email))
    if not user.email_verified:
        # Someone could sign up in Code with this address without owning it: they never pass on a plan.
        return {"plan": "free", "status": "none", **_usage(db, user)}
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    if sub is not None and sub.status not in ACTIVE and user.plan not in (PlanTier.free,):
        return {"plan": "free", "status": sub.status, **_usage(db, user)}
    return {"plan": user.plan.value, "status": sub.status if sub else "active", **_usage(db, user)}


def _usage(db: Session, user: User) -> dict:
    from app.services.usage_limits import status

    return {"usage": status(db, user)}


# ---- Usage from Saker Work --------------------------------------------------------------------
# Work and Code share one pool with 5-hour and weekly limits (services/usage_limits.py). Work reports what each
# model call cost here, and reads the person's standing from /entitlements before starting work.


class WorkUsage(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    cost_usd: float = Field(ge=0, le=100)
    idempotency_key: str = Field(min_length=8, max_length=110)
    meta: dict[str, Any] = Field(default_factory=dict)


def _account(db: Session, email: str) -> User:
    """The person's Saker account. Work verified the email itself; people who have only used Work so far get an
    account here so their usage has a home (they sign in to Code through Work, so no password is set)."""
    from sqlalchemy.exc import IntegrityError

    from app.security import hash_password, new_token

    clean = email.strip().lower()
    user = _find(db, clean)
    if user is None:
        user = User(email=clean, name=clean.split("@")[0], password_hash=hash_password(new_token(32)), email_verified=True)
        db.add(user)
        try:
            db.commit()
        except IntegrityError:
            # Another request made this account first (Work asks for the plan and reports usage at the same time,
            # and a sign-in from Work can create the account too). Use the account that won instead of failing.
            db.rollback()
            user = _find(db, clean)
            if user is None:
                raise
            return user
        db.refresh(user)
    return user


def _find(db: Session, clean: str) -> User | None:
    """Look up an account by its lowercased email. The exact match uses the email index; the lower() match only
    runs for older accounts saved with capital letters."""
    user = db.query(User).filter(User.email == clean).first()
    if user is None:
        user = db.query(User).filter(func.lower(User.email) == clean).first()
    return user


@router.post("/usage", dependencies=[Depends(_require_token)])
def work_usage(body: WorkUsage, db: Session = Depends(get_db)) -> dict:
    from app.services.complimentary import apply as apply_complimentary
    from app.services.plans import CREDITS_PER_DOLLAR
    from app.services.usage_limits import record, status

    user = _account(db, body.email)
    apply_complimentary(db, user)
    credits = round(body.cost_usd * CREDITS_PER_DOLLAR)
    record(db, user, credits, kind="work_usage", idempotency_key=f"work:{body.idempotency_key}",
           meta={k: v for k, v in body.meta.items() if isinstance(v, (str, int, float, bool))})
    return {"usage": status(db, user)}


# ---- Tool servers for Saker Work -------------------------------------------------------------
# People connect MCP tool servers once, in Saker Code. Saker Work uses them through these two
# endpoints, so keys and sign-in tokens never leave Saker Code. Read-only tools run directly;
# anything else needs allow_write, which Work sends only after the person approved the exact call.


def _mcp_user(db: Session, email: str) -> User | None:
    from app.services.mcp_policy import plan_allows_mcp

    user = db.query(User).filter(func.lower(User.email) == email.strip().lower()).first()
    if user is None or not user.email_verified or not plan_allows_mcp(user):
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


# ---------------------------------------------------------------- plans bought from inside Saker Work
# One product: someone choosing a plan in Saker Work stays in Saker Work. Work asks here for the payment link
# (Paddle's own form on the Saker checkout page, which returns them to Work), or switches an existing plan.

class WorkCheckout(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    plan: str = Field(min_length=2, max_length=20)
    interval: str = Field(default="month", pattern="^(month|year)$")
    return_url: str = Field(default="", max_length=500)


def _billing_problem(exc: Exception) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


@router.post("/billing/checkout", dependencies=[Depends(_require_token)])
def work_checkout(body: WorkCheckout, db: Session = Depends(get_db)) -> dict:
    from urllib.parse import quote, urlparse

    from app.services import payments

    if not payments.configured():
        raise HTTPException(status_code=503, detail="Checkout isn't available yet. Contact support to upgrade.")
    user = _account(db, body.email)
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    try:
        if sub and sub.provider == "paddle" and sub.provider_subscription_id and sub.status not in {"cancelled", "paused"}:
            return {**payments.change_plan(db, user, body.plan.lower(), body.interval), "switched": True}
        out = payments.create_checkout(db, user, body.plan.lower(), body.interval)
    except payments.BillingError as exc:
        raise _billing_problem(exc) from exc
    url = out["checkout_url"]
    # Only ever back to Saker Work itself (no open redirects).
    work = urlparse(get_settings().saker_work_url or "")
    target = urlparse(body.return_url)
    back = body.return_url if target.scheme == "https" and work.netloc and target.netloc == work.netloc else ""
    extra = f"&plan={quote(body.plan.lower())}&interval={body.interval}" + (f"&return={quote(back, safe='')}" if back else "")
    return {"checkout_url": url + ("&" if "?" in url else "?") + extra.lstrip("&"), "switched": False}


class WorkBilling(BaseModel):
    email: str = Field(min_length=3, max_length=320)


@router.post("/billing/portal", dependencies=[Depends(_require_token)])
def work_portal(body: WorkBilling, db: Session = Depends(get_db)) -> dict:
    from app.services import payments

    try:
        return {"url": payments.portal_url(db, _account(db, body.email))}
    except payments.BillingError as exc:
        raise _billing_problem(exc) from exc


class WorkExtraUsage(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    usd: int
    return_url: str = Field(default="", max_length=500)


@router.post("/billing/extra-usage", dependencies=[Depends(_require_token)])
def work_extra_usage(body: WorkExtraUsage, db: Session = Depends(get_db)) -> dict:
    from urllib.parse import quote, urlparse

    from app.services import payments

    if not payments.configured():
        raise HTTPException(status_code=503, detail="Payments aren't set up yet.")
    try:
        out = payments.buy_extra_usage(db, _account(db, body.email), body.usd)
    except payments.BillingError as exc:
        raise _billing_problem(exc) from exc
    work = urlparse(get_settings().saker_work_url or "")
    target = urlparse(body.return_url)
    back = body.return_url if target.scheme == "https" and work.netloc and target.netloc == work.netloc else ""
    url = out["checkout_url"]
    if back:
        url += ("&" if "?" in url else "?") + f"return={quote(back, safe='')}"
    return {"checkout_url": url, "credits": out["credits"]}


# ---- Saker Connect for Saker Work ------------------------------------------------------------
# A folder someone connected with Saker Connect is theirs in both products: Work's agent can list, read and search
# it, and (after the person's OK, which Work asks for) write files and run commands there. Only folders owned by the
# account with this verified email, and only these operations.

COMPUTER_OPS = {"tree", "read", "search", "write", "mkdir", "exec"}


def _verified(db: Session, email: str) -> User:
    user = db.query(User).filter(func.lower(User.email) == email.strip().lower()).first()
    if user is None or not user.email_verified:
        raise HTTPException(status_code=404, detail="No connected computer for this account.")
    return user


@router.get("/computer/folders", dependencies=[Depends(_require_token)])
def computer_folders(email: str = Query(min_length=3, max_length=320), db: Session = Depends(get_db)) -> dict:
    """The folders this person connected with Saker Connect, and whether each computer is online now."""
    from app.models import Project
    from app.services import bridge

    try:
        user = _verified(db, email)
    except HTTPException:
        return {"folders": []}
    rows = (db.query(Project).filter(Project.owner_id == user.id, Project.local_path.isnot(None))
            .order_by(Project.created_at.desc()).limit(20).all())
    return {"folders": [{"id": str(p.id), "name": p.name, "path": p.local_path, "online": bool(bridge.online_info(p.id))}
                        for p in rows]}


class ComputerCall(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    folder_id: str = Field(min_length=8, max_length=64)
    op: str = Field(min_length=3, max_length=16)
    args: dict[str, Any] = Field(default_factory=dict)


@router.post("/computer/call", dependencies=[Depends(_require_token)])
def computer_call(body: ComputerCall, db: Session = Depends(get_db)) -> dict:
    """Do one operation in a connected folder for Saker Work."""
    import uuid

    from app.models import Project
    from app.services import bridge

    if body.op not in COMPUTER_OPS:
        raise HTTPException(status_code=422, detail="That isn't something Saker can do on your computer.")
    user = _verified(db, body.email)
    try:
        folder_id = uuid.UUID(body.folder_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="That folder isn't connected.") from exc
    project = db.get(Project, folder_id)
    if project is None or project.owner_id != user.id or not project.local_path:
        raise HTTPException(status_code=404, detail="That folder isn't connected.")
    args = dict(body.args)
    timeout = bridge.DEFAULT_TIMEOUT
    if body.op == "exec":
        args = {"command": str(args.get("command") or "")[:8000], "timeout": min(int(args.get("timeout") or 240), 280)}
        timeout = bridge.EXEC_TIMEOUT
    return {"result": bridge.call(folder_id, body.op, args, timeout=timeout)}
