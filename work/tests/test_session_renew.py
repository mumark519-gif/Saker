from fastapi.testclient import TestClient

from app.core.settings import settings
from app.database import SessionLocal
from app.main import app
from app.models import AuthSession
from app.services import auth_service


def _signed_in(username: str) -> str:
    with SessionLocal() as db:
        return auth_service.issue_session(db, username, user_agent="pytest")["access_token"]


def test_sign_in_lasts_thirty_days():
    assert settings.access_token_expire_minutes == 60 * 24 * 30


def test_renew_swaps_the_session_and_revokes_the_old_one():
    client = TestClient(app)
    old = _signed_in("renew-user")
    res = client.post("/api/session/renew", headers={"Authorization": f"Bearer {old}"})
    assert res.status_code == 200, res.text
    new = res.json()["access_token"]
    assert new and new != old
    # The new sign-in works; the old one no longer does.
    assert client.get("/api/profile", headers={"Authorization": f"Bearer {new}"}).status_code == 200
    assert client.get("/api/profile", headers={"Authorization": f"Bearer {old}"}).status_code == 401
    with SessionLocal() as db:
        rows = db.query(AuthSession).filter(AuthSession.username == "renew-user").all()
        assert sum(1 for r in rows if not r.revoked) == 1


def test_renew_needs_a_valid_sign_in():
    client = TestClient(app)
    assert client.post("/api/session/renew", headers={"Authorization": "Bearer nonsense"}).status_code == 401
