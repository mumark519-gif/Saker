from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api import admin as admin_api
from app.services import security_service


class _TokenQuery:
    def __init__(self, row):
        self.row = row

    def filter(self, *_conditions):
        return self

    def first(self):
        return self.row


class _TokenDB:
    def __init__(self, row):
        self.row = row
        self.commits = 0

    def query(self, _model):
        return _TokenQuery(self.row)

    def commit(self):
        self.commits += 1


def test_consume_token_accepts_unexpired_naive_utc_database_datetime():
    row = SimpleNamespace(
        expires_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=5),
        used=0,
    )
    db = _TokenDB(row)

    consumed = security_service.consume_token(db, "valid-token", "password_reset")

    assert consumed is row
    assert row.used == 1
    assert db.commits == 1


def test_consume_token_rejects_expired_naive_utc_database_datetime():
    row = SimpleNamespace(
        expires_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1),
        used=0,
    )
    db = _TokenDB(row)

    assert security_service.consume_token(db, "expired-token", "password_reset") is None
    assert row.used == 0
    assert db.commits == 0


def test_personal_workspace_admin_is_not_a_platform_admin(monkeypatch):
    # This represents the role every personal-workspace owner receives. The
    # former implementation queried it and accidentally granted global access.
    personal_admin_db = SimpleNamespace(
        query=lambda _model: SimpleNamespace(
            filter_by=lambda **_kwargs: SimpleNamespace(
                first=lambda: SimpleNamespace(role="admin")
            )
        )
    )
    monkeypatch.setattr(
        admin_api,
        "settings",
        SimpleNamespace(platform_admin_users=()),
    )

    with pytest.raises(HTTPException) as exc_info:
        admin_api.admin_user(personal_admin_db, "workspace-owner")

    assert exc_info.value.status_code == 403


def test_explicitly_allowlisted_user_is_a_platform_admin(monkeypatch):
    monkeypatch.setattr(
        admin_api,
        "settings",
        SimpleNamespace(platform_admin_users=("platform-root",)),
    )

    assert admin_api.admin_user(object(), "platform-root") == "platform-root"
    with pytest.raises(HTTPException) as exc_info:
        admin_api.admin_user(object(), "another-user")
    assert exc_info.value.status_code == 403


@pytest.mark.parametrize("prefix", ["", "/api/v1"])
def test_platform_admin_routes_deny_personal_workspace_owner(client, monkeypatch, prefix):
    from test_finance_api import _auth

    _, headers = _auth(client)
    workspace = client.get("/commercial/organization", headers=headers)
    assert workspace.status_code == 200
    monkeypatch.setattr(admin_api, "settings", SimpleNamespace(platform_admin_users=()))
    for route in ("runtime", "overview", "users", "tasks", "audit"):
        response = client.get(f"{prefix}/admin/{route}", headers=headers)
        assert response.status_code == 403, (route, response.status_code)
        assert response.json()["detail"] == "Platform administrator permission required"
