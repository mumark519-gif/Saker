from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

from app.api import auth_security
from app.models import (
    AuditLogRecord,
    AuthSession,
    Chat,
    ConnectorInstallation,
    Conversation,
    DocumentFile,
    Membership,
    Memory,
    Organization,
    Project,
    ProjectMember,
    Subscription,
    User,
)
from app.services import auth_service, security_service
from app.services.password_policy import PasswordPolicyError, validate_password
from app.services.security_service import token_record, totp


def _register_and_login(client, username: str = "secure-user"):
    password = "secure-password-123"
    assert (
        client.post(
            "/register",
            json={
                "username": username,
                "email": f"{username}@example.test",
                "password": password,
            },
        ).status_code
        == 200
    )
    login = client.post("/login", data={"username": username, "password": password})
    assert login.status_code == 200
    return password, login.json()["access_token"]


def test_mfa_login_requires_valid_second_factor_and_challenge_is_one_time(client):
    password, token = _register_and_login(client)
    headers = {"Authorization": f"Bearer {token}"}
    setup = client.post("/account/mfa/setup", headers=headers)
    assert setup.status_code == 200
    secret = setup.json()["secret"]
    enabled = client.post("/account/mfa/enable", headers=headers, json={"code": totp(secret)})
    assert enabled.status_code == 200
    assert len(enabled.json()["recovery_codes"]) == 10

    login = client.post("/login", data={"username": "secure-user", "password": password})
    assert login.status_code == 200
    challenge = login.json()
    assert challenge["mfa_required"] is True
    assert "access_token" not in challenge

    rejected = client.post(
        "/account/mfa/login",
        json={
            "challenge_token": challenge["mfa_challenge"],
            "code": "000000",
        },
    )
    assert rejected.status_code == 400

    completed = client.post(
        "/account/mfa/login",
        json={
            "challenge_token": challenge["mfa_challenge"],
            "code": totp(secret),
        },
    )
    assert completed.status_code == 200
    assert completed.json()["token_type"] == "bearer"
    assert (
        client.get("/profile", headers={"Authorization": f"Bearer {completed.json()['access_token']}"}).status_code
        == 200
    )

    reused = client.post(
        "/account/mfa/login",
        json={
            "challenge_token": challenge["mfa_challenge"],
            "code": totp(secret),
        },
    )
    assert reused.status_code == 400


def test_mfa_recovery_code_is_single_use_and_rotation_invalidates_old_codes(client):
    password, token = _register_and_login(client, "recovery-user")
    headers = {"Authorization": f"Bearer {token}"}
    secret = client.post("/account/mfa/setup", headers=headers).json()["secret"]
    enabled = client.post("/account/mfa/enable", headers=headers, json={"code": totp(secret)}).json()
    old_code = enabled["recovery_codes"][0]
    assert client.get("/account/mfa/status", headers=headers).json() == {
        "enabled": True,
        "recovery_codes_remaining": 10,
    }

    rotated = client.post(
        "/account/mfa/recovery-codes",
        headers=headers,
        json={"code": totp(secret)},
    )
    assert rotated.status_code == 200
    new_code = rotated.json()["recovery_codes"][0]
    assert new_code != old_code

    stale_challenge = client.post("/login", data={"username": "recovery-user", "password": password}).json()[
        "mfa_challenge"
    ]
    assert (
        client.post(
            "/account/mfa/login",
            json={"challenge_token": stale_challenge, "code": old_code},
        ).status_code
        == 400
    )

    challenge = client.post("/login", data={"username": "recovery-user", "password": password}).json()["mfa_challenge"]
    recovered = client.post(
        "/account/mfa/login",
        json={"challenge_token": challenge, "code": new_code},
    )
    assert recovered.status_code == 200

    second_challenge = client.post("/login", data={"username": "recovery-user", "password": password}).json()[
        "mfa_challenge"
    ]
    assert (
        client.post(
            "/account/mfa/login",
            json={"challenge_token": second_challenge, "code": new_code},
        ).status_code
        == 400
    )
    assert client.get("/account/mfa/status", headers=headers).json()["recovery_codes_remaining"] == 9


def test_password_change_revokes_all_existing_sessions(client, db_session):
    old_password, token = _register_and_login(client, "change-user")
    headers = {"Authorization": f"Bearer {token}"}

    response = client.post(
        "/account/change-password",
        headers=headers,
        json={
            "current_password": old_password,
            "new_password": "replacement-password-456",
        },
    )

    assert response.status_code == 200
    assert client.get("/profile", headers=headers).status_code == 401
    assert db_session.query(AuthSession).filter_by(username="change-user", revoked=0).count() == 0
    assert (
        "access_token"
        in client.post(
            "/login",
            data={
                "username": "change-user",
                "password": "replacement-password-456",
            },
        ).json()
    )


