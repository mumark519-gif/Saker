"""Every email Saker sends uses one designed template: logo, title, a button, a plain-text copy."""
from __future__ import annotations

import json
from pathlib import Path

from app.services import saker_email, security_service

ROOT = Path(__file__).resolve().parents[2]


def test_template_is_the_same_in_work_and_code():
    work = (ROOT / "work/app/services/saker_email.py").read_text()
    code = (ROOT / "code/apps/api/app/services/saker_email.py").read_text()
    assert work == code


def test_designed_email_has_logo_button_and_plain_text():
    page, text = saker_email.render(saker_email.reset_password("https://work.saker.llc/?reset_token=x<y"),
                                    site="https://work.saker.llc/")
    assert 'src="https://work.saker.llc/brand/saker-v2-icon-192.png"' in page and 'alt="Saker"' in page
    assert ">Choose a new password</a>" in page and "reset_token=x&lt;y" in page and "x<y" not in page
    assert "Reset your password" in text and "Choose a new password: https://work.saker.llc/?reset_token=x<y" in text
    assert "expires in 2 hours" in text


def test_resend_gets_both_html_and_text(monkeypatch):
    sent = {}

    class Reply:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_open(request, timeout):
        sent.update(json.loads(request.data))
        return Reply()

    monkeypatch.setattr(security_service.urllib.request, "urlopen", fake_open)
    monkeypatch.setattr(security_service, "settings", security_service.settings.__class__(
        **{**security_service.settings.__dict__, "smtp_from": "Saker <hi@saker.llc>", "resend_api_key": "re_x"}))
    assert security_service.send_designed("a@b.co", saker_email.verify_email("https://x/verify", "a@b.co"))
    assert sent["subject"] == "Confirm your email for Saker" and "<h1" in sent["html"] and "Confirm email" in sent["text"]


def test_device_names_read_well():
    from app.services.auth_service import _device_name

    assert _device_name("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36") == "Chrome on Windows"
    assert _device_name("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Mobile Safari/604.1") == "Safari on iPhone"
    assert _device_name(None) == ""
