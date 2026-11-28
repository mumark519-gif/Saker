from __future__ import annotations

import csv
import io
import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import AuditLog, Organization, OrganizationMember, PlanTier, User

router = APIRouter(prefix="/api/organizations", tags=["organizations"])


class CreateOrganization(BaseModel):
    name: str = Field(min_length=2, max_length=200)


class AddMember(BaseModel):
    email: str = Field(max_length=320)
    role: str = "member"


class OrganizationSettings(BaseModel):
    seat_limit: int = Field(default=5, ge=1, le=10000)
    pooled_credit_limit: int = Field(default=0, ge=0)
    require_sso: bool = False
    allowed_domains: list[str] = Field(default_factory=list)


def _membership(db: Session, organization_id: uuid.UUID, user: User, roles: set[str] | None = None):
    row = (
        db.query(OrganizationMember)
        .filter(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.user_id == user.id,
            OrganizationMember.status == "active",
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=403, detail="Organization membership required")
    if roles is not None and row.role not in roles:
        raise HTTPException(status_code=403, detail="Administrator role required")
    return row


@router.post("")
def create(body: CreateOrganization, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    org = Organization(name=body.name, owner_id=user.id, plan=PlanTier.team)
    db.add(org)
    db.flush()
    db.add(OrganizationMember(organization_id=org.id, user_id=user.id, role="owner", status="active"))
    db.commit()
    db.refresh(org)
    return {"id": str(org.id), "name": org.name, "role": "owner", "seat_limit": org.seat_limit}


@router.get("")
def list_organizations(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    memberships = db.query(OrganizationMember).filter(OrganizationMember.user_id == user.id).all()
    ids = [m.organization_id for m in memberships]
    orgs = db.query(Organization).filter(Organization.id.in_(ids)).all() if ids else []
    roles = {m.organization_id: m.role for m in memberships}
    return {
        "organizations": [
            {"id": str(o.id), "name": o.name, "role": roles.get(o.id), "seat_limit": o.seat_limit}
            for o in orgs
        ]
    }


@router.post("/{organization_id}/members")
def add_member(
    organization_id: uuid.UUID,
    body: AddMember,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    _membership(db, organization_id, user, {"owner", "admin"})
    org = db.get(Organization, organization_id)
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    count = db.query(OrganizationMember).filter(
        OrganizationMember.organization_id == organization_id,
        OrganizationMember.status == "active",
    ).count()
    if count >= org.seat_limit:
        raise HTTPException(status_code=403, detail="Organization seat limit reached")
    member = db.query(User).filter(User.email == body.email.lower().strip()).first()
    if not member:
        raise HTTPException(status_code=404, detail="Invite target must have a Kernel account")
    existing = (
        db.query(OrganizationMember)
        .filter(OrganizationMember.organization_id == organization_id, OrganizationMember.user_id == member.id)
        .first()
    )
    if existing:
        if existing.status == "active":
            return {"ok": True, "member": member.email, "role": existing.role}
        existing.status = "active"
        existing.role = body.role
    else:
        db.add(OrganizationMember(
            organization_id=organization_id,
            user_id=member.id,
            role=body.role if body.role in {"member", "admin"} else "member",
            status="active",
        ))
    db.commit()
    return {"ok": True, "member": member.email, "role": body.role}


@router.get("/{organization_id}/members")
def list_members(
    organization_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    _membership(db, organization_id, user)
    rows = db.query(OrganizationMember).filter(OrganizationMember.organization_id == organization_id).all()
    users = {u.id: u for u in db.query(User).filter(User.id.in_([r.user_id for r in rows])).all()}
    return {
        "members": [
            {"email": users[r.user_id].email if r.user_id in users else "", "role": r.role, "status": r.status}
            for r in rows
        ]
    }


@router.put("/{organization_id}/settings")
def update_settings(
    organization_id: uuid.UUID,
    body: OrganizationSettings,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    _membership(db, organization_id, user, {"owner", "admin"})
    org = db.get(Organization, organization_id)
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    org.seat_limit = body.seat_limit
    org.pooled_credit_limit = body.pooled_credit_limit
    org.settings = {
        "require_sso": body.require_sso,
        "allowed_domains": [d.lower().strip() for d in body.allowed_domains if d.strip()],
    }
    db.commit()
    return {"ok": True, "seat_limit": org.seat_limit, "pooled_credit_limit": org.pooled_credit_limit, "settings": org.settings}


@router.get("/{organization_id}/audit.csv")
def audit_export(
    organization_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> StreamingResponse:
    _membership(db, organization_id, user, {"owner", "admin"})
    rows = (
        db.query(AuditLog)
        .filter(AuditLog.user_id.in_(db.query(OrganizationMember.user_id).filter(
            OrganizationMember.organization_id == organization_id
        )))
        .order_by(AuditLog.created_at.desc())
        .limit(10000)
        .all()
    )
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "user_id", "action", "resource", "ip", "created_at", "meta"])
    for row in rows:
        writer.writerow([
            str(row.id),
            str(row.user_id) if row.user_id else "",
            row.action,
            row.resource,
            row.ip or "",
            row.created_at.isoformat() if row.created_at else "",
            row.meta,
        ])
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="kernel-audit-{organization_id}.csv"'},
    )
