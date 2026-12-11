"""Security Center for teams, like Claude Enterprise's: an IP allowlist, a switch to keep Saker off phones, and a switch
to turn off public share links. A member's rules come from every team they're active in (the strictest applies).

The IP Saker sees: behind a proxy (Railway, Caddy) set TRUSTED_PROXY_HOPS to the number of proxies in front of Saker;
the address the outermost trusted proxy added is used, never one a client could write. Saving an allowlist that
doesn't include the admin's own address is refused, so nobody locks themselves out.
"""
from __future__ import annotations

import ipaddress
import re
from typing import Any

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Organization, OrganizationMember, User

MOBILE = re.compile(r"Android|iPhone|iPad|iPod|Mobile", re.I)
MAX_RANGES = 100


def client_ip(request: Request) -> str:
    hops = int(getattr(get_settings(), "trusted_proxy_hops", 0) or 0)
    if hops > 0:
        chain = [p.strip() for p in (request.headers.get("x-forwarded-for") or "").split(",") if p.strip()]
        if len(chain) >= hops:
            return chain[-hops]
    return request.client.host if request.client else ""


def parse_ranges(values: list[str]) -> list[str]:
    out = []
    for raw in values[:MAX_RANGES]:
        raw = raw.strip()
        if not raw:
            continue
        try:
            out.append(str(ipaddress.ip_network(raw, strict=False)))
        except ValueError as exc:
            raise HTTPException(422, f"\"{raw}\" isn't an IP address or range (like 203.0.113.0/24).") from exc
    return out


def allowed(ip: str, ranges: list[str]) -> bool:
    if not ranges:
        return True
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(address in ipaddress.ip_network(r, strict=False) for r in ranges)


def policy(db: Session, user: User) -> dict[str, Any]:
    """The strictest rules across the teams this person is an active member of."""
    orgs = (db.query(Organization).join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
            .filter(OrganizationMember.user_id == user.id, OrganizationMember.status == "active").all())
    rules: dict[str, Any] = {"ip_allowlists": [], "block_mobile": False, "disable_sharing": False}
    for org in orgs:
        s = org.settings or {}
        if s.get("ip_allowlist"):
            rules["ip_allowlists"].append(list(s["ip_allowlist"]))
        rules["block_mobile"] = rules["block_mobile"] or bool(s.get("block_mobile"))
        rules["disable_sharing"] = rules["disable_sharing"] or bool(s.get("disable_sharing"))
    return rules


def enforce(db: Session, user: User, request: Request) -> None:
    """Called on every signed-in request. Fast path: no teams, nothing to check."""
    rules = policy(db, user)
    if rules["ip_allowlists"]:
        ip = client_ip(request)
        if not all(allowed(ip, ranges) for ranges in rules["ip_allowlists"]):
            raise HTTPException(403, "Your team only allows Saker from its own network. Connect to it (or its VPN) and try again.")
    if rules["block_mobile"] and MOBILE.search(request.headers.get("user-agent") or ""):
        raise HTTPException(403, "Your team doesn't allow Saker on phones. Open it on a computer.")


def sharing_allowed(db: Session, user: User) -> bool:
    return not policy(db, user)["disable_sharing"]
