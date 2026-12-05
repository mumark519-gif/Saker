import json

from app.config import get_settings
from app.services import email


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

    settings = get_settings()
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "smtp_from", "Saker <hello@saker.llc>")
    monkeypatch.setattr(settings, "resend_api_key", "re_test")
    monkeypatch.setattr(email.urllib.request, "urlopen", fake_urlopen)

    assert email.smtp_configured() is True
    assert email.send_email(to="a@example.com", subject="Hi", text="Body") is True
    assert sent["url"] == "https://api.resend.com/emails"
    assert sent["auth"] == "Bearer re_test"
    assert sent["body"]["to"] == ["a@example.com"]
