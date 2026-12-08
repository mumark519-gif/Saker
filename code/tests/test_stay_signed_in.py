from datetime import datetime, timedelta, timezone

import app.db as db_mod
from app.models import SessionToken


def test_sign_in_moves_forward_while_used(auth_client):
    # Pretend the sign-in was made 10 days ago.
    with db_mod.SessionLocal() as db:
        row = db.query(SessionToken).order_by(SessionToken.created_at.desc()).first()
        row.expires_at = datetime.now(timezone.utc) + timedelta(days=20)
        db.commit()
        row_id = row.id

    res = auth_client.get("/api/auth/me")
    assert res.status_code == 200, res.text
    assert "saker_session=" in res.headers.get("set-cookie", "")
    with db_mod.SessionLocal() as db:
        expires = db.get(SessionToken, row_id).expires_at.replace(tzinfo=timezone.utc)
    assert expires > datetime.now(timezone.utc) + timedelta(days=29)


def test_fresh_sign_in_is_not_rewritten_every_request(auth_client):
    res = auth_client.get("/api/auth/me")
    assert res.status_code == 200
    assert "saker_session=" not in res.headers.get("set-cookie", "")
