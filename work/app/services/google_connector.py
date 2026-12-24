"""Google Workspace connector for Saker Work: Gmail, Google Calendar, Google Drive.

Security model
--------------
* OAuth 2.0 authorization-code flow with PKCE and a one-time, hashed state row
  (the same ``OAuthLoginState`` table used for sign-in), bound to the signed-in
  user via ``link_username``. A state can be claimed once, within 10 minutes.
* The refresh token and access token are stored only encrypted
  (``encrypt_secret``) in ``ConnectorInstallation.secret_blob``. They are never
  returned to the browser, logged, or placed in model prompts.
* Searches (mail, events, Drive) return small, bounded summaries. Opening a
  whole email or file (``google_reading``) needs its own capability, which
  accounts get only by connecting after Saker started asking for it: accounts
  connected when Saker promised previews keep previews until they reconnect.
* Writes (send an email, create a calendar event) run only from a Work action
  step whose exact parameters the owner approved; the Work engine enforces the
  approval and this module re-validates every parameter before calling Google.
* Disconnect revokes the token at Google and deletes the stored secret.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Any
from urllib.parse import urlencode
from uuid import uuid4

import requests
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.settings import settings
from app.models import AuditLogRecord, ConnectorInstallation, OAuthLoginState
from app.services.security_service import decrypt_secret, encrypt_secret

CONNECTOR_ID = "google_workspace"
STATE_PROVIDER = "google_workspace"
AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
CALENDAR = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
DRIVE = "https://www.googleapis.com/drive/v3/files"
# Launch scopes are Google "sensitive" or non-sensitive: OAuth verification only,
# no paid CASA assessment. Reading the inbox and all of Drive are "restricted"
# scopes; turn them on with GOOGLE_RESTRICTED_SCOPES=true once the app has passed
# CASA, or while the OAuth app is in testing mode (up to 100 test users).
BASE_SCOPES = (
    "openid", "email",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/drive.file",
)
RESTRICTED_SCOPES = (
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/drive.readonly",
)


def restricted_scopes_enabled() -> bool:
    return os.getenv("GOOGLE_RESTRICTED_SCOPES", "").strip().casefold() in {"1", "true", "yes"}


def requested_scopes() -> tuple[str, ...]:
    return BASE_SCOPES + (RESTRICTED_SCOPES if restricted_scopes_enabled() else ())


SCOPES = BASE_SCOPES + RESTRICTED_SCOPES  # every scope Saker may ever hold
READ_TOOLS = frozenset({"gmail.search", "calendar.list", "drive.search"})
WRITE_ACTIONS = frozenset({"gmail.send", "calendar.create"})
MAX_RESULTS = 10
MAX_MAIL_RESULTS = 25
TIMEOUT = 20
_EMAIL = re.compile(r"^[A-Za-z0-9._%+'-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$")


class GoogleConnectorError(RuntimeError):
    """A user-presentable connector failure. Never contains tokens."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _credentials() -> tuple[str, str]:
    client_id = getattr(settings, "google_oauth_client_id", None)
    secret = getattr(settings, "google_oauth_client_secret", None)
    if not client_id or not secret:
        raise GoogleConnectorError("Google is not configured on this server. Set GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET.")
    return client_id, secret


def callback_url() -> str:
    return f"{settings.oauth_callback_base_url.rstrip('/')}/v1/connectors/google/callback"


def configured() -> bool:
    try:
        _credentials()
        return True
    except GoogleConnectorError:
        return False


def _audit(db: Session, username: str, event: str, **details: Any) -> None:
    db.add(AuditLogRecord(username=username, event=event, details={"connector": CONNECTOR_ID, **details}))


# ---------------------------------------------------------------- OAuth ----

