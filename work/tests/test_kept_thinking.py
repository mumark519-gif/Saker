"""Claude's thinking goes back with the conversation, so each step builds on the reasoning before it."""
from __future__ import annotations

import json
from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest
from auth_support import _auth
from test_agent_loop import _start, web  # noqa: F401 - web is a fixture used below

from app.services import agent_loop

THOUGHT = "The person wants a free tool for 5 people; check current plans first, then pick one."


def _thinking(text, signature):
    return SimpleNamespace(type="thinking", thinking=text, signature=signature)


def _text(text):
    return SimpleNamespace(type="text", text=text)


def _use(name, args, use_id="tu_1"):
    return SimpleNamespace(type="tool_use", id=use_id, name=name, input=args)


def _refused(message):
    import anthropic

    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    return anthropic.BadRequestError(message, response=httpx.Response(400, request=request), body=None)


@pytest.fixture
def claude(monkeypatch):
    """Stands in for Anthropic's SDK: plays back scripted replies (or errors) and records each request."""
    import anthropic

    from app.core import settings as settings_module

    script: list = []
    sent: list[dict] = []

    class Stream:
        def __init__(self, content):
            self.content = content
            self.text_stream = [b.text for b in content if b.type == "text"]

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def get_final_message(self):
            stop = "tool_use" if any(b.type == "tool_use" for b in self.content) else "end_turn"
            return SimpleNamespace(content=self.content, stop_reason=stop,
                                   usage=SimpleNamespace(input_tokens=10, output_tokens=5))

    def stream(**request):
        sent.append(json.loads(json.dumps(request)))
        step = script.pop(0)
        if isinstance(step, Exception):
            raise step
        return Stream(step)

    class Client:
        def __init__(self, **_):
            self.messages = SimpleNamespace(stream=stream)

    monkeypatch.setattr(anthropic, "Anthropic", Client)
    monkeypatch.setattr(settings_module, "settings", replace(settings_module.settings, anthropic_api_key="test"))
    monkeypatch.setattr(agent_loop, "_thinking_paused_until", 0.0)
    monkeypatch.delenv("SAKER_KEEP_THINKING", raising=False)
    return SimpleNamespace(script=script, sent=sent)


def _assistant_turns(request):
    return [m for m in request["messages"] if m["role"] == "assistant"]


def test_claude_gets_its_own_thinking_back_on_the_next_step(client, claude, web):  # noqa: F811
    claude.script += [
        [_thinking(THOUGHT, "sig-1"), _text("Let me check current plans."),
         _use("web_search", {"query": "free project management tools"})],
        [_thinking("Trello fits: free up to 10.", "sig-2"),
         _text("**Trello** is the pick: free for up to 10 people ([Trello](https://trello.com/pricing)).")],
    ]
    _, headers = _auth(client)
    job = _start(client, headers, "Recommend a free project tool for 5 people", model="claude-opus-5-6:high")

    assert job["status"] == "completed", job.get("error")
    first, second = claude.sent
    for request in (first, second):
        assert request["thinking"] == {"type": "adaptive", "block_binding": {"prefix_mismatch_behavior": "drop_block"}}
        assert request["extra_headers"] == {"anthropic-beta": agent_loop.THINKING_BETA}
    # The second step starts from the first step's reasoning, unchanged and first in its turn.
    (earlier,) = _assistant_turns(second)
    assert earlier["content"][0] == {"type": "thinking", "thinking": THOUGHT, "signature": "sig-1"}
    assert [b["type"] for b in earlier["content"]] == ["thinking", "text", "tool_use"]
    # Thinking is for Claude only: never in what the person sees.
    shown = json.dumps(job["agent"]["transcript"]) + json.dumps(job["result"])
    assert THOUGHT not in shown and "sig-1" not in shown and "Trello fits" not in shown
    assert "Trello" in job["result"]["answer"]


