"""Saker's agent runs on GPT models too: history in, tool calls out, same loop."""
from types import SimpleNamespace as NS

import pytest

from app.services import agent_loop


def _chunk(content=None, tool=None, finish=None, usage=None):
    delta = NS(content=content, tool_calls=[tool] if tool else None)
    return NS(choices=[NS(delta=delta, finish_reason=finish)] if (content or tool or finish) else [], usage=usage)


class FakeOpenAI:
    turns: list = []
    requests: list = []

    def __init__(self, **_):
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **request):
        FakeOpenAI.requests.append(request)
        return iter(FakeOpenAI.turns.pop(0))


@pytest.fixture
def openai_model(monkeypatch):
    import openai

    monkeypatch.setattr(openai, "OpenAI", FakeOpenAI)
    monkeypatch.setattr(agent_loop, "_keys", lambda: {"anthropic": "a", "openai": "sk-test"})
    FakeOpenAI.requests = []


def test_translates_history_and_tool_calls(openai_model):
    call = NS(index=0, id="call_1", function=NS(name="web_search", arguments='{"query": "crm'))
    more = NS(index=0, id=None, function=NS(name=None, arguments=' prices"}'))
    FakeOpenAI.turns = [[_chunk(content="Let me check. "), _chunk(tool=call), _chunk(tool=more), _chunk(finish="tool_calls"),
                         _chunk(usage=NS(prompt_tokens=1000, completion_tokens=20, prompt_tokens_details=NS(cached_tokens=400)))]]
    seen = []
    history = [
        {"role": "user", "content": "Compare CRMs"},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "t0", "name": "web_search", "input": {"query": "crm"}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t0", "content": "results"}]},
    ]
    out = agent_loop.call_model(system="Be Saker.", messages=history, model="gpt-6.2-sol", max_tokens=500, on_text=seen.append,
                                tools=[{"name": "web_search", "description": "Search", "input_schema": {"type": "object"}}])
    sent = FakeOpenAI.requests[0]
    assert sent["model"] == "gpt-6.2-sol" and sent["max_completion_tokens"] == 500
    assert [m["role"] for m in sent["messages"]] == ["system", "user", "assistant", "tool"]
    assert sent["messages"][2]["tool_calls"][0]["function"]["name"] == "web_search"
    assert sent["messages"][3] == {"role": "tool", "tool_call_id": "t0", "content": "results"}
    assert sent["tools"][0]["function"]["name"] == "web_search"
    assert seen == ["Let me check. "]
    assert out["stop_reason"] == "tool_use"
    assert out["content"][1] == {"type": "tool_use", "id": "call_1", "name": "web_search", "input": {"query": "crm prices"}}
    assert out["input_tokens"] == pytest.approx(600 + 400 * 0.05) and out["output_tokens"] == 20


def test_gpt_is_offered_and_used_when_openai_is_connected(openai_model, monkeypatch):
    from app.services import work_models
    monkeypatch.setattr(work_models, "_available_providers", lambda: {"anthropic", "openai"})
    gpt = {m["id"]: m for m in work_models.list_choices()["models"]}
    assert gpt["gpt-6.2-astra"]["available"] and gpt["gpt-6.2-sol"]["available"]
    assert "gpt-6.1-terra" not in gpt
    assert work_models.validate_choice("gpt-6.1-terra:medium").startswith("gpt-6.2-sol")  # old saved choice still works
    job = NS(plan_json={"agent": {"model_choice": "gpt-6.2-astra:high"}})
    assert agent_loop._routing(job)[0] == "gpt-6.2-astra"
    assert agent_loop._rates("gpt-6.2-astra") == (16.0, 60.0)
