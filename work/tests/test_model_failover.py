"""Auto picks the model for each message (OpenAI first, frontier only when needed), heavier models count more,
and a provider that's out of credit or failing hands the same turn to the other one."""
from __future__ import annotations

import pytest

from app.services import agent_loop, work_models


@pytest.fixture(autouse=True)
def both_keys(monkeypatch):
    import dataclasses

    from app.core import settings as settings_module

    monkeypatch.setattr(settings_module, "settings", dataclasses.replace(
        settings_module.settings, openai_api_key="sk-test", anthropic_api_key="sk-ant-test"))
    monkeypatch.delenv("SAKER_AUTO_PROVIDER", raising=False)
    work_models._down.clear()
    yield
    work_models._down.clear()


def test_auto_prefers_openai_and_saves_frontier_models_for_heavy_work():
    assert work_models.auto_model("medium") == "gpt-6.2-sol"
    # Heavy work goes to a frontier model every plan has (Opus), never to Max-only Astra or Fable.
    assert work_models.auto_model("max") == "claude-opus-5-6"
    assert work_models.auto_model("low", heavy=True) == "claude-opus-5-6"
    assert work_models.routing_for("auto:medium")["model"] == "gpt-6.2-sol"
    work_models.mark_down("openai", 60)
    assert work_models.auto_model("medium") == "claude-sonnet-5-6"


def test_heavier_models_use_limits_faster():
    usage = {m["id"]: m.get("usage") for m in work_models.list_choices()["models"]}
    assert usage["gpt-6.2-sol"] == 1 and usage["claude-opus-5-6"] == 2 and usage["gpt-6.3-astra"] == 4 and usage["claude-fable-5-2"] == 4
    assert usage["claude-haiku-5-5"] < 1


class CreditError(Exception):
    status_code = 400

    def __str__(self):
        return "Error code: 400 - Your credit balance is too low to access the Anthropic API."


def test_out_of_credit_switches_to_the_other_provider_and_stays_away(monkeypatch):
    calls = []

    def one(**kw):
        calls.append(kw["model"])
        if kw["model"].startswith("claude"):
            raise CreditError()
        return {"content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn", "input_tokens": 1, "output_tokens": 1}

    monkeypatch.setattr(agent_loop, "_call_one", one)
    reply = agent_loop.call_model(system="s", messages=[], tools=[], model="claude-opus-5-6", max_tokens=10, on_text=lambda t: None)
    assert reply["model_used"] == "gpt-6.2-sol" and calls == ["claude-opus-5-6", "gpt-6.2-sol"]
    # The next turn doesn't even try the provider that's out of credit.
    calls.clear()
    agent_loop.call_model(system="s", messages=[], tools=[], model="claude-sonnet-5-6", max_tokens=10, on_text=lambda t: None)
    assert calls == ["gpt-6.2-sol"]


def test_a_mistake_in_the_request_is_not_hidden_by_switching(monkeypatch):
    def one(**kw):
        raise ValueError("bad tool schema")

    monkeypatch.setattr(agent_loop, "_call_one", one)
    with pytest.raises(ValueError):
        agent_loop.call_model(system="s", messages=[], tools=[], model="gpt-6.2-sol", max_tokens=10, on_text=lambda t: None)
    assert not work_models.is_down("openai")


def test_outage_kinds():
    # Out of credit doesn't fix itself, so that provider rests for 6 hours (not retried on every task).
    assert agent_loop._outage(CreditError()) == 6 * 60 * 60
    assert agent_loop._outage(type("AuthenticationError", (Exception,), {})()) == 30 * 60
    assert agent_loop._outage(type("X", (Exception,), {"status_code": 529})()) == 120
    assert agent_loop._outage(Exception("Your quota is used up: insufficient_quota")) == 6 * 60 * 60


def test_a_rate_limit_moves_the_turn_on_and_rests_that_provider_briefly():
    assert agent_loop._outage(type("RateLimitError", (Exception,), {})()) == 60
    assert agent_loop._outage(type("X", (Exception,), {"status_code": 429})()) == 60
    assert agent_loop._outage(Exception("Rate limit reached for requests")) == 60


