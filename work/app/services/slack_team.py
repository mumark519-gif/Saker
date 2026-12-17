"""Saker in Slack, like Claude in Slack: mention @Saker in a channel (or message it directly) and it works on the
request as a normal Saker task, then answers in the thread.

- Install: Settings → Slack → Add to Slack (OAuth v2). The bot token is stored encrypted.
- People: whoever added Saker is linked at once. Anyone else in the workspace gets a one-time link to connect their
  own Saker account, so every task runs on its owner's plan and sees only their projects and memory.
- Threads: one thread is one Saker task. A follow-up in the thread continues it, with what was said so far.
- Answers: the scheduler posts the answer (or the question Saker needs answered, or the OK it needs) back in the
  thread, with a link to open the task in Saker.

Needs SLACK_CLIENT_ID, SLACK_CLIENT_SECRET and SLACK_SIGNING_SECRET (see deploy/slack-app-manifest.yml).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import urlencode
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.settings import settings
from app.models import Project, SlackInstall, SlackLink, SlackThread, WorkJob

log = logging.getLogger(__name__)

SCOPES = ("app_mentions:read,chat:write,channels:history,groups:history,im:history,im:read,im:write,"
          "mpim:history,reactions:write,users:read")
STATE_SECONDS = 15 * 60
LINK_SECONDS = 24 * 60 * 60
MAX_POST = 3800
THREAD_CONTEXT = 20
DONE = {"completed", "failed", "cancelled", "waiting_input", "waiting_approval"}

# The Slack Web API. Tests replace it: (method, token, payload) -> response dict.
Api = Callable[[str, str | None, dict], dict]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def configured() -> bool:
    return all(os.getenv(k) for k in ("SLACK_CLIENT_ID", "SLACK_CLIENT_SECRET", "SLACK_SIGNING_SECRET"))


def _web(method: str, token: str | None, payload: dict) -> dict:
    import httpx

    headers = {"Authorization": f"Bearer {token}"} if token else {}
    if method in {"oauth.v2.access", "conversations.replies", "users.info"}:
        response = httpx.post(f"https://slack.com/api/{method}", data=payload, headers=headers, timeout=15)
    else:
        response = httpx.post(f"https://slack.com/api/{method}", json=payload,
                              headers={**headers, "Content-Type": "application/json; charset=utf-8"}, timeout=15)
    return response.json()


_api: Api = _web


def use_api(api: Api | None) -> None:
    """Tests: send Slack calls somewhere else (None puts the real API back)."""
    global _api
    _api = api or _web


def _call(method: str, token: str | None, **payload: Any) -> dict:
    try:
        reply = _api(method, token, payload)
    except Exception as exc:  # noqa: BLE001 - Slack being down must never break a task
        log.warning("Slack %s failed (%s)", method, type(exc).__name__)
        return {"ok": False, "error": "unreachable"}
    if not reply.get("ok"):
        log.info("Slack %s: %s", method, reply.get("error"))
    return reply


# ------------------------------------------------------------------ signing (our own state and link tokens)

def _sign(text: str) -> str:
    digest = hmac.new(settings.secret_key.encode(), f"slack:{text}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest[:18]).decode().rstrip("=")


def _token(parts: list[str], seconds: int) -> str:
    body = ".".join([*parts, str(int(time.time()) + seconds)])
    return base64.urlsafe_b64encode(body.encode()).decode().rstrip("=") + "." + _sign(body)


def _read_token(token: str, count: int) -> list[str] | None:
    try:
        encoded, signature = token.rsplit(".", 1)
        body = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode()
    except (ValueError, UnicodeDecodeError):
        return None
    if not hmac.compare_digest(signature, _sign(body)):
        return None
    parts = body.split(".")
    if len(parts) != count + 1 or not parts[-1].isdigit() or int(parts[-1]) < time.time():
        return None
    return parts[:-1]


def verify_request(body: bytes, timestamp: str | None, signature: str | None, *, now: float | None = None) -> bool:
    """Slack's request signature (v0), and no older than five minutes."""
    secret = os.getenv("SLACK_SIGNING_SECRET", "")
    if not secret or not timestamp or not signature or not timestamp.isdigit():
        return False
    if abs((now or time.time()) - int(timestamp)) > 300:
        return False
    expected = "v0=" + hmac.new(secret.encode(), f"v0:{timestamp}:".encode() + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


# ------------------------------------------------------------------ install

def _redirect_uri() -> str:
    return f"{settings.public_base_url.rstrip('/')}/api/v1/slack/oauth/callback"


def install_url(username: str) -> str:
    query = {"client_id": os.getenv("SLACK_CLIENT_ID", ""), "scope": SCOPES, "redirect_uri": _redirect_uri(),
             "state": _token(["install", username], STATE_SECONDS)}
    return "https://slack.com/oauth/v2/authorize?" + urlencode(query)


def finish_install(db: Session, code: str, state: str) -> SlackInstall:
    from app.services.security_service import encrypt_secret

    parts = _read_token(state, 2)
    if not parts or parts[0] != "install":
        raise ValueError("That Slack link has expired. Start again from Settings.")
    username = parts[1]
    reply = _call("oauth.v2.access", None, code=code, redirect_uri=_redirect_uri(),
                  client_id=os.getenv("SLACK_CLIENT_ID", ""), client_secret=os.getenv("SLACK_CLIENT_SECRET", ""))
    if not reply.get("ok") or not reply.get("access_token"):
        raise ValueError("Slack didn't finish adding Saker. Try again.")
    team = reply.get("team") or {}
    row = db.query(SlackInstall).filter(SlackInstall.team_id == team.get("id")).first()
    if row is not None and row.username != username:
        raise ValueError("Saker is already in this Slack workspace, added by someone else.")
    if row is None:
        row = SlackInstall(id=uuid4().hex, team_id=team.get("id"), username=username)
        db.add(row)
    row.team_name = (team.get("name") or "Slack")[:200]
    row.bot_user_id = reply.get("bot_user_id") or ""
    row.bot_token = encrypt_secret(reply["access_token"])
    installer = (reply.get("authed_user") or {}).get("id")
    if installer:
        _link(db, row.team_id, installer, username)
    db.commit()
    return row


def _link(db: Session, team_id: str, slack_user: str, username: str) -> None:
    link = db.query(SlackLink).filter(SlackLink.team_id == team_id, SlackLink.slack_user_id == slack_user).first()
    if link is None:
        db.add(SlackLink(id=uuid4().hex, team_id=team_id, slack_user_id=slack_user, username=username))
    else:
        link.username = username


def installs(db: Session, username: str) -> list[dict]:
    rows = db.query(SlackInstall).filter(SlackInstall.username == username).order_by(SlackInstall.created_at).all()
    return [{"id": r.id, "team": r.team_name, "project_id": r.project_id,
             "people": db.query(SlackLink).filter(SlackLink.team_id == r.team_id).count()} for r in rows]


def set_project(db: Session, username: str, install_id: str, project_id: str | None) -> None:
    row = db.query(SlackInstall).filter(SlackInstall.id == install_id, SlackInstall.username == username).first()
    if row is None:
        raise LookupError("Not found")
    if project_id and not db.query(Project).filter(Project.id == project_id, Project.username == username).first():
        raise LookupError("Project not found")
    row.project_id = project_id or None
    db.commit()


def remove(db: Session, username: str, install_id: str) -> None:
    from app.services.security_service import decrypt_secret

    row = db.query(SlackInstall).filter(SlackInstall.id == install_id, SlackInstall.username == username).first()
    if row is None:
        raise LookupError("Not found")
    try:
        _call("auth.revoke", decrypt_secret(row.bot_token))
    except Exception:  # noqa: BLE001 - removing it here matters more
        pass
    db.query(SlackLink).filter(SlackLink.team_id == row.team_id).delete()
    db.query(SlackThread).filter(SlackThread.team_id == row.team_id).delete()
    db.delete(row)
    db.commit()


def link_account(db: Session, username: str, token: str) -> str:
    """Someone in the workspace opened their link while signed in to Saker: their mentions now run as them."""
    parts = _read_token(token, 3)
    if not parts or parts[0] != "link":
        raise ValueError("This link has expired. Mention @Saker in Slack again for a new one.")
    _, team_id, slack_user = parts
    row = db.query(SlackInstall).filter(SlackInstall.team_id == team_id).first()
    if row is None:
        raise ValueError("Saker isn't in that Slack workspace any more.")
    _link(db, team_id, slack_user, username)
    db.commit()
    return row.team_name


# ------------------------------------------------------------------ events

def _bot_token(row: SlackInstall) -> str:
    from app.services.security_service import decrypt_secret

    return decrypt_secret(row.bot_token)


def _post(token: str, channel: str, thread_ts: str, text: str) -> None:
    _call("chat.postMessage", token, channel=channel, thread_ts=thread_ts, text=text, unfurl_links=False,
          unfurl_media=False)


def _task_url(job_id: str) -> str:
    return f"{settings.public_base_url.rstrip('/')}/#/run/{job_id}"


def _clean(text: str, bot_user: str) -> str:
    text = re.sub(rf"<@{re.escape(bot_user)}(\|[^>]*)?>", "", text or "")
    text = re.sub(r"<(https?://[^|>]+)\|([^>]+)>", r"\2 (\1)", text)
    text = re.sub(r"<(https?://[^>]+)>", r"\1", text)
    return text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&").strip()


def _thread_so_far(token: str, channel: str, thread_ts: str, upto: str, bot_user: str) -> str:
    reply = _call("conversations.replies", token, channel=channel, ts=thread_ts, limit=THREAD_CONTEXT + 1)
    lines = []
    for message in (reply.get("messages") or [])[-(THREAD_CONTEXT + 1):]:
        if message.get("ts") == upto:
            continue
        who = "Saker" if message.get("user") == bot_user or message.get("bot_id") else f"<@{message.get('user', '?')}>"
        text = _clean(message.get("text", ""), bot_user)
        if text:
            lines.append(f"{who}: {text[:1500]}")
    return "\n".join(lines)


def _project_for(db: Session, install: SlackInstall, username: str) -> str:
    if install.project_id and install.username == username:
        if db.query(Project).filter(Project.id == install.project_id, Project.username == username).first():
            return install.project_id
    from app.services.chrome_link import _panel_project

    return _panel_project(db, username)


def handle_event(db: Session, payload: dict) -> None:
    """An event Slack sent (already verified): a mention, or a direct message to Saker."""
    event = payload.get("event") or {}
    kind = event.get("type")
    is_dm = kind == "message" and event.get("channel_type") == "im"
    if kind != "app_mention" and not is_dm:
        return
    if event.get("bot_id") or event.get("subtype"):
        return  # Saker's own messages, edits, joins
    install = db.query(SlackInstall).filter(SlackInstall.team_id == payload.get("team_id")).first()
    if install is None:
        return
    token = _bot_token(install)
    channel, ts, user = event.get("channel"), event.get("ts"), event.get("user")
    if not channel or not ts or not user:
        return
    thread_ts = event.get("thread_ts") or ts
    text = _clean(event.get("text", ""), install.bot_user_id)
    link = db.query(SlackLink).filter(SlackLink.team_id == install.team_id, SlackLink.slack_user_id == user).first()
    if link is None:
        url = f"{settings.public_base_url.rstrip('/')}/#/settings/slack?link={_token(['link', install.team_id, user], LINK_SECONDS)}"
        _post(token, channel, thread_ts, f"Hi <@{user}>! To ask Saker for things here, connect your Saker account first: "
                                         f"<{url}|Connect your account>. Then mention me again.")
        return
    if not text:
        _post(token, channel, thread_ts, "What would you like me to do? Mention me with a task, like "
                                         "\"@Saker summarize this thread\".")
        return
    from app.services import agent_loop, work_usage

    thread = (db.query(SlackThread)
              .filter(SlackThread.team_id == install.team_id, SlackThread.channel == channel, SlackThread.thread_ts == thread_ts)
              .first())
    job = db.get(WorkJob, thread.job_id) if thread else None
    if job is not None and job.username != link.username:
        job = None  # someone else's task: start their own in the same thread
    try:
        work_usage.require_task_available(db, link.username)
    except PermissionError:
        _post(token, channel, thread_ts, "You've reached your Saker usage limit for now. It resets on its own, or you "
                                         f"can add more in Saker: <{settings.public_base_url.rstrip('/')}/#/settings|Settings>.")
        return
    if job is not None:
        if job.status in {"running", "pending"}:
            _post(token, channel, thread_ts, "I'm still working on the last message here. Ask again once I've answered.")
            return
        if job.status == "waiting_approval":
            _post(token, channel, thread_ts, f"I'm waiting for your OK on a step first: <{_task_url(job.id)}|open it in Saker>.")
            return
        agent_loop.reply(db, job, text)
    else:
        context = _thread_so_far(token, channel, thread_ts, ts, install.bot_user_id) if thread_ts != ts else ""
        goal = text + (f"\n\n(Asked in a Slack thread. What was said before, oldest first:\n{context})" if context else "")
        goal += ("\n\n(Your answer is posted back in Slack: keep it short and plain, short paragraphs or a few bullets, "
                 "no tables.)")
        job = agent_loop.create(db, link.username, _project_for(db, install, link.username), goal,
                                title=f"Slack · {text.splitlines()[0][:120]}")
        if thread is None:
            thread = SlackThread(id=uuid4().hex, team_id=install.team_id, channel=channel, thread_ts=thread_ts,
                                 job_id=job.id, username=link.username)
            db.add(thread)
        else:
            thread.job_id, thread.username = job.id, link.username
    thread.asked_ts = ts
    thread.updated_at = _now()
    db.commit()
    _call("reactions.add", token, channel=channel, timestamp=ts, name="eyes")


# ------------------------------------------------------------------ answers back to Slack

def to_slack(markdown: str) -> str:
    """Saker's Markdown in Slack's own format (mrkdwn)."""
    text = markdown or ""
    # Suggested follow-up questions are buttons in Saker; in Slack people just reply in the thread.
    text = re.sub(r"```followups\s*\n[\s\S]*?(```|$)\s*$", "", text.rstrip()).rstrip()
    text = re.sub(r"\[(\d{1,2})\]\((https?://[^\s)]+)\)", r"<\2|[\1]>", text)  # numbered sources
    text = re.sub(r"```[a-zA-Z0-9_-]*\n", "```\n", text)
    text = re.sub(r"^#{1,6}\s+(.+)$", r"*\1*", text, flags=re.M)
    text = re.sub(r"\*\*(.+?)\*\*", r"*\1*", text)
    text = re.sub(r"(?<![\w*])__(.+?)__(?![\w*])", r"*\1*", text)
    text = re.sub(r"!\[([^\]]*)\]\((https?://[^)\s]+)\)", r"<\2|\1>", text)
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r"<\2|\1>", text)
    text = re.sub(r"^(\s*)[-*]\s+", r"\1• ", text, flags=re.M)
    text = re.sub(r"~~(.+?)~~", r"~\1~", text)
    return text.strip()


