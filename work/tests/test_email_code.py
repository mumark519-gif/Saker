"""Sign in with a code sent by email, like Claude."""
from __future__ import annotations

from auth_support import _auth


def test_a_code_creates_the_account_then_signs_in_and_wrong_codes_run_out(client):
    sent = client.post("/account/email-code", json={"email": "  Sara.Khan@Example.com "}).json()
    assert sent["sent"] and len(sent["code"]) == 6
    bad = "000000" if sent["code"] != "000000" else "111111"
    wrong = client.post("/account/email-code/verify", json={"email": "sara.khan@example.com", "code": bad})
    assert wrong.status_code == 422 and "4 tries left" in wrong.json()["detail"]

    signed = client.post("/account/email-code/verify", json={"email": "sara.khan@example.com", "code": sent["code"]}).json()
    assert signed["new_account"] is True and signed["access_token"]
    me = client.get("/account/me", headers={"Authorization": f"Bearer {signed['access_token']}"}).json()
    assert me["email"] == "sara.khan@example.com" and me["username"].startswith("sarakhan")

    # The code works once.
    again = client.post("/account/email-code/verify", json={"email": "sara.khan@example.com", "code": sent["code"]})
    assert again.status_code == 422

    # Next time it signs in to the same account.
    second = client.post("/account/email-code", json={"email": "sara.khan@example.com"}).json()
    back = client.post("/account/email-code/verify", json={"email": "sara.khan@example.com", "code": second["code"]}).json()
    assert back["new_account"] is False
    assert client.get("/account/me", headers={"Authorization": f"Bearer {back['access_token']}"}).json()["username"] == me["username"]



def test_five_wrong_tries_and_the_code_stops_working(client):
    import pytest

    from app.database import SessionLocal
    from app.services import email_code

    with SessionLocal() as db:
        code = email_code.request_code(db, "tries@example.com")["code"]
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(5):
            with pytest.raises(email_code.CodeError):
                email_code.verify_code(db, "tries@example.com", wrong)
        with pytest.raises(email_code.CodeError, match="expired"):
            email_code.verify_code(db, "tries@example.com", code)
        for _ in range(4):
            email_code.request_code(db, "tries@example.com")
        with pytest.raises(email_code.CodeError, match="Too many"):
            email_code.request_code(db, "tries@example.com")


def test_an_earlier_code_still_works_if_its_email_arrives_late_and_bad_addresses_are_refused(client):
    first = client.post("/account/email-code", json={"email": "ali@example.com"}).json()
    second = client.post("/account/email-code", json={"email": "ali@example.com"}).json()
    assert client.post("/account/email-code/verify", json={"email": "ali@example.com", "code": first["code"]}).status_code == 200
    # Signing in used up every code sent to the address, the newer one too.
    if second["code"] != first["code"]:
        assert client.post("/account/email-code/verify", json={"email": "ali@example.com", "code": second["code"]}).status_code == 422
    assert client.post("/account/email-code", json={"email": "not an email"}).status_code == 422


def test_an_existing_account_signs_in_by_its_email(client):
    username, headers = _auth(client)
    email = client.get("/account/me", headers=headers).json().get("email")
    if not email:
        return  # test accounts without an email can't use codes
    sent = client.post("/account/email-code", json={"email": email}).json()
    signed = client.post("/account/email-code/verify", json={"email": email, "code": sent["code"]}).json()
    assert signed["new_account"] is False