def test_auto_can_pick_grok_4_7_and_it_stands_in_when_others_fail(monkeypatch):
    import dataclasses

    from app.core import settings as settings_module

    monkeypatch.setattr(settings_module, "settings", dataclasses.replace(
        settings_module.settings, openai_api_key="sk-test", anthropic_api_key="", google_api_key="", xai_api_key="xai-test"))
    assert work_models.task_providers() == ["openai", "xai"]
    assert work_models.auto_model("medium") == "gpt-6.2-sol"
    monkeypatch.setenv("SAKER_AUTO_PROVIDER", "xai")
    assert work_models.auto_model("medium") == "grok-4.7" and work_models.auto_model("max") == "grok-4.7"
    monkeypatch.delenv("SAKER_AUTO_PROVIDER")

    calls = []

    def one(**kw):
        calls.append(kw["model"])
        if kw["model"] == "gpt-6.2-sol":
            raise type("RateLimitError", (Exception,), {"status_code": 429})("Rate limit reached")
        return {"content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn", "input_tokens": 1, "output_tokens": 1}

    monkeypatch.setattr(agent_loop, "_call_one", one)
    reply = agent_loop.call_model(system="s", messages=[], tools=[], model="gpt-6.2-sol", max_tokens=10, on_text=lambda t: None)
    assert reply["model_used"] == "grok-4.7" and calls == ["gpt-6.2-sol", "grok-4.7"]
    assert work_models.is_down("openai") and work_models.auto_model("medium") == "grok-4.7"


def test_auto_picks_a_model_for_the_kind_of_task(monkeypatch):
    import dataclasses

    from app.core import settings as settings_module

    monkeypatch.setattr(settings_module, "settings", dataclasses.replace(
        settings_module.settings, openai_api_key="sk-test", anthropic_api_key="sk-ant-test", google_api_key="AIza-test",
        xai_api_key="xai-test"))
    kind = work_models.task_kind
    assert kind("Fix the bug in my Python script", "medium") == "code"
    assert kind("Compare these two offers and pull the numbers into a spreadsheet", "medium") == "analysis"
    assert kind("x" * 7000, "medium") == "analysis"
    assert kind("Draft an email to my landlord about the leaking tap in the kitchen", "medium") == "writing"
    assert kind("What's the capital of Peru?", "medium") == "quick"
    assert kind("Plan a three day trip to Hunza for my family in March, with places to stay, where to eat, how to "
                "get there from Peshawar and what to pack for the weather up there", "medium") == "everyday"
    assert kind("Fix the bug", "high") == "hardest" and kind("hi", "low", research=True) == "hardest"

    pick = work_models.auto_pick
    assert pick("Fix the bug in my Python script", "medium", plan="pro") == "grok-4.7"
    assert pick("Compare these two offers", "medium", plan="pro") == "gemini-4-neon"
    assert pick("Draft an email to my landlord", "medium", plan="pro") == "claude-sonnet-5-6"
    assert pick("What's the capital of Peru?", "medium", plan="pro") == "claude-haiku-5-5"
    assert pick("Plan a long trip " + "with lots of detail " * 10, "medium", plan="pro") == "gpt-6.2-sol"
    # The hardest work: Fable on Max and above, Opus on other plans.
    assert pick("Research the market", "high", research=True, plan="max") == "claude-fable-5-2"
    assert pick("Research the market", "high", research=True, plan="pro") == "claude-opus-5-6"
    assert pick("Research the market", "high", research=True, plan="") == "claude-opus-5-6"  # plan unknown


def test_auto_skips_a_model_whose_provider_is_down_or_not_connected(monkeypatch):
    import dataclasses

    from app.core import settings as settings_module

    monkeypatch.setattr(settings_module, "settings", dataclasses.replace(
        settings_module.settings, openai_api_key="sk-test", anthropic_api_key="sk-ant-test", google_api_key="",
        xai_api_key=""))
    assert work_models.auto_pick("Fix the bug in my script", "medium", plan="pro") == "claude-sonnet-5-6"  # no xAI key
    assert work_models.auto_pick("Compare these offers", "medium", plan="pro") == "claude-sonnet-5-6"  # no Google key
    work_models.mark_down("anthropic", 60)
    assert work_models.auto_pick("Draft an email to Sam", "medium", plan="pro") == "gpt-6.2-sol"
