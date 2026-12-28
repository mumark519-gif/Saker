"""Claude's own turn (thinking, text, tool calls) goes back unchanged on the next step, with each tool result paired to
its call by id. Other models, shortened steps and changed tool lists fall back to the text form."""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from app.agent import engine, subagents
from app.ai import adapters
from app.ai.adapters import CompletionResult
from app.services.files import ensure_seed_files

TOOLS = [{"type": "function", "function": {"name": "read_file", "description": "Read a file",
                                            "parameters": {"type": "object", "properties": {"path": {"type": "string"}}}}}]
NAMES = {"read_file"}


def _native(model: str = "claude-opus-5-5") -> dict:
    return {"provider": "anthropic", "model": model, "content": [
        {"type": "thinking", "thinking": "The README will say what this is.", "signature": "sig-1"},
        {"type": "text", "text": "Let me look."},
        {"type": "tool_use", "id": "toolu_1", "name": "read_file", "input": {"path": "README.md"}},
    ]}


def _history(native: dict | None, note: str = "") -> list[dict]:
    turn, results = engine._results_turn("Let me look.", [{"name": "read_file", "args": {"path": "README.md"}, "id": "toolu_1"}],
                                         [{"name": "read_file", "result": {"ok": True, "content": "# Demo"}}], native, note)
    return [{"role": "system", "content": "sys"}, {"role": "user", "content": "What is this?"}, turn, results]


@pytest.fixture(autouse=True)
def _keep_on(monkeypatch):
    monkeypatch.delenv("SAKER_KEEP_THINKING", raising=False)
    monkeypatch.setattr(adapters, "_thinking_paused_until", 0.0)


def test_claude_turn_goes_back_unchanged_with_results_paired():
    out = adapters._anthropic_messages(_history(_native(), note="You're repeating a step."), tool_names=NAMES,
                                       model="claude-opus-5-5", thinking=True)
    assert [m["role"] for m in out] == ["user", "assistant", "user"]
    assert out[1]["content"] == _native()["content"]  # thinking with its signature, text, tool call: unchanged
    results = out[2]["content"]
    assert results[0]["type"] == "tool_result" and results[0]["tool_use_id"] == "toolu_1"
    assert json.loads(results[0]["content"])["result"]["content"] == "# Demo"
    assert results[-1]["type"] == "text" and "You're repeating a step." in results[-1]["text"]


def test_thinking_only_to_the_same_model_and_only_when_on():
    other = adapters._anthropic_messages(_history(_native()), tool_names=NAMES, model="claude-sonnet-5-6", thinking=True)
    off = adapters._anthropic_messages(_history(_native()), tool_names=NAMES, model="claude-opus-5-5", thinking=False)
    for out in (other, off):
        assert [b["type"] for b in out[1]["content"]] == ["text", "tool_use"]  # tool calls still paired
        assert out[2]["content"][0]["type"] == "tool_result"


def test_text_form_when_tools_changed_shortened_or_not_claude():
    text_only = ["user", "assistant", "user"]
    gone = adapters._anthropic_messages(_history(_native()), tool_names={"write_file"}, model="claude-opus-5-5", thinking=True)
    history = _history(_native())
    history[3]["_compacted"] = True
    shortened = adapters._anthropic_messages(history, tool_names=NAMES, model="claude-opus-5-5", thinking=True)
    none = adapters._anthropic_messages(_history(None), tool_names=NAMES, model="claude-opus-5-5", thinking=True)
    for out in (gone, shortened, none):
        assert [m["role"] for m in out] == text_only
        assert isinstance(out[1]["content"], str) and "(I called these tools:" in out[1]["content"]
        assert isinstance(out[2]["content"], str) and "Tool results (JSON)" in out[2]["content"]
    # Other providers only ever read text.
    openai = adapters._openai_messages([m for m in _history(_native())])
    assert all(set(m) == {"role", "content"} and isinstance(m["content"], str) for m in openai)


def test_unanswered_or_unnamed_calls_stay_text():
    calls = [{"name": "read_file", "args": {}, "id": "a"}, {"name": "read_file", "args": {}, "id": "b"}]
    turn, results = engine._results_turn("", calls, [{"name": "read_file", "result": {}}], _native())
    assert "_native" not in turn and "_results" not in results
    turn, results = engine._results_turn("", [{"name": "read_file", "args": {}}], [{"name": "read_file", "result": {}}], _native())
    assert "_native" not in turn


def test_compaction_drops_native_form(monkeypatch):
    monkeypatch.setattr(subagents, "COMPACT_AT_CHARS", 10)
    history = _history(_native()) + [{"role": "assistant", "content": "x" * 3000}] * 10
    history[2]["content"] += "y" * 3000
    history[3]["content"] += "z" * 3000
    assert subagents.compact(history)
    assert "_native" not in history[2] and "_results" not in history[3]


