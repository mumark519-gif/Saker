"""Deleting or exporting a Saker account in Saker Work covers Saker Code too."""
from auth_support import _auth

from app.database import SessionLocal
from app.enterprise.billing import shared
from app.models import User


def _verified(username):
    with SessionLocal() as db:
        user = db.query(User).filter_by(username=username).one()
        user.email_verified = 1
        db.commit()
        return user.email


def test_code_side_deleted_first_and_failure_deletes_nothing(client, monkeypatch):
    username, headers = _auth(client)
    email = _verified(username)
    body = {"current_password": "testpassword", "confirmation": username}

    def down(email):
        raise RuntimeError("code api down")

    monkeypatch.setattr(shared, "delete_code_account", down)
    res = client.request("DELETE", "/account", headers=headers, json=body)
    assert res.status_code == 502 and "nothing was deleted" in res.json()["detail"]
    with SessionLocal() as db:
        assert db.query(User).filter_by(username=username).count() == 1

    deleted = []
    monkeypatch.setattr(shared, "delete_code_account", deleted.append)
    assert client.request("DELETE", "/account", headers=headers, json=body).status_code == 200
    assert deleted == [email]
    with SessionLocal() as db:
        assert db.query(User).filter_by(username=username).count() == 0


def test_export_includes_saker_code_data(client, monkeypatch):
    username, headers = _auth(client)
    _verified(username)
    monkeypatch.setattr(shared, "code_account_export", lambda email: {"projects": [{"name": "P"}]})
    res = client.get("/account/data-export", headers=headers)
    assert res.status_code == 200 and res.json()["saker_code"]["projects"][0]["name"] == "P"
