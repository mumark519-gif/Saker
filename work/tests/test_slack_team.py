"""Saker in Slack: add it to a workspace, mention it, get the answer in the thread."""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qs, urlparse

import pytest
from auth_support import _auth

from app.database import SessionLocal
from app.models import SlackInstall, SlackLink, SlackThread, WorkJob
from app.services import agent_loop, slack_team


class FakeSlack:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.thread: list[dict] = []

    def __call__(self, method, token, payload):
        self.calls.append((method, payload))
        if method == "oauth.v2.access":
            return {"ok": True, "access_token": "xoxb-test", "bot_user_id": "UBOT",
                    "team": {"id": "T1", "name": "Falcon HQ"}, "authed_user": {"id": "UOWNER"}}
        if method == "conversations.replies":
            return {"ok": True, "messages": self.thread}
        return {"ok": True}

    def posts(self):
        return [p["text"] for m, p in self.calls if m == "chat.postMessage"]


@pytest.fixture
def slack(monkeypatch):
    for key, value in {"SLACK_CLIENT_ID": "cid", "SLACK_CLIENT_SECRET": "csecret", "SLACK_SIGNING_SECRET": "ssecret"}.items():
        monkeypatch.setenv(key, value)
    fake = FakeSlack()
    slack_team.use_api(fake)
    yield fake
    slack_team.use_api(None)


def _install(client, slack):
    username, headers = _auth(client)
    url = client.post("/api/v1/slack/install", headers=headers).json()["url"]
    state = parse_qs(urlparse(url).query)["state"][0]
    done = client.get(f"/api/v1/slack/oauth/callback?code=abc&state={state}", follow_redirects=False)
    assert done.status_code == 302 and "slack=added" in done.headers["location"]
    return username, headers


def _mention(text, user="UOWNER", ts="100.1", thread_ts=None):
    event = {"type": "app_mention", "user": user, "text": f"<@UBOT> {text}", "channel": "C1", "ts": ts}
    if thread_ts:
        event["thread_ts"] = thread_ts
    return {"type": "event_callback", "team_id": "T1", "event": event}


def test_add_to_slack_then_mention_runs_a_task_and_answers_in_the_thread(client, slack):
    username, headers = _install(client, slack)
    status = client.get("/api/v1/slack", headers=headers).json()
    assert status["available"] and status["workspaces"][0]["team"] == "Falcon HQ"
    db = SessionLocal()
    try:
        row = db.query(SlackInstall).filter(SlackInstall.team_id == "T1").one()
        assert row.bot_token != "xoxb-test"  # stored encrypted

        slack.thread = [{"ts": "99.0", "user": "UAMNA", "text": "Our launch is on Friday"},
                        {"ts": "100.1", "user": "UOWNER", "text": "<@UBOT> what day is launch?"}]
        slack_team.handle_event(db, _mention("what day is launch?", thread_ts="99.0"))
        thread = db.query(SlackThread).one()
        job = db.get(WorkJob, thread.job_id)
        assert job.username == username and job.title.startswith("Slack · what day is launch?")
        assert "<@UAMNA>: Our launch is on Friday" in job.goal and "<@UBOT>" not in job.goal
        assert ("reactions.add", {"channel": "C1", "timestamp": "100.1", "name": "eyes"}) in slack.calls

        assert slack_team.deliver(db) == 0  # still working: nothing posted
        agent = agent_loop.state(job)
        agent_loop._add(agent, {"type": "text", "text": "Launch is on **Friday**. See [the plan](https://x.test/p)."})
        agent_loop._save(db, job, agent, status="completed")
        assert slack_team.deliver(db) == 1
        answer = slack.posts()[-1]
        assert answer.startswith("Launch is on *Friday*. See <https://x.test/p|the plan>.") and "Open in Saker" in answer
        assert slack_team.deliver(db) == 0  # posted once

        # A follow-up in the same thread continues the same task.
        slack_team.handle_event(db, _mention("and the time?", ts="101.0", thread_ts="99.0"))
        db.refresh(job)
        assert job.status == "pending" and db.query(SlackThread).count() == 1
        assert agent_loop.state(job)["messages"][-1]["content"] == "and the time?"
    finally:
        db.close()


def test_people_who_arent_linked_get_a_link_and_can_connect(client, slack):
    _install(client, slack)
    db = SessionLocal()
    try:
        slack_team.handle_event(db, _mention("help me", user="USTRANGER"))
        assert db.query(WorkJob).filter(WorkJob.title.like("Slack ·%")).count() == 0
        text = slack.posts()[-1]
        assert "Connect your account" in text
        token = text.split("slack?link=", 1)[1].split("|", 1)[0]
    finally:
        db.close()
    other, headers = _auth(client)
    linked = client.post("/api/v1/slack/link", headers=headers, json={"token": token})
    assert linked.status_code == 200 and linked.json()["team"] == "Falcon HQ"
    assert client.post("/api/v1/slack/link", headers=headers, json={"token": token[:-3] + "abc"}).status_code == 410
    db = SessionLocal()
    try:
        assert db.query(SlackLink).filter(SlackLink.slack_user_id == "USTRANGER").one().username == other
        slack_team.handle_event(db, _mention("help me", user="USTRANGER", ts="200.0"))
        assert db.get(WorkJob, db.query(SlackThread).one().job_id).username == other
    finally:
        db.close()


def test_events_need_slacks_signature(client, slack):
    body = json.dumps({"type": "url_verification", "challenge": "c123"}).encode()
    stamp = str(int(time.time()))
    good = "v0=" + hmac.new(b"ssecret", f"v0:{stamp}:".encode() + body, hashlib.sha256).hexdigest()
    headers = {"X-Slack-Request-Timestamp": stamp, "Content-Type": "application/json"}
    assert client.post("/api/v1/slack/events", content=body, headers={**headers, "X-Slack-Signature": good}).json() == {"challenge": "c123"}
    assert client.post("/api/v1/slack/events", content=body, headers={**headers, "X-Slack-Signature": "v0=bad"}).status_code == 401
    old = str(int(time.time()) - 600)
    stale = "v0=" + hmac.new(b"ssecret", f"v0:{old}:".encode() + body, hashlib.sha256).hexdigest()
    assert client.post("/api/v1/slack/events", content=body,
                       headers={"X-Slack-Request-Timestamp": old, "X-Slack-Signature": stale}).status_code == 401


def test_removing_slack_forgets_the_workspace(client, slack):
    _, headers = _install(client, slack)
    install_id = client.get("/api/v1/slack", headers=headers).json()["workspaces"][0]["id"]
    assert client.delete(f"/api/v1/slack/{install_id}", headers=headers).json() == {"ok": True}
    assert client.get("/api/v1/slack", headers=headers).json()["workspaces"] == []


def test_markdown_becomes_slack_format():
    assert slack_team.to_slack("## Plan\n- **one**\n* two") == "*Plan*\n• *one*\n• two"


def test_follow_up_suggestions_and_sources_read_well_in_slack():
    answer = ("Post Reels daily [1](https://example.com/a).\n\n"
              "```followups\n- What should my first Reel show?\n- Can you write a caption?\n```")
    assert slack_team.to_slack(answer) == "Post Reels daily <https://example.com/a|[1]>."