def test_if_the_api_turns_kept_thinking_down_the_task_carries_on_without_it(client, claude, web):  # noqa: F811
    claude.script += [
        _refused("thinking.block_binding: Extra inputs are not permitted"),
        [_thinking(THOUGHT, "sig-1"), _text("Checking."), _use("web_search", {"query": "free tools"})],
        [_text("**Trello** ([Trello](https://trello.com/pricing)).")],
    ]
    _, headers = _auth(client)
    job = _start(client, headers, "Recommend a free project tool", model="claude-opus-5-6:high")

    assert job["status"] == "completed", job.get("error")
    refused, retried, second = claude.sent
    assert "thinking" in refused
    # Retried at once exactly as before this change, and the next steps don't try again for a while.
    for request in (retried, second):
        assert "thinking" not in request and "extra_headers" not in request
    assert all(b["type"] != "thinking" for m in _assistant_turns(second) for b in m["content"])


def test_other_bad_requests_are_not_retried(claude):
    claude.script.append(_refused("messages.0.content: Input should be a valid list"))
    import anthropic

    with pytest.raises(anthropic.BadRequestError):
        agent_loop._call_one(system="s", messages=[{"role": "user", "content": "hi"}], tools=[], model="claude-opus-5-6",
                             max_tokens=100, on_text=lambda _t: None)
    assert len(claude.sent) == 1 and agent_loop._keeps_thinking(None)


HISTORY = [
    {"role": "user", "content": "Plan the launch"},
    {"role": "assistant", "content": [{"type": "thinking", "thinking": THOUGHT, "signature": "sig-1"},
                                      {"type": "redacted_thinking", "data": "opaque"},
                                      {"type": "tool_use", "id": "tu_1", "name": "web_search", "input": {"query": "x"}}]},
    {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tu_1", "content": "found"}]},
]


def test_a_forced_tool_turn_sends_no_thinking(claude):
    claude.script.append([_use("web_search", {"query": "y"}, "tu_2")])
    tool = {"name": "web_search", "description": "Search", "input_schema": {"type": "object", "properties": {}}}
    agent_loop._call_one(system="s", messages=HISTORY, tools=[tool], model="claude-opus-5-6", max_tokens=100,
                         on_text=lambda _t: None, tool_choice={"type": "any"})
    (request,) = claude.sent
    assert "thinking" not in request
    assert [b["type"] for b in _assistant_turns(request)[0]["content"]] == ["tool_use"]


def test_it_can_be_switched_off(claude, monkeypatch):
    monkeypatch.setenv("SAKER_KEEP_THINKING", "0")
    claude.script.append([_text("ok")])
    agent_loop._call_one(system="s", messages=HISTORY, tools=[], model="claude-opus-5-6", max_tokens=100,
                         on_text=lambda _t: None)
    (request,) = claude.sent
    assert "thinking" not in request and "extra_headers" not in request
    assert THOUGHT not in json.dumps(request)


def test_redacted_thinking_goes_back_too_and_a_reply_cut_while_thinking_is_empty(claude):
    claude.script += [[SimpleNamespace(type="redacted_thinking", data="opaque-2"), _text("Done.")],
                      [_thinking("still going", "sig-3")]]
    kept = agent_loop._call_one(system="s", messages=HISTORY, tools=[], model="claude-opus-5-6", max_tokens=100,
                                on_text=lambda _t: None)
    assert kept["content"] == [{"type": "redacted_thinking", "data": "opaque-2"}, {"type": "text", "text": "Done."}]
    assert _assistant_turns(claude.sent[0])[0]["content"][1] == {"type": "redacted_thinking", "data": "opaque"}
    cut = agent_loop._call_one(system="s", messages=HISTORY, tools=[], model="claude-opus-5-6", max_tokens=100,
                               on_text=lambda _t: None)
    assert cut["content"] == []


def test_gpt_gemini_and_grok_never_see_claudes_thinking():
    converted = json.dumps(agent_loop.openai_messages("s", HISTORY))
    assert THOUGHT not in converted and "sig-1" not in converted and "opaque" not in converted
    assert "web_search" in converted  # the step itself still carries over
    items = json.dumps(agent_loop.responses_input(agent_loop.openai_messages("s", HISTORY)))
    assert THOUGHT not in items


def test_signatures_are_not_counted_as_prompt_text():
    long_signature = [{"role": "assistant", "content": [{"type": "thinking", "thinking": "a", "signature": "x" * 40_000}]}]
    assert agent_loop.estimate_prompt_tokens(long_signature) < 10