class _Transport(httpx.AsyncBaseTransport):
    def __init__(self, replies):
        self.replies = list(replies)
        self.requests: list[httpx.Request] = []

    async def handle_async_request(self, request):
        self.requests.append(request)
        status, body = self.replies.pop(0)
        return httpx.Response(status, json=body, request=request)


def _reply():
    return {"content": [
        {"type": "thinking", "thinking": "Check the tests next.", "signature": "sig-2"},
        {"type": "tool_use", "id": "toolu_2", "name": "read_file", "input": {"path": "tests/a.py"}},
    ], "stop_reason": "tool_use", "usage": {"input_tokens": 10, "output_tokens": 5}}


def _patch_http(monkeypatch, transport):
    real = httpx.AsyncClient
    monkeypatch.setattr(adapters.httpx, "AsyncClient", lambda **kw: real(transport=transport, **kw))
    monkeypatch.setattr(adapters, "provider_key", lambda _p: "test-key")


def test_request_keeps_thinking_and_returns_native_turn(monkeypatch):
    transport = _Transport([(200, _reply())])
    _patch_http(monkeypatch, transport)
    result = asyncio.run(adapters._anthropic_chat("anthropic:claude-opus-5-5", "claude-opus-5-5", _history(_native()), 0.2,
                                                  tools=TOOLS))
    sent = json.loads(transport.requests[0].content)
    assert transport.requests[0].headers["anthropic-beta"] == adapters.THINKING_BETA
    assert sent["thinking"]["block_binding"]["prefix_mismatch_behavior"] == "drop_block"
    assert sent["messages"][1]["content"][0] == {"type": "thinking", "thinking": "The README will say what this is.",
                                                 "signature": "sig-1"}
    assert result.tool_calls == [{"name": "read_file", "args": {"path": "tests/a.py"}, "id": "toolu_2"}]
    assert result.native and [b["type"] for b in result.native["content"]] == ["thinking", "tool_use"]


def test_refused_thinking_is_resent_without_it_and_paused(monkeypatch):
    transport = _Transport([(400, {"error": {"message": "thinking block signature is invalid"}}), (200, _reply())])
    _patch_http(monkeypatch, transport)
    result = asyncio.run(adapters._anthropic_chat("anthropic:claude-opus-5-5", "claude-opus-5-5", _history(_native()), 0.2,
                                                  tools=TOOLS))
    retry = json.loads(transport.requests[1].content)
    assert "thinking" not in retry and "anthropic-beta" not in transport.requests[1].headers
    assert [b["type"] for b in retry["messages"][1]["content"]] == ["text", "tool_use"]
    assert result.tool_calls and not adapters.keeps_thinking()


def test_switch_off(monkeypatch):
    monkeypatch.setenv("SAKER_KEEP_THINKING", "0")
    assert not adapters.keeps_thinking()


def test_agent_loop_sends_claudes_turn_back(auth_client, monkeypatch):
    from app.db import SessionLocal
    from app.models import AgentSurface, AgentTask, AgentTaskStatus, Project, User

    with SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        project = Project(owner_id=user.id, name="Kept", description="")
        db.add(project)
        db.commit()
        db.refresh(project)
        ensure_seed_files(project.id, "Kept")
        task = AgentTask(user_id=user.id, project_id=project.id, surface=AgentSurface.agent, goal="What's in the README?",
                         status=AgentTaskStatus.queued, model_id="anthropic:claude-opus-5-5", context={"mode": "ask"}, cloud=True)
        db.add(task)
        db.commit()
        task_id = task.id

    native = _native()
    native["content"][-1]["id"] = "toolu_9"
    replies = iter([
        CompletionResult(text="Let me look.", model_id="m", tokens_in=1, tokens_out=1, provider="anthropic",
                         tool_calls=[{"name": "read_file", "args": {"path": "README.md"}, "id": "toolu_9"}], native=native),
        CompletionResult(text="It's a demo project.", model_id="m", tokens_in=1, tokens_out=1, provider="anthropic"),
    ])
    sent = []

    async def fake_complete(model_id, messages, tools=None):
        sent.append([dict(m) for m in messages])
        return next(replies)

    monkeypatch.setattr(engine, "complete_with_fallback", fake_complete)
    monkeypatch.setattr(engine, "debit_usage", lambda *a, **k: None, raising=False)
    with SessionLocal() as db:
        done = asyncio.run(engine.run_agent_task(db, task_id, approve_dangerous=False))
        assert done.status == AgentTaskStatus.completed, done.error

    turn, results = sent[1][-2], sent[1][-1]
    assert turn["_native"] is native and "read_file" in turn["content"]
    assert [r["id"] for r in results["_results"]] == ["toolu_9"]
    out = adapters._anthropic_messages(sent[1], tool_names=NAMES, model="claude-opus-5-5", thinking=True)
    assert out[-2]["content"][0]["type"] == "thinking" and out[-1]["content"][0]["tool_use_id"] == "toolu_9"
