"""Saker's email design: one template for every email Saker sends, with the logo, a clear button and a plain-text
copy for mail apps that don't show HTML.

Keep this file identical in Saker Work (work/app/services/saker_email.py) and Saker Code
(code/apps/api/app/services/saker_email.py); a test checks they match.

Built the way email needs it: tables and inline styles (Gmail and Outlook ignore stylesheets), a light card that
reads well in dark-mode mail apps too, a hidden preview line, and no images except the logo (so the message still
makes sense when images are blocked).
"""
from __future__ import annotations

import html
from dataclasses import dataclass, field

GREEN = "#16a074"
INK = "#1f1e1d"
MUTED = "#6b6963"
LINE = "#e8e6df"
PAPER = "#f4f3ee"


@dataclass
class Email:
    subject: str
    title: str
    lead: str
    button: tuple[str, str] | None = None  # (label, link)
    paragraphs: list[str] = field(default_factory=list)
    details: list[tuple[str, str]] = field(default_factory=list)  # small "label: value" rows, e.g. device, time
    note: str = ""  # small print under the button, e.g. "This link expires in 2 hours."
    preheader: str = ""  # the preview line mail apps show next to the subject
    code: str = ""  # a one-time code shown large (sign-in codes), instead of a button


def _esc(text: str) -> str:
    return html.escape(text or "", quote=True)


def render(email: Email, *, site: str, footer: str = "") -> tuple[str, str]:
    """(html, text) for one email. ``site`` is the public address of the app sending it (for the logo and links)."""
    site = site.rstrip("/")
    logo = f"{site}/brand/saker-v2-icon-192.png"
    preheader = email.preheader or email.lead
    footer = footer or "You're getting this email because of your Saker account."

    parts = [
        f'<p style="margin:0 0 20px;font-size:16px;line-height:1.6;color:{INK};">{_esc(email.lead)}</p>'
    ]
    for paragraph in email.paragraphs:
        parts.append(f'<p style="margin:0 0 16px;font-size:15px;line-height:1.6;color:{INK};">{_esc(paragraph)}</p>')
    if email.details:
        rows = "".join(
            f'<tr><td style="padding:6px 16px 6px 0;font-size:13px;color:{MUTED};white-space:nowrap;vertical-align:top;">'
            f'{_esc(label)}</td><td style="padding:6px 0;font-size:13px;color:{INK};">{_esc(value)}</td></tr>'
            for label, value in email.details)
        parts.append(f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin:4px 0 20px;'
                     f'border-top:1px solid {LINE};border-bottom:1px solid {LINE};width:100%;">{rows}</table>')
    if email.code:
        parts.append(
            f'<div style="margin:4px 0 24px;padding:18px 0;border-radius:12px;background:{PAPER};border:1px solid {LINE};'
            f'text-align:center;font-family:\'SF Mono\',Menlo,Consolas,monospace;font-size:32px;font-weight:700;'
            f'letter-spacing:10px;color:{INK};">{_esc(email.code)}</div>')
    if email.button:
        label, link = email.button
        parts.append(
            '<table role="presentation" cellpadding="0" cellspacing="0" style="margin:8px 0 24px;"><tr>'
            f'<td style="border-radius:10px;background:{GREEN};">'
            f'<a href="{_esc(link)}" style="display:inline-block;padding:13px 26px;font-size:15px;font-weight:600;'
            f'color:#ffffff;text-decoration:none;border-radius:10px;">{_esc(label)}</a></td></tr></table>'
            f'<p style="margin:0 0 20px;font-size:12px;line-height:1.6;color:{MUTED};">If the button doesn\'t work, '
            f'copy this link into your browser:<br><a href="{_esc(link)}" style="color:{GREEN};word-break:break-all;">'
            f'{_esc(link)}</a></p>')
    if email.note:
        parts.append(f'<p style="margin:0;font-size:13px;line-height:1.6;color:{MUTED};">{_esc(email.note)}</p>')

    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light only"><meta name="supported-color-schemes" content="light">
