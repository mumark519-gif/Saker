from __future__ import annotations

import csv
import io
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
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
    ip_allowlist: list[str] = Field(default_factory=list, max_length=100)
    block_mobile: bool = False
    disable_sharing: bool = False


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
    states = {m.organization_id: m.status for m in memberships}
    return {
        "organizations": [
            {"id": str(o.id), "name": o.name, "role": roles.get(o.id), "seat_limit": o.seat_limit,
             "status": states.get(o.id, "active")}
            for o in orgs if states.get(o.id) in {"active", "invited"}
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
        raise HTTPException(status_code=404, detail="Invite target must have a Saker account")
    existing = (
        db.query(OrganizationMember)
        .filter(OrganizationMember.organization_id == organization_id, OrganizationMember.user_id == member.id)
        .first()
    )
    role = body.role if body.role in {"member", "admin"} else "member"
    # An invitation the person accepts: a team's rules (IP allowlist, phones off) only apply to people who joined.
    if existing:
        if existing.status in {"active", "invited"}:
            return {"ok": True, "member": member.email, "role": existing.role, "status": existing.status}
        existing.status, existing.role = "invited", role
    else:
        db.add(OrganizationMember(organization_id=organization_id, user_id=member.id, role=role, status="invited"))
    from app.services.audit import audit

    audit(db, action="org.member_invited", user_id=user.id, resource=str(organization_id), meta={"member": member.email})
    db.commit()
    return {"ok": True, "member": member.email, "role": role, "status": "invited"}


@router.post("/{organization_id}/accept")
def accept_invite(organization_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    row = (db.query(OrganizationMember)
           .filter(OrganizationMember.organization_id == organization_id, OrganizationMember.user_id == user.id).first())
    if row is None or row.status != "invited":
        raise HTTPException(status_code=404, detail="There's no invitation to accept.")
    org = db.get(Organization, organization_id)
    active = db.query(OrganizationMember).filter(OrganizationMember.organization_id == organization_id,
                                                 OrganizationMember.status == "active").count()
    if org is None or active >= org.seat_limit:
        raise HTTPException(status_code=403, detail="This team has no free seats. Ask its admin.")
    row.status = "active"
    from app.services.audit import audit

    audit(db, action="org.member_joined", user_id=user.id, resource=str(organization_id))
    db.commit()
    return {"ok": True}


@router.post("/{organization_id}/decline")
def decline_invite(organization_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    row = (db.query(OrganizationMember)
           .filter(OrganizationMember.organization_id == organization_id, OrganizationMember.user_id == user.id).first())
    if row is not None and row.status == "invited":
        db.delete(row)
        db.commit()
    return {"ok": True}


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
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    _membership(db, organization_id, user, {"owner", "admin"})
    org = db.get(Organization, organization_id)
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    from app.services import org_security
    from app.services.audit import audit

    ranges = org_security.parse_ranges(body.ip_allowlist)
    mine = org_security.client_ip(request)
    if ranges and not org_security.allowed(mine, ranges):
        raise HTTPException(status_code=409, detail=f"Add your own address ({mine or 'unknown'}) to the list first, so you don't lock yourself out.")
    org.seat_limit = body.seat_limit
    org.pooled_credit_limit = body.pooled_credit_limit
    org.settings = {
        **(org.settings or {}),
        "require_sso": body.require_sso,
        "allowed_domains": [d.lower().strip() for d in body.allowed_domains if d.strip()],
        "ip_allowlist": ranges,
        "block_mobile": body.block_mobile,
        "disable_sharing": body.disable_sharing,
    }
    audit(db, action="org.security_updated", user_id=user.id, resource=str(org.id), ip=mine or None,
          meta={"ip_ranges": len(ranges), "block_mobile": body.block_mobile, "disable_sharing": body.disable_sharing,
                "require_sso": body.require_sso})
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
        headers={"Content-Disposition": f'attachment; filename="saker-audit-{organization_id}.csv"'},
    )


SECURITY_ACTIONS = ("auth.", "org.", "scim.", "billing.", "github.", "provider_key.")


@router.get("/{organization_id}/security")
def security_center(
    organization_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Security Center: the team's rules, the address Saker sees for you, members, and recent security activity."""
    from sqlalchemy import or_

    from app.services import org_security

    _membership(db, organization_id, user, {"owner", "admin"})
    org = db.get(Organization, organization_id)
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    member_ids = db.query(OrganizationMember.user_id).filter(OrganizationMember.organization_id == organization_id)
    members = db.query(OrganizationMember).filter(OrganizationMember.organization_id == organization_id).all()
    emails = {u.id: u.email for u in db.query(User).filter(User.id.in_(member_ids)).all()}
    rows = (db.query(AuditLog).filter(AuditLog.user_id.in_(member_ids),
                                      or_(*[AuditLog.action.startswith(p) for p in SECURITY_ACTIONS]))
            .order_by(AuditLog.created_at.desc()).limit(50).all())
    s = org.settings or {}
    return {
        "settings": {"require_sso": bool(s.get("require_sso")), "allowed_domains": s.get("allowed_domains") or [],
                     "ip_allowlist": s.get("ip_allowlist") or [], "block_mobile": bool(s.get("block_mobile")),
                     "disable_sharing": bool(s.get("disable_sharing"))},
        "your_ip": org_security.client_ip(request),
        "members": {"active": sum(1 for m in members if m.status == "active"), "total": len(members),
                    "admins": sum(1 for m in members if m.role in {"owner", "admin"})},
        "events": [{"action": r.action, "who": emails.get(r.user_id, ""), "ip": r.ip, "resource": r.resource,
                    "at": r.created_at.isoformat() if r.created_at else None} for r in rows],
    }
