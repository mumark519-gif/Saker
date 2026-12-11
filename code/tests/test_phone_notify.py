"""Saker Code tells the person's phone (through Saker Work) when an agent needs them or finishes."""
import asyncio

from app.agent import engine
from app.services import phone_notify
from test_agent_subagents import _reply, _task


def test_finished_and_waiting_tasks_reach_the_phone(auth_client, monkeypatch):
    from app.db import SessionLocal
    from app.models import AgentTaskStatus

    sent = []
    settings = type("S", (), {"saker_work_url": "https://work.example", "saker_internal_token": "t" * 40})()
    monkeypatch.setattr(phone_notify, "get_settings", lambda: settings)
    monkeypatch.setattr(phone_notify.httpx, "post", lambda url, json, headers, timeout: sent.append((url, json, headers)))
    inline = type("Threads", (), {"Thread": staticmethod(lambda target, args, **_: type("T", (), {"start": lambda self: target(*args)})())})
    monkeypatch.setattr(phone_notify, "threading", inline)

    task_id = _task("Explain the project", "ask")

    async def answer(model_id, messages, tools=None):
        return _reply("It's a small shop.")

    monkeypatch.setattr(engine, "complete_with_fallback", answer)
    monkeypatch.setattr(engine, "debit_usage", lambda *a, **k: None, raising=False)
    with SessionLocal() as db:
        done = asyncio.run(engine.run_agent_task(db, task_id))
        assert done.status == AgentTaskStatus.completed, done.error
    url, body, headers = sent[-1]
    assert url == "https://work.example/api/internal/notify" and headers == {"X-Saker-Internal-Token": "t" * 40}
    assert body["kind"] == "code_done" and body["title"] == "Saker Code finished" and "Explain the project" in body["message"]
    assert body["path"].startswith("/app/agents/") and "@" in body["email"]

    # Waiting for approval also reaches the phone, with the command.
    from app.models import AgentTask

    with SessionLocal() as db:
        phone_notify.send(db, db.get(AgentTask, task_id), "code_needs_you", detail="rm -rf build")
    assert sent[-1][1]["kind"] == "code_needs_you" and "rm -rf build" in sent[-1][1]["message"]
    assert sent[-1][1]["title"] == "Saker Code needs your OK"

def test_nothing_is_sent_when_saker_work_isnt_linked(monkeypatch):
    settings = type("S", (), {"saker_work_url": "", "saker_internal_token": ""})()
    monkeypatch.setattr(phone_notify, "get_settings", lambda: settings)
    assert not phone_notify.configured()
