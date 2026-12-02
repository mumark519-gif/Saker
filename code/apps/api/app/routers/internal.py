"""Service-to-service endpoints.

Saker has one plan for both products and Saker Code holds the billing. Saker
Work calls this endpoint to read a person's plan by their verified email. It is
disabled unless SAKER_INTERNAL_TOKEN is set, and the caller must send the same
token.
"""
from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import Subscription, User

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
    user = db.query(User).filter(func.lower(User.email) == email.strip().lower()).first()
    if user is None or not user.email_verified:
        return {"plan": "free", "status": "none"}
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    if sub is not None and sub.status not in ACTIVE:
        return {"plan": "free", "status": sub.status}
    return {"plan": user.plan.value, "status": sub.status if sub else "active"}