<title>{_esc(email.subject)}</title></head>
<body style="margin:0;padding:0;background:{PAPER};font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent;">{_esc(preheader)}&#8199;&#65279;&#847;&#8199;&#65279;&#847;</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{PAPER};"><tr><td align="center" style="padding:32px 16px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;">
<tr><td style="padding:0 4px 20px;">
<a href="{_esc(site)}" style="text-decoration:none;"><img src="{_esc(logo)}" width="36" height="36" alt="Saker"
 style="display:inline-block;vertical-align:middle;border:0;border-radius:9px;"><span style="display:inline-block;vertical-align:middle;
 margin-left:10px;font-size:20px;font-weight:700;letter-spacing:-0.01em;color:{INK};">Saker</span></a></td></tr>
<tr><td style="background:#ffffff;border:1px solid {LINE};border-radius:16px;padding:36px 36px 32px;">
<h1 style="margin:0 0 14px;font-size:22px;line-height:1.3;font-weight:700;color:{INK};">{_esc(email.title)}</h1>
{''.join(parts)}
</td></tr>
<tr><td style="padding:20px 8px 0;font-size:12px;line-height:1.6;color:{MUTED};text-align:center;">
{_esc(footer)}<br>Saker by Falcon · <a href="{_esc(site)}" style="color:{MUTED};">{_esc(site.split('://')[-1])}</a>
</td></tr></table></td></tr></table></body></html>"""

    text = [email.title, "", email.lead]
    text += ["", *email.paragraphs] if email.paragraphs else []
    if email.details:
        text += [""] + [f"{label}: {value}" for label, value in email.details]
    if email.code:
        text += ["", f"Your code: {email.code}"]
    if email.button:
        text += ["", f"{email.button[0]}: {email.button[1]}"]
    if email.note:
        text += ["", email.note]
    text += ["", "—", footer, f"Saker by Falcon · {site}"]
    return page, "\n".join(text)


# ----------------------------------------------------------------------------- the emails Saker sends

def verify_email(link: str, address: str = "") -> Email:
    return Email(
        subject="Confirm your email for Saker",
        title="Confirm your email",
        lead=(f"Confirm {address} to finish setting up your Saker account." if address
              else "Confirm your email address to finish setting up your Saker account."),
        button=("Confirm email", link),
        note="This link expires in 48 hours. If you didn't create a Saker account, you can ignore this email.",
        preheader="One click to finish setting up your Saker account.")


def reset_password(link: str) -> Email:
    return Email(
        subject="Reset your Saker password",
        title="Reset your password",
        lead="Someone asked to reset the password for your Saker account. If it was you, choose a new one below.",
        button=("Choose a new password", link),
        note="This link expires in 2 hours. If you didn't ask for this, ignore this email: your password stays the same.",
        preheader="Choose a new password for your Saker account.")


def sign_in_code(code: str, *, new_account: bool = False) -> Email:
    return Email(
        subject=f"{code} is your Saker code",
        title="Your sign-in code" if not new_account else "Your code to create your Saker account",
        lead=("Enter this code in Saker to sign in." if not new_account
              else "Enter this code in Saker to create your account. No password needed."),
        code=code,
        note="This code expires in 10 minutes and works once. If you didn't ask for it, you can ignore this email: "
             "nobody can sign in without the code.",
        preheader=f"{code} is your Saker code. It expires in 10 minutes.")


def new_sign_in(review_link: str, *, when: str = "", device: str = "", place: str = "") -> Email:
    details = [(label, value) for label, value in (("When", when), ("Device", device), ("Where", place)) if value]
    return Email(
        subject="New sign-in to your Saker account",
        title="New sign-in to your account",
        lead="Your Saker account was just signed in to from a browser or network we haven't seen before.",
        details=details,
        button=("Review your sessions", review_link),
        note="If this was you, there's nothing to do. If it wasn't, sign that session out and change your password.",
        preheader="A new browser or network signed in to your Saker account.")


def update(subject: str, body: str, *, link: str, label: str = "Open Saker", footer_reason: str = "") -> Email:
    """A message from Saker (Care alerts, briefs, a finished task): the body's paragraphs, and a button."""
    paragraphs = [p.strip() for p in (body or "").split("\n\n") if p.strip()]
    lead, rest = (paragraphs[0], paragraphs[1:]) if paragraphs else ("", [])
    email = Email(subject=subject, title=subject, lead=lead, paragraphs=rest, button=(label, link))
    email.note = footer_reason
    return email