def _answer_text(job: WorkJob) -> str:
    from app.services import agent_loop

    agent = agent_loop.state(job)
    entry_id = (agent.get("pending") or {}).get("entry")
    waiting = next((e for e in agent.get("transcript", []) if e.get("id") == entry_id), {}) if entry_id else {}
    open_it = f"\n\n<{_task_url(job.id)}|Open in Saker>"
    if job.status == "completed":
        body = to_slack(agent_loop.latest_answer(agent)) or "Done."
    elif job.status == "waiting_input":
        question = (waiting.get("text") or agent_loop.latest_answer(agent) or "").strip()
        body = to_slack(question) or "I have a question before I go on."
        open_it = f"\n\n_Reply in this thread to answer._ <{_task_url(job.id)}|Open in Saker>"
    elif job.status == "waiting_approval":
        label = (waiting.get("label") or "").strip()
        body = f"I need your OK for this step: {label}" if label else "I need your OK before I go on."
        open_it = f" <{_task_url(job.id)}|Approve it in Saker>"
    elif job.status == "cancelled":
        body = "This task was stopped."
    else:
        body = "I couldn't finish this one. Open it in Saker to see what happened or try again."
    if len(body) > MAX_POST:
        body = body[:MAX_POST].rsplit("\n", 1)[0] + "\n…"
        open_it = f"\n\n<{_task_url(job.id)}|Read the rest in Saker>"
    return body + open_it


def deliver(db: Session) -> int:
    """Scheduler: post answers for threads whose task finished (or now needs an answer or an OK)."""
    sent = 0
    for thread in db.query(SlackThread).filter(SlackThread.asked_ts.is_not(None)).limit(200).all():
        job = db.get(WorkJob, thread.job_id)
        if job is None:
            thread.asked_ts = None
            continue
        if job.status not in DONE:
            continue
        install = db.query(SlackInstall).filter(SlackInstall.team_id == thread.team_id).first()
        asked, thread.asked_ts, thread.updated_at = thread.asked_ts, None, _now()
        db.commit()  # mark first, so a slow Slack never makes the same answer post twice
        if install is None:
            continue
        token = _bot_token(install)
        _post(token, thread.channel, thread.thread_ts, _answer_text(job))
        _call("reactions.remove", token, channel=thread.channel, timestamp=asked, name="eyes")
        if job.status == "completed":
            _call("reactions.add", token, channel=thread.channel, timestamp=asked, name="white_check_mark")
        sent += 1
    db.commit()
    return sent


def describe_setup() -> dict:
    return {"configured": configured()}


def json_body(raw: bytes) -> dict:
    try:
        data = json.loads(raw or b"{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}
