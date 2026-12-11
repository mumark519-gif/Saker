"""Security Center: IP allowlist, phones off, share links off, security activity; invitations must be accepted."""
import uuid

import pytest
from app.main import app
from app.services import org_security
from fastapi.testclient import TestClient

client = TestClient(app)


def _login(email: str) -> dict[str, str]:
    client.post("/api/auth/register", json={"email": email, "password": "Password123!", "name": "Sec User"})
    login = client.post("/api/auth/login", json={"email": email, "password": "Password123!"})
    return {"X-CSRF-Token": login.headers.get("X-CSRF-Token") or client.cookies.get("csrf_token") or ""}


@pytest.fixture(autouse=True)
def behind_a_proxy(monkeypatch):
    real = org_security.get_settings()
    monkeypatch.setattr(org_security, "get_settings", lambda: type("S", (), {"trusted_proxy_hops": 1, **{
        k: getattr(real, k) for k in ("saker_internal_token",)}})())


def _from(ip: str, headers: dict, **extra) -> dict:
    return {**headers, "X-Forwarded-For": f"6.6.6.6, {ip}", **extra}


def test_invitations_must_be_accepted_so_nobody_can_lock_you_out():
    victim_email, attacker_email = f"v-{uuid.uuid4().hex[:6]}@example.com", f"a-{uuid.uuid4().hex[:6]}@example.com"
    _login(victim_email)
    attacker = _login(attacker_email)
    org = client.post("/api/organizations", json={"name": "Evil"}, headers=attacker).json()
    added = client.post(f"/api/organizations/{org['id']}/members", json={"email": victim_email, "role": "member"}, headers=attacker)
    assert added.json()["status"] == "invited"
    # The attacker's allowlist only holds their own address...
    put = client.put(f"/api/organizations/{org['id']}/settings", json={"ip_allowlist": ["198.51.100.7"], "block_mobile": True},
                     headers=_from("198.51.100.7", attacker))
    assert put.status_code == 200, put.text
    # ...but it doesn't touch someone who never accepted.
    victim = _login(victim_email)
    assert client.get("/api/projects", headers=_from("203.0.113.9", victim, **{"User-Agent": "Mozilla/5.0 (iPhone)"})).status_code == 200
    invites = client.get("/api/organizations", headers=victim).json()["organizations"]
    assert [o["status"] for o in invites if o["id"] == org["id"]] == ["invited"]
    assert client.post(f"/api/organizations/{org['id']}/decline", headers=victim).json() == {"ok": True}
    assert all(o["id"] != org["id"] for o in client.get("/api/organizations", headers=victim).json()["organizations"])


def test_allowlist_phones_and_sharing_for_people_who_joined():
    admin_email, member_email = f"ad-{uuid.uuid4().hex[:6]}@example.com", f"m-{uuid.uuid4().hex[:6]}@example.com"
    _login(member_email)
    admin = _login(admin_email)
    org = client.post("/api/organizations", json={"name": "Acme"}, headers=admin).json()
    client.post(f"/api/organizations/{org['id']}/members", json={"email": member_email, "role": "member"}, headers=admin)

    # Saving a list without your own address is refused (no lockouts); bad ranges are refused.
    office = "203.0.113.0/24"
    lock = client.put(f"/api/organizations/{org['id']}/settings", json={"ip_allowlist": [office]}, headers=_from("192.0.2.1", admin))
    assert lock.status_code == 409 and "192.0.2.1" in lock.json()["detail"]
    assert client.put(f"/api/organizations/{org['id']}/settings", json={"ip_allowlist": ["not-an-ip"]},
                      headers=_from("203.0.113.5", admin)).status_code == 422
    ok = client.put(f"/api/organizations/{org['id']}/settings",
                    json={"ip_allowlist": [office], "block_mobile": True, "disable_sharing": True}, headers=_from("203.0.113.5", admin))
    assert ok.status_code == 200, ok.text and ok.json()["settings"]["ip_allowlist"] == [office]

    center = client.get(f"/api/organizations/{org['id']}/security", headers=_from("203.0.113.5", admin)).json()
    assert center["your_ip"] == "203.0.113.5" and center["settings"]["block_mobile"] is True
    assert center["members"] == {"active": 1, "total": 2, "admins": 1}
    assert any(e["action"] == "org.security_updated" for e in center["events"])

    member = _login(member_email)
    assert client.post(f"/api/organizations/{org['id']}/accept", headers=_from("203.0.113.8", member)).json() == {"ok": True}
    assert client.get("/api/projects", headers=_from("203.0.113.8", member)).status_code == 200
    away = client.get("/api/projects", headers=_from("192.0.2.50", member))
    assert away.status_code == 403 and "own network" in away.json()["detail"]
    phone = client.get("/api/projects", headers=_from("203.0.113.8", member, **{"User-Agent": "Mozilla/5.0 (Linux; Android 14) Mobile"}))
    assert phone.status_code == 403 and "phones" in phone.json()["detail"]
    from app.db import SessionLocal
    from app.models import AgentSurface, Conversation, User

    with SessionLocal() as db:
        me = db.query(User).filter(User.email == member_email).one()
        conv = Conversation(user_id=me.id, surface=AgentSurface.ide, title="Plans")
        db.add(conv)
        db.commit()
        conv_id = conv.id
    share = client.post(f"/api/ai/conversations/{conv_id}/share", headers=_from("203.0.113.8", member))
    assert share.status_code == 403 and "share links" in share.json()["detail"]
