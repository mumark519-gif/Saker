from __future__ import annotations

import json
import smtplib
import urllib.request
from email.message import EmailMessage

from app.config import get_settings


def smtp_configured() -> bool:
    """True when Saker can send email, through Resend's API or SMTP."""
    settings = get_settings()
    return bool(settings.smtp_from and (settings.resend_api_key or settings.smtp_host))


def send_designed(*, to: str, email) -> bool:
    """Send one of Saker's designed emails (saker_email.Email): the logo, a button and a plain-text copy."""
    from app.services import saker_email

    page, text = saker_email.render(email, site=get_settings().app_base_url)
    return send_email(to=to, subject=email.subject, text=text, html=page)


def send_email(*, to: str, subject: str, text: str, html: str | None = None) -> bool:
    settings = get_settings()
    if not smtp_configured():
        return False

    if settings.resend_api_key:
        message = {"from": settings.smtp_from, "to": [to], "subject": subject, "text": text}
        if html:
            message["html"] = html
        payload = json.dumps(message)
        request = urllib.request.Request(
            "https://api.resend.com/emails",
            data=payload.encode("utf-8"),
            method="POST",
            headers={
                "Authorization": f"Bearer {settings.resend_api_key}",
                "Content-Type": "application/json",
                "User-Agent": "saker",
            },
        )
        with urllib.request.urlopen(request, timeout=15) as response:
            if response.status >= 300:
                raise RuntimeError(f"Email provider returned {response.status}")
        return True

    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text)
    if html:
        message.add_alternative(html, subtype="html")

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
        smtp.ehlo()
        if settings.smtp_user or settings.smtp_password:
            smtp.starttls()
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(message)
    return True
