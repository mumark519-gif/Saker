"""Usage limits like Claude's and ChatGPT's: a 5-hour session limit and a weekly limit.

One pool covers Saker Code and Saker Work. Usage is counted in credits (1 credit = $0.0001 of the model's list
price), recorded as CreditTransaction rows:

- ``usage`` (Saker Code) and ``work_usage`` (Saker Work, reported by Work's server): negative amounts.
- ``session_start``: an amount-0 marker written by the first usage after the last session ended. A session
  lasts 5 hours from that moment, like Claude's.
- The week runs in 7-day windows from the wallet's ``period_start``.

The wallet balance holds extra credits (a top-up or a goodwill grant). They are spent only once a limit is
reached, so people never lose them to ordinary use. Requests on the person's own API key are recorded with
amount 0 and never count.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import CreditTransaction, CreditWallet, User

SESSION = timedelta(hours=5)
WEEK = timedelta(days=7)
USAGE_KINDS = ("usage", "work_usage")
WARN_AT = 0.8  # "You're close to your limit" from here on


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _utc(value: datetime | None) -> datetime | None:
    return value if value is None or value.tzinfo else value.replace(tzinfo=timezone.utc)


def _wallet(db: Session, user: User) -> CreditWallet:
    from app.services.credits import ensure_wallet

    return ensure_wallet(db, user)


def _session_start(db: Session, user: User, now: datetime) -> datetime | None:
    row = (db.query(CreditTransaction.created_at)
           .filter(CreditTransaction.user_id == user.id, CreditTransaction.kind == "session_start")
           .order_by(CreditTransaction.created_at.desc()).first())
    start = _utc(row[0]) if row else None
    return start if start is not None and now < start + SESSION else None


def _week(wallet: CreditWallet, now: datetime) -> tuple[datetime, datetime]:
    anchor = _utc(wallet.period_start) or now
    if anchor > now:
        anchor = now
    start = anchor + WEEK * ((now - anchor) // WEEK)
    return start, start + WEEK


def _used(db: Session, user: User, since: datetime) -> int:
    total = (db.query(func.coalesce(func.sum(CreditTransaction.amount), 0))
             .filter(CreditTransaction.user_id == user.id, CreditTransaction.kind.in_(USAGE_KINDS),
                     CreditTransaction.amount < 0, CreditTransaction.created_at >= since)
             .scalar())
    return -int(total or 0)


def _when(moment: datetime, now: datetime) -> str:
    """'at 3:40 PM UTC' today, or 'on Monday at 9:00 AM UTC'. The apps show it in the person's own time."""
    clock = f"{moment:%I:%M %p}".lstrip("0")
    if moment.date() == now.date():
        return f"at {clock} UTC"
    return f"on {moment:%A} at {clock} UTC"


def status(db: Session, user: User) -> dict:
    """Where the person stands: each limit's use, percent and reset time, plus whether they can go on."""
    from app.services.plans import PLAN_CATALOG, usage_limits_for

    now = _now()
    wallet = _wallet(db, user)
    session_limit, weekly_limit = usage_limits_for(user.plan)
    session_start = _session_start(db, user, now)
    session_used = _used(db, user, session_start) if session_start else 0
    week_start, week_end = _week(wallet, now)
    weekly_used = _used(db, user, week_start)
    extra = max(0, int(wallet.balance or 0))

    def window(used: int, limit: int, resets: datetime | None) -> dict:
        percent = min(100, round(used * 100 / limit)) if limit else 100
        return {"used": used, "limit": limit, "percent": percent,
                "resets_at": resets.isoformat() if resets else None}

    session = window(session_used, session_limit, session_start + SESSION if session_start else None)
    weekly = window(weekly_used, weekly_limit, week_end)
    blocked = None
    if weekly_used >= weekly_limit:
        blocked = "weekly"
    elif session_used >= session_limit:
        blocked = "session"
    message = None
    if blocked:
        resets = week_end if blocked == "weekly" else session_start + SESSION
        what = "weekly limit" if blocked == "weekly" else "5-hour limit"
        message = (f"You've reached your {what}. It resets {_when(resets, now)}."
                   + (" Your extra credits are being used." if extra else
                      " To keep going now, upgrade your plan or use your own API key in Settings."))
    elif max(session["percent"], weekly["percent"]) >= WARN_AT * 100:
        nearer = "weekly" if weekly["percent"] >= session["percent"] else "5-hour"
        message = f"You've used {max(session['percent'], weekly['percent'])}% of your {nearer} limit."
    return {
        "plan": user.plan.value,
        "plan_name": (PLAN_CATALOG.get(user.plan.value) or {}).get("name", user.plan.value.title()),
        "session": session,
        "weekly": weekly,
        "extra_credits": extra,
        "blocked": blocked if not extra else None,
        "limited": blocked,
        "message": message,
    }


def check(db: Session, user: User) -> dict:
    """Raise PermissionError with a plain message when the person can't start more work right now."""
    current = status(db, user)
    if current["blocked"]:
        raise PermissionError(current["message"])
    return current


def record(db: Session, user: User, credits: int, *, kind: str, idempotency_key: str,
           meta: dict | None = None, own_key: bool = False, extra_only: bool = False) -> CreditTransaction:
    """Count usage that already happened. A request already underway always finishes and is counted, even if
    it goes past a limit; the next one waits (check()). Idempotent per key."""
    existing = db.query(CreditTransaction).filter(CreditTransaction.idempotency_key == idempotency_key).first()
    if existing:
        return existing
    wallet = _wallet(db, user)  # first: a new wallet starts the week, and this use belongs to it
    now = _now()
    if extra_only and not own_key:
        # Models that run on extra usage only (like Claude's top tier): paid from extra credits, not plan limits.
        paid = min(max(0, int(wallet.balance or 0)), max(0, int(credits)))
        wallet.balance -= paid
        row = CreditTransaction(user_id=user.id, kind=kind, amount=0, balance_after=wallet.balance,
                                idempotency_key=idempotency_key, created_at=now,
                                meta={**(meta or {}), "extra": paid, "extra_only": True})
        db.add(row)
        db.commit()
        return row
    amount = 0 if own_key else -max(0, int(credits))
    if amount and _session_start(db, user, now) is None:
        db.add(CreditTransaction(user_id=user.id, kind="session_start", amount=0, balance_after=wallet.balance,
                                 idempotency_key=f"session:{user.id}:{now.isoformat()}", meta={}, created_at=now))
        db.flush()
    paid_from_extra = 0
    if amount:
        current = status(db, user)
        if current["limited"] and wallet.balance > 0:
            paid_from_extra = min(wallet.balance, -amount)
            wallet.balance -= paid_from_extra
    row = CreditTransaction(user_id=user.id, kind=kind, amount=amount, balance_after=wallet.balance,
                            idempotency_key=idempotency_key, created_at=now,
                            meta={**(meta or {}), **({"own_key": True} if own_key else {}),
                                  **({"extra": paid_from_extra} if paid_from_extra else {})})
    db.add(row)
    db.commit()
    return row
