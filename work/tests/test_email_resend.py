import json

from app.services import security_service


class _Response:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_send_email_uses_resend_api_when_key_is_set(monkeypatch):
    sent = {}

    def fake_urlopen(request, timeout):
        sent["url"] = request.full_url
        sent["auth"] = request.get_header("Authorization")
        sent["body"] = json.loads(request.data)
        return _Response()

    class Settings:
        smtp_from = "Saker <hello@saker.llc>"
        smtp_host = None
        resend_api_key = "re_test"

    monkeypatch.setattr(security_service, "settings", Settings)
    monkeypatch.setattr(security_service.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(security_service.smtplib, "SMTP", lambda *a, **k: (_ for _ in ()).throw(AssertionError("SMTP used")))

    assert security_service.send_email("a@example.com", "Hi", "Body") is True
    assert sent["url"] == "https://api.resend.com/emails"
    assert sent["auth"] == "Bearer re_test"
    assert sent["body"] == {"from": "Saker <hello@saker.llc>", "to": ["a@example.com"], "subject": "Hi", "text": "Body"}


def test_send_email_is_off_without_a_sender(monkeypatch):
    class Settings:
        smtp_from = None
        smtp_host = None
        resend_api_key = "re_test"

    monkeypatch.setattr(security_service, "settings", Settings)
    assert security_service.send_email("a@example.com", "Hi", "Body") is False
