"""The effort a person picks reaches Claude, so High and Max really think harder."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest
from auth_support import _auth
from test_agent_loop import _start

from app.services import agent_loop, work_models


@pytest.fixture
def claude(monkeypatch):
    """Stands in for Anthropic's SDK and records each request."""
    import anthropic

    from app.core import settings as settings_module

    sent = []

    class Stream:
        text_stream = ["Done."]

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def get_final_message(self):
            return SimpleNamespace(content=[SimpleNamespace(type="text", text="Done.")], stop_reason="end_turn",
                                   usage=SimpleNamespace(input_tokens=10, output_tokens=5))

    class Client:
        def __init__(self, **_):
            self.messages = SimpleNamespace(stream=lambda **request: sent.append(request) or Stream())

    monkeypatch.setattr(anthropic, "Anthropic", Client)
    monkeypatch.setattr(settings_module, "settings", replace(settings_module.settings, anthropic_api_key="test"))
    return sent


@pytest.mark.parametrize("choice,effort,room", [
    ("claude-opus-5-6:low", "low", 8_000), ("claude-opus-5-6:medium", "medium", 8_000),
    ("claude-opus-5-6:high", "high", 24_000), ("claude-opus-5-6:max", "xhigh", 48_000)])
def test_the_picked_effort_is_what_claude_gets(client, claude, choice, effort, room):
    _, headers = _auth(client)
    job = _start(client, headers, "Plan a product launch", model=choice)
    assert job["status"] == "completed", job.get("error")
    first = claude[0]
    assert first["model"] == "claude-opus-5-6" and first["output_config"] == {"effort": effort}
    assert first["max_tokens"] == 16_000 + room  # a step always gets 16k for its answer, plus room to think
    assert agent_loop.EFFORT.get() is None  # nothing leaks into the next task on this thread


def test_small_calls_keep_the_models_own_default(claude):
    agent_loop.call_model(system="s", messages=[{"role": "user", "content": "hi"}], tools=[], model="claude-haiku-5-5",
                          max_tokens=100, on_text=lambda _t: None)
    assert "output_config" not in claude[0] and claude[0]["max_tokens"] == 8_100


def test_fable_is_not_turned_down_by_the_everyday_setting():
    assert work_models.claude_effort("claude-fable-5-2", "medium") is None
    assert work_models.claude_effort("claude-fable-5-2", "max") == "xhigh"


def test_effort_is_read_from_every_kind_of_choice():
    assert [work_models.effort_of(c) for c in ("auto:high", "claude-opus-5-6:max", "provider:openai:low", "auto", None,
                                               "thorough", "fast", "claude-opus-5-6")] == \
        ["high", "max", "low", "medium", "medium", "high", "low", "medium"]