def test_password_reset_revokes_all_existing_sessions(client, db_session):
    _, token = _register_and_login(client, "reset-user")
    reset_token = token_record(db_session, "reset-user", "password_reset", 2)

    response = client.post(
        "/account/reset-password",
        json={
            "token": reset_token,
            "new_password": "reset-password-789",
        },
    )

    assert response.status_code == 200
    assert client.get("/profile", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert db_session.query(AuthSession).filter_by(username="reset-user", revoked=0).count() == 0


def test_session_devices_identify_current_and_revoke_other_sessions(client, db_session):
    password, first_token = _register_and_login(client, "session-user")
    second = client.post(
        "/login",
        data={"username": "session-user", "password": password},
        headers={"user-agent": "Saker desktop test"},
    ).json()
    second_token = second["access_token"]
    second_headers = {"Authorization": f"Bearer {second_token}"}

    rows = client.get("/account/sessions", headers=second_headers).json()
    assert len(rows) == 2
    assert sum(row["current"] for row in rows) == 1
    current = next(row for row in rows if row["current"])
    assert current["user_agent"] == "Saker desktop test"
    assert current["active"] is True
    assert current["last_seen_at"] is not None

    revoked = client.post("/account/sessions/revoke-others", headers=second_headers)
    assert revoked.status_code == 200
    assert revoked.json()["revoked_count"] == 1
    assert client.get("/profile", headers={"Authorization": f"Bearer {first_token}"}).status_code == 401
    assert client.get("/profile", headers=second_headers).status_code == 200
    assert db_session.query(AuditLogRecord).filter_by(event="auth.other_sessions_revoked").count() == 1


def test_new_browser_sign_in_is_audited_and_notified(client, db_session, monkeypatch):
    password, _ = _register_and_login(client, "device-alert-user")
    deliveries = []
    monkeypatch.setattr(
        security_service,
        "send_email",
        lambda to, subject, body, html=None: deliveries.append((to, subject, body)) or True,
    )

    response = client.post(
        "/login",
        data={"username": "device-alert-user", "password": password},
        headers={"user-agent": "Previously unseen Saker browser"},
    )

    assert response.status_code == 200
    assert "access_token" in response.json()
    assert len(deliveries) == 1
    assert deliveries[0][1] == "New sign-in to your Saker account"
    event = db_session.query(AuditLogRecord).filter_by(event="auth.new_environment_detected").one()
    assert event.details["notification_sent"] is True
    assert "ip" not in event.details


def test_production_registration_rejects_common_password(client, monkeypatch):
    monkeypatch.setattr(auth_service, "settings", SimpleNamespace(APP_ENV="production"))
    response = client.post(
        "/register",
        json={"username": "strong-user", "email": "strong@example.com", "password": "password123!"},
    )
    assert response.status_code == 422
    assert "commonly compromised" in response.json()["detail"]


def test_password_policy_rejects_identity_and_preserves_reset_token(client, db_session):
    _register_and_login(client, "policy-user")
    reset_token = token_record(db_session, "policy-user", "password_reset", 2)

    rejected = client.post(
        "/account/reset-password",
        json={"token": reset_token, "new_password": "policy-user-secret-2026"},
    )
    assert rejected.status_code == 422

    accepted = client.post(
        "/account/reset-password",
        json={"token": reset_token, "new_password": "Correct-Horse-Battery-2026"},
    )
    assert accepted.status_code == 200

    try:
        validate_password("aaaaaaaaaaaa")
    except PasswordPolicyError:
        pass
    else:
        raise AssertionError("predictable password was accepted")


def test_account_export_is_complete_user_scoped_and_excludes_secrets(client, db_session):
    _, token = _register_and_login(client, "export-user")
    _register_and_login(client, "other-user")
    headers = {"Authorization": f"Bearer {token}"}
    chat = Chat(username="export-user", title="Portable chat")
    other_chat = Chat(username="other-user", title="Private other chat")
    db_session.add_all([chat, other_chat])
    db_session.flush()
    db_session.add_all(
        [
            Conversation(
                username="export-user",
                chat_id=chat.id,
                role="user",
                message="portable conversation body",
            ),
            Memory(
                username="export-user",
                key="preference",
                value="concise",
                category="preference",
            ),
            ConnectorInstallation(
                id="connector-export",
                username="export-user",
                connector_id="github",
                status="connected",
                secret_blob="ENCRYPTED-SECRET-MUST-NOT-EXPORT",
                metadata_json={"account_login": "export-user"},
            ),
        ]
    )
    db_session.commit()

    response = client.get("/account/data-export", headers=headers)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["content-disposition"].endswith('filename="falcon-account-export.json"')
    payload = response.json()
    assert payload["format"] == "falcon-account-export"
    assert payload["account"]["username"] == "export-user"
    assert payload["records"]["chats"][0]["title"] == "Portable chat"
    assert payload["records"]["conversations"][0]["message"] == "portable conversation body"
    assert payload["records"]["memories"][0]["value"] == "concise"
    assert "secret_blob" not in payload["records"]["connector_installations"][0]
    serialized = response.text
    assert "ENCRYPTED-SECRET-MUST-NOT-EXPORT" not in serialized
    assert "Private other chat" not in serialized
    assert db_session.query(User).filter_by(username="export-user").one().password not in serialized
    assert (
        db_session.query(AuditLogRecord).filter_by(username="export-user", event="account.data_exported").count() == 1
    )


def test_account_export_requires_authentication(client):
    assert client.get("/account/data-export").status_code == 401


def test_production_login_requires_email_verification(client, monkeypatch):
    password = "verified-password-123"
    registration = client.post(
        "/register",
        json={
            "username": "verify-user",
            "email": "verify-user@example.test",
            "password": password,
        },
    ).json()
    monkeypatch.setattr(
        auth_service,
        "settings",
        SimpleNamespace(env="production", ACCESS_TOKEN_EXPIRE_MINUTES=60),
    )

    blocked = client.post("/login", data={"username": "verify-user", "password": password})
    assert blocked.json() == {
        "error": "Email verification required",
        "email_verification_required": True,
    }
    verified = client.post(
        "/account/verify-email",
        json={"token": registration["verification_token"]},
    )
    assert verified.status_code == 200
    assert "access_token" in client.post("/login", data={"username": "verify-user", "password": password}).json()


def test_resend_verification_is_generic_and_invalidates_prior_token(client, monkeypatch):
    registration = client.post(
        "/register",
        json={
            "username": "resend-user",
            "email": "resend-user@example.test",
            "password": "resend-password-123",
        },
    ).json()
    sent: list[str] = []
    monkeypatch.setattr(
        auth_security,
        "settings",
        SimpleNamespace(
            env="production",
            public_base_url="https://falcon.example",
        ),
    )
    monkeypatch.setattr(
        security_service,
        "send_email",
        lambda _to, _subject, body, html=None: sent.append(body) or True,
    )

    missing = client.post("/account/resend-verification", json={"username": "unknown-user"})
    existing = client.post("/account/resend-verification", json={"username": "resend-user"})

    assert missing.json() == existing.json()
    assert "verification_token" not in existing.json()
    assert len(sent) == 1
    link = next(line.split(": ", 1)[1] for line in sent[0].splitlines() if line.startswith("Confirm email: "))
    new_token = parse_qs(urlparse(link).query)["token"][0]
    assert (
        client.post(
            "/account/verify-email",
            json={"token": registration["verification_token"]},
        ).status_code
        == 400
    )
    assert client.post("/account/verify-email", json={"token": new_token}).status_code == 200


def test_account_deletion_requires_password_and_exact_username(client, db_session):
    password, token = _register_and_login(client, "delete-guard")
    headers = {"Authorization": f"Bearer {token}"}

    wrong_password = client.request(
        "DELETE",
        "/account",
        headers=headers,
        json={"current_password": "not-the-password", "confirmation": "delete-guard"},
    )
    wrong_confirmation = client.request(
        "DELETE",
        "/account",
        headers=headers,
        json={"current_password": password, "confirmation": "DELETE"},
    )

    assert wrong_password.status_code == 400
    assert wrong_confirmation.status_code == 400
    assert db_session.query(User).filter_by(username="delete-guard").count() == 1


def test_account_deletion_erases_tenant_data_and_anonymizes_audit(client, db_session):
    password, token = _register_and_login(client, "delete-user")
    _register_and_login(client, "surviving-user")
    headers = {"Authorization": f"Bearer {token}"}
    project = client.post("/projects", headers=headers, json={"name": "Delete account project"}).json()
    chat = Chat(username="delete-user", title="Delete", project_id=project["id"])
    survivor_chat = Chat(username="surviving-user", title="Must survive")
    db_session.add_all([chat, survivor_chat])
    db_session.flush()
    db_session.add_all(
        [
            Conversation(
                username="delete-user",
                chat_id=chat.id,
                role="user",
                message="erase this",
            ),
            DocumentFile(
                id="delete-account-doc",
                username="delete-user",
                original_filename="delete.txt",
                stored_filename="delete.txt",
                storage_key="delete-user/missing-delete.txt",
                extension=".txt",
                status="ready",
            ),
            Memory(
                username="delete-user",
                key="erase",
                value="me",
                category="privacy",
            ),
            AuditLogRecord(
                username="delete-user",
                event="private.event",
                details={"private": "detail"},
            ),
        ]
    )
    db_session.commit()

    response = client.request(
        "DELETE",
        "/account",
        headers=headers,
        json={"current_password": password, "confirmation": "delete-user"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["deletion_id"]
    db_session.expire_all()
    assert db_session.query(User).filter_by(username="delete-user").count() == 0
    assert db_session.query(Project).filter_by(username="delete-user").count() == 0
    assert db_session.query(ProjectMember).filter_by(project_id=project["id"]).count() == 0
    assert db_session.query(Chat).filter_by(username="delete-user").count() == 0
    assert db_session.query(Chat).filter_by(username="surviving-user", title="Must survive").count() == 1
    assert db_session.query(User).filter_by(username="surviving-user").count() == 1
    assert db_session.query(DocumentFile).filter_by(username="delete-user").count() == 0
    assert db_session.query(Memory).filter_by(username="delete-user").count() == 0
    assert db_session.query(AuditLogRecord).filter_by(username="delete-user").count() == 0
    retained = db_session.query(AuditLogRecord).filter_by(event="private.event").one()
    assert retained.username is None
    assert retained.details == {"account_deleted": True}
    assert db_session.query(AuditLogRecord).filter_by(event="account.deleted").count() == 1
    assert client.get("/profile", headers=headers).status_code == 401
    assert "access_token" not in client.post("/login", data={"username": "delete-user", "password": password}).json()


def test_account_deletion_blocks_owned_paid_subscription(client, db_session):
    password, token = _register_and_login(client, "paid-owner")
    headers = {"Authorization": f"Bearer {token}"}
    organization = db_session.query(Organization).filter_by(owner_username="paid-owner").one()
    subscription = db_session.query(Subscription).filter_by(organization_id=organization.id).one()
    subscription.plan = "pro"
    subscription.provider_subscription_id = "sub_active"
    organization.plan = "pro"
    db_session.commit()

    response = client.request(
        "DELETE",
        "/account",
        headers=headers,
        json={"current_password": password, "confirmation": "paid-owner"},
    )

    assert response.status_code == 409
    assert "Cancel the paid subscription" in response.json()["detail"]
    assert db_session.query(User).filter_by(username="paid-owner").count() == 1
    assert db_session.query(Membership).filter_by(username="paid-owner").count() == 1


def test_account_deletion_allows_final_cancellation_with_retained_billing_references(client, db_session):
    for spelling in ("canceled", "cancelled"):
        username = f"cancelled-owner-{spelling}"
        password, token = _register_and_login(client, username)
        headers = {"Authorization": f"Bearer {token}"}
        organization = db_session.query(Organization).filter_by(owner_username=username).one()
        subscription = db_session.query(Subscription).filter_by(organization_id=organization.id).one()
        organization.plan = subscription.plan = "pro"
        subscription.provider_customer_id = "cus_retained"
        subscription.provider_subscription_id = "sub_retained"
        for unsettled in ("active", "trialing", "past_due", "incomplete", "unpaid", "unknown"):
            subscription.status = unsettled
            db_session.commit()
            denied = client.request("DELETE", "/account", headers=headers,
                                    json={"current_password": password, "confirmation": username})
            assert denied.status_code == 409, denied.text
            assert db_session.query(User).filter_by(username=username).count() == 1
        subscription.status = spelling
        db_session.commit()
        erased = client.request("DELETE", "/account", headers=headers,
                                json={"current_password": password, "confirmation": username})
        assert erased.status_code == 200, erased.text
        assert db_session.query(User).filter_by(username=username).count() == 0


def test_resend_verification_accepts_the_account_email(client, monkeypatch):
    client.post(
        "/register",
        json={"username": "email-resend", "email": "email-resend@example.test", "password": "resend-password-123"},
    )
    sent: list[str] = []
    monkeypatch.setattr(
        auth_security,
        "settings",
        SimpleNamespace(env="production", public_base_url="https://falcon.example"),
    )
    from app.services import security_service

    monkeypatch.setattr(security_service, "send_email", lambda to, _subject, _body, html=None: sent.append(to) or True)

    response = client.post("/account/resend-verification", json={"username": "email-resend@example.test"})

    assert response.status_code == 200
    assert sent == ["email-resend@example.test"]
