from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.database import SessionLocal
from app.models import User


client = TestClient(app)


def test_register_without_email_stores_sql_null_not_string_none():
    first = client.post("/register", json={"username": "noemail_one", "password": "FalconSmoke-9xQ2!"})
    assert first.status_code == 200, first.text
    second = client.post("/register", json={"username": "noemail_two", "password": "FalconSmoke-9xQ2!"})
    assert second.status_code == 200, second.text

    db = SessionLocal()
    try:
        rows = db.query(User).filter(User.username.in_(["noemail_one", "noemail_two"])).all()
        assert len(rows) == 2
        assert all(row.email is None for row in rows)
    finally:
        db.close()