def begin(db: Session, username: str) -> str:
    """Return Google's consent URL for this user. One-time state, PKCE S256."""
    client_id, _ = _credentials()
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    db.add(OAuthLoginState(
        id=uuid4().hex, state_hash=hashlib.sha256(state.encode()).hexdigest(), provider=STATE_PROVIDER,
        link_username=username, verifier_encrypted=encrypt_secret(verifier), return_to="/",
        expires_at=_now() + timedelta(minutes=10),
    ))
    db.commit()
    return f"{AUTHORIZE_URL}?" + urlencode({
        "client_id": client_id, "redirect_uri": callback_url(), "response_type": "code",
        "scope": " ".join(requested_scopes()), "state": state, "code_challenge": challenge,
        "code_challenge_method": "S256", "access_type": "offline", "prompt": "consent",
        "include_granted_scopes": "true",
    })


def _claim_state(db: Session, state: str) -> OAuthLoginState:
    digest = hashlib.sha256(state.encode()).hexdigest()
    claimed = db.execute(
        update(OAuthLoginState)
        .where(OAuthLoginState.state_hash == digest, OAuthLoginState.provider == STATE_PROVIDER,
               OAuthLoginState.used == 0, OAuthLoginState.expires_at > _now())
        .values(used=1).execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        db.rollback()
        raise GoogleConnectorError("This Google connection link expired or was already used. Start again from Connections.")
    db.commit()
    row = db.query(OAuthLoginState).filter_by(state_hash=digest).one()
    if not row.link_username:
        raise GoogleConnectorError("This Google connection was not started by a signed-in user.")
    return row


def _json(response: requests.Response, what: str) -> dict[str, Any]:
    if response.status_code == 401:
        raise GoogleConnectorError("Google rejected the saved access. Reconnect Google in Connections.")
    if response.status_code == 403:
        raise GoogleConnectorError(f"Google denied access to {what}. Reconnect and allow the requested permissions.")
    if response.status_code >= 400:
        raise GoogleConnectorError(f"Google could not complete {what} (HTTP {response.status_code}).")
    value = response.json() if response.content else {}
    if not isinstance(value, dict):
        raise GoogleConnectorError(f"Google returned an unexpected response for {what}.")
    return value


def complete(db: Session, code: str, state: str, *, session=None) -> str:
    """Finish the consent flow, store encrypted tokens, return the owner's username."""
    session = session or requests
    client_id, client_secret = _credentials()
    row = _claim_state(db, state)
    token = _json(session.post(TOKEN_URL, timeout=TIMEOUT, data={
        "client_id": client_id, "client_secret": client_secret, "code": code,
        "code_verifier": decrypt_secret(row.verifier_encrypted), "grant_type": "authorization_code",
        "redirect_uri": callback_url(),
    }), "the token exchange")
    if not token.get("access_token") or not token.get("refresh_token"):
        raise GoogleConnectorError("Google did not grant offline access. Remove Saker from your Google account permissions and connect again.")
    granted = set(str(token.get("scope") or "").split())
    profile = _json(session.get(USERINFO_URL, timeout=TIMEOUT,
                                headers={"Authorization": f"Bearer {token['access_token']}"}), "your Google profile")
    username = row.link_username
    install = db.query(ConnectorInstallation).filter_by(username=username, connector_id=CONNECTOR_ID).first()
    if install is None:
        install = ConnectorInstallation(id=uuid4().hex, username=username, connector_id=CONNECTOR_ID)
        db.add(install)
    install.status = "connected"
    install.secret_blob = encrypt_secret(json.dumps({
        "refresh_token": token["refresh_token"], "access_token": token["access_token"],
        "expires_at": (_now() + timedelta(seconds=int(token.get("expires_in") or 3600) - 60)).isoformat(),
    }, separators=(",", ":")))
    install.metadata_json = {
        "account": str(profile.get("email") or ""),
        "scopes": sorted(granted),
        "capabilities": capabilities(granted),
        "connected_at": _now().isoformat(),
    }
    _audit(db, username, "CONNECTOR_CONNECTED", account=install.metadata_json["account"])
    db.commit()
    return username


def capabilities(granted: set[str]) -> list[str]:
    mapping = {
        "gmail.read": ("https://www.googleapis.com/auth/gmail.readonly",),
        "drive.read": ("https://www.googleapis.com/auth/drive.readonly", "https://www.googleapis.com/auth/drive.file"),
        "gmail.search": ("https://www.googleapis.com/auth/gmail.readonly",),
        "gmail.send": ("https://www.googleapis.com/auth/gmail.send",),
        "calendar.list": ("https://www.googleapis.com/auth/calendar.events",),
        "calendar.create": ("https://www.googleapis.com/auth/calendar.events",),
        # drive.file sees only files Saker created or the user opened with Saker.
        "drive.search": ("https://www.googleapis.com/auth/drive.readonly", "https://www.googleapis.com/auth/drive.file"),
    }
    return sorted(name for name, scopes in mapping.items() if granted & set(scopes))


def status(db: Session, username: str) -> dict[str, Any]:
    row = db.query(ConnectorInstallation).filter_by(username=username, connector_id=CONNECTOR_ID).first()
    connected = bool(row and row.status == "connected" and row.secret_blob)
    meta = (row.metadata_json or {}) if row else {}
    return {
        "connector": CONNECTOR_ID, "name": "Google Workspace", "configured": configured(),
        "connected": connected, "account": meta.get("account") if connected else None,
        "capabilities": meta.get("capabilities", []) if connected else [],
        "connected_at": meta.get("connected_at") if connected else None,
        # What connecting (again) would allow on this server, so the app never offers something that can't work.
        "available": capabilities(set(requested_scopes())),
    }


def disconnect(db: Session, username: str, *, session=None) -> None:
    session = session or requests
    row = db.query(ConnectorInstallation).filter_by(username=username, connector_id=CONNECTOR_ID).first()
    if row is None:
        return
    if row.secret_blob:
        try:
            secret = json.loads(decrypt_secret(row.secret_blob))
            session.post(REVOKE_URL, timeout=TIMEOUT, data={"token": secret.get("refresh_token", "")})
        except Exception:  # Revocation is best effort; the local secret is deleted regardless.
            pass
    _audit(db, username, "CONNECTOR_DISCONNECTED")
    db.delete(row)
    db.commit()


# ---------------------------------------------------------- API access ----

def _installation(db: Session, username: str) -> ConnectorInstallation:
    row = db.query(ConnectorInstallation).filter_by(username=username, connector_id=CONNECTOR_ID).first()
    if row is None or row.status != "connected" or not row.secret_blob:
        raise GoogleConnectorError("Google isn't connected. Open Connections in Saker Work and connect Google, then resume this task.")
    return row


def _access_token(db: Session, row: ConnectorInstallation, *, session=None) -> str:
    session = session or requests
    secret = json.loads(decrypt_secret(row.secret_blob))
    expires = datetime.fromisoformat(secret.get("expires_at") or "1970-01-01T00:00:00+00:00")
    if secret.get("access_token") and expires > _now():
        return secret["access_token"]
    client_id, client_secret = _credentials()
    token = _json(session.post(TOKEN_URL, timeout=TIMEOUT, data={
        "client_id": client_id, "client_secret": client_secret,
        "refresh_token": secret["refresh_token"], "grant_type": "refresh_token",
    }), "refreshing access")
    secret["access_token"] = token["access_token"]
    secret["expires_at"] = (_now() + timedelta(seconds=int(token.get("expires_in") or 3600) - 60)).isoformat()
    row.secret_blob = encrypt_secret(json.dumps(secret, separators=(",", ":")))
    db.commit()
    return secret["access_token"]


def _require_capability(row: ConnectorInstallation, capability: str) -> None:
    if capability not in (row.metadata_json or {}).get("capabilities", []):
        raise GoogleConnectorError(f"The connected Google account didn't grant permission for {capability}. Reconnect Google and allow it.")


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _clip(value: Any, limit: int) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def read(db: Session, username: str, tool: str, params: dict[str, Any], *, session=None) -> dict[str, Any]:
    """Run one read-only Google tool and return a bounded, prompt-safe summary."""
    session = session or requests
    if tool not in READ_TOOLS:
        raise GoogleConnectorError(f"Unknown Google tool {tool}.")
    row = _installation(db, username)
    _require_capability(row, tool)
    token = _access_token(db, row, session=session)
    account = (row.metadata_json or {}).get("account")
    if tool == "gmail.search":
        query = _clip(params.get("query") or "in:inbox newer_than:7d", 300)
        limit = min(max(1, int(params.get("limit") or MAX_RESULTS)), MAX_MAIL_RESULTS)
        listing = _json(session.get(f"{GMAIL}/messages", timeout=TIMEOUT, headers=_headers(token),
                                    params={"q": query, "maxResults": limit}), "searching mail")
        items = []
        for ref in (listing.get("messages") or [])[:limit]:
            message = _json(session.get(f"{GMAIL}/messages/{ref['id']}", timeout=TIMEOUT, headers=_headers(token),
                                        params={"format": "metadata", "metadataHeaders": ["From", "Subject", "Date"]}),
                            "reading a message summary")
            headers = {h.get("name"): h.get("value") for h in (message.get("payload") or {}).get("headers", [])}
            items.append({"id": message.get("id"), "thread_id": message.get("threadId"),
                          "from": _clip(headers.get("From"), 160), "subject": _clip(headers.get("Subject"), 200),
                          "date": _clip(headers.get("Date"), 60), "snippet": _clip(message.get("snippet"), 280),
                          "unread": "UNREAD" in (message.get("labelIds") or [])})
        return {"connector": CONNECTOR_ID, "tool": tool, "account": account, "query": query, "items": items}
    if tool == "calendar.list":
        start = params.get("time_min") or _now().isoformat()
        end = params.get("time_max") or (_now() + timedelta(days=int(params.get("days") or 7))).isoformat()
        listing = _json(session.get(CALENDAR, timeout=TIMEOUT, headers=_headers(token), params={
            "timeMin": start, "timeMax": end, "singleEvents": "true", "orderBy": "startTime", "maxResults": 25,
        }), "listing calendar events")
        items = [{"id": e.get("id"), "summary": _clip(e.get("summary"), 200),
                  "start": (e.get("start") or {}).get("dateTime") or (e.get("start") or {}).get("date"),
                  "end": (e.get("end") or {}).get("dateTime") or (e.get("end") or {}).get("date"),
                  "attendees": len(e.get("attendees") or []),
                  "guests": [_clip(a.get("displayName") or a.get("email"), 80) for a in (e.get("attendees") or [])[:12]
                             if isinstance(a, dict) and not a.get("self") and not a.get("resource")],
                  "location": _clip(e.get("location"), 200), "meeting_link": e.get("hangoutLink"),
                  "notes": _clip(re.sub(r"<[^>]+>", " ", str(e.get("description") or "")), 300)}
                 for e in listing.get("items") or []]
        return {"connector": CONNECTOR_ID, "tool": tool, "account": account, "time_min": start, "time_max": end, "items": items}
    query = _clip(params.get("query") or "", 120)
    escaped = query.replace("\\", "\\\\").replace("'", "\\'")
    listing = _json(session.get(DRIVE, timeout=TIMEOUT, headers=_headers(token), params={
        "q": f"fullText contains '{escaped}' and trashed = false" if query else "trashed = false",
        "pageSize": MAX_RESULTS, "orderBy": "modifiedTime desc" if not query else None,
        "fields": "files(id,name,mimeType,modifiedTime,webViewLink)",
    }), "searching Drive")
    items = [{"id": f.get("id"), "name": _clip(f.get("name"), 200), "type": f.get("mimeType"),
              "modified": f.get("modifiedTime"), "link": f.get("webViewLink")} for f in listing.get("files") or []]
    return {"connector": CONNECTOR_ID, "tool": tool, "account": account, "query": query, "items": items}


def validate_action(action: str, params: dict[str, Any]) -> dict[str, Any]:
    """Normalize and check the exact parameters an owner will approve."""
    if action == "gmail.send":
        to = [str(a).strip() for a in (params.get("to") or []) if str(a).strip()]
        if not 1 <= len(to) <= 10 or not all(_EMAIL.match(a) for a in to):
            raise GoogleConnectorError("The email needs one to ten valid recipient addresses.")
        cc = [str(a).strip() for a in (params.get("cc") or []) if str(a).strip()]
        if len(cc) > 10 or not all(_EMAIL.match(a) for a in cc):
            raise GoogleConnectorError("Cc needs valid email addresses (at most ten).")
        reply_to = str(params.get("reply_to") or "").strip()
        if reply_to and not re.fullmatch(r"[A-Za-z0-9_-]{4,200}", reply_to):
            raise GoogleConnectorError("To reply, use the message id you got from read_email.")
        subject = _clip(params.get("subject"), 200)
        body = str(params.get("body") or "").strip()
        if not subject or not body or len(body) > 20_000:
            raise GoogleConnectorError("The email needs a subject and a body under 20,000 characters.")
        return {"to": to, "subject": subject, "body": body, **({"cc": cc} if cc else {}), **({"reply_to": reply_to} if reply_to else {})}
    if action == "calendar.create":
        summary = _clip(params.get("summary"), 200)
        try:
            start = datetime.fromisoformat(str(params.get("start")))
            end = datetime.fromisoformat(str(params.get("end")))
        except ValueError as exc:
            raise GoogleConnectorError("The event needs ISO start and end times, for example 2026-12-03T10:00:00+05:00.") from exc
        if not summary or end <= start or end - start > timedelta(days=7) or start.tzinfo is None:
            raise GoogleConnectorError("The event needs a title, a time zone, and an end after its start (at most seven days).")
        attendees = [str(a).strip() for a in (params.get("attendees") or []) if str(a).strip()]
        if len(attendees) > 50 or not all(_EMAIL.match(a) for a in attendees):
            raise GoogleConnectorError("Event attendees must be valid email addresses (at most 50).")
        return {"summary": summary, "start": start.isoformat(), "end": end.isoformat(),
                "attendees": attendees, "description": _clip(params.get("description"), 2000)}
    raise GoogleConnectorError(f"Unknown Google action {action}.")


def execute_action(db: Session, username: str, action: str, params: dict[str, Any], *, session=None) -> dict[str, Any]:
    """Perform an approved write and return Google's own identifiers as proof."""
    session = session or requests
    params = validate_action(action, params)
    row = _installation(db, username)
    _require_capability(row, action)
    token = _access_token(db, row, session=session)
    if action == "gmail.send":
        message = EmailMessage()
        message["To"] = ", ".join(params["to"])
        if params.get("cc"):
            message["Cc"] = ", ".join(params["cc"])
        message["Subject"] = params["subject"]
        payload: dict[str, str] = {}
        if params.get("reply_to"):
            from app.services.google_reading import reply_context

            context = reply_context(db, username, params["reply_to"], session=session)
            if context["in_reply_to"]:
                message["In-Reply-To"] = context["in_reply_to"]
                message["References"] = context["references"]
            if context["thread_id"]:
                payload["threadId"] = context["thread_id"]
        message.set_content(params["body"])
        payload["raw"] = base64.urlsafe_b64encode(message.as_bytes()).decode()
        sent = _json(session.post(f"{GMAIL}/messages/send", timeout=TIMEOUT, headers=_headers(token), json=payload),
                     "sending the email")
        if not sent.get("id"):
            raise GoogleConnectorError("Google did not confirm the email was sent.")
        _audit(db, username, "CONNECTOR_ACTION", action=action, provider_id=sent.get("id"), recipients=len(params["to"]))
        db.commit()
        return {"connector": CONNECTOR_ID, "action": action, "message_id": sent["id"],
                "thread_id": sent.get("threadId"), "to": params["to"], "subject": params["subject"]}
    event = _json(session.post(CALENDAR, timeout=TIMEOUT, headers=_headers(token), params={"sendUpdates": "all"}, json={
        "summary": params["summary"], "description": params["description"],
        "start": {"dateTime": params["start"]}, "end": {"dateTime": params["end"]},
        "attendees": [{"email": a} for a in params["attendees"]],
    }), "creating the calendar event")
    if not event.get("id"):
        raise GoogleConnectorError("Google did not confirm the event was created.")
    _audit(db, username, "CONNECTOR_ACTION", action=action, provider_id=event.get("id"), attendees=len(params["attendees"]))
    db.commit()
    return {"connector": CONNECTOR_ID, "action": action, "event_id": event["id"], "html_link": event.get("htmlLink"),
            "summary": params["summary"], "start": params["start"], "end": params["end"]}
