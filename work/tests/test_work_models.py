import pytest

from app.services import work_models


def test_choices_list_real_models_with_providers_and_efforts():
    choices = work_models.list_choices()
    ids = [m["id"] for m in choices["models"]]
    assert ids[:4] == ["auto", "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]
    assert {"gpt-6.2-astra", "gemini-4-carbon", "gemini-4-neon", "gemini-4-hydrogen"} <= set(ids)
    assert not any("grok" in i for i in ids)  # Grok was removed
    assert all(m["provider_name"] and "available" in m for m in choices["models"])
    assert [e["id"] for e in choices["efforts"]] == ["low", "medium", "high", "max"]
    assert choices["default_model"] == "auto"


def test_a_model_without_a_cost_ceiling_is_not_offered(monkeypatch):
    monkeypatch.setattr(work_models, "_available_providers", lambda: {"anthropic", "openai"})
    monkeypatch.setattr(work_models, "_ceilings", lambda: {"anthropic:claude-opus-5-5", "openai:gpt-6.2-sol"})
    models = {m["id"]: m for m in work_models.list_choices()["models"]}
    assert models["claude-opus-5-5"]["available"] is True and models["gpt-6.2-sol"]["available"] is True
    assert models["gpt-6.2-astra"]["available"] is False
    assert models["gpt-6.2-astra"]["reason"] == "Not set up for tasks yet"
    assert models["gemini-4-carbon"]["reason"] == "Not connected on this server"


def test_validate_normalizes_aliases_and_effort():
    assert work_models.validate_choice("claude-sonnet-5-5") == "claude-sonnet-5-5:medium"
    assert work_models.validate_choice("saker-max:high") == "claude-opus-5-5:high"
    assert work_models.validate_choice("provider:gemini") == "provider:gemini:medium"
    assert work_models.validate_choice("auto") == "auto"
    for bad in ("provider:not-a-real-one", "gpt-9", "claude-sonnet-5-5:extreme"):
        with pytest.raises(ValueError):
            work_models.validate_choice(bad)


def test_routing_maps_model_and_effort():
    assert work_models.routing_for("claude-opus-5-5:max") == {
        "max_tokens": 16000, "complexity": "complex", "preferred": "anthropic", "model": "claude-opus-5-5"}
    assert work_models.routing_for("gemini-4-neon:low") == {
        "max_tokens": 2048, "complexity": "simple", "preferred": "gemini", "model": "gemini-4-neon"}
    assert work_models.validate_choice("grok-4.6:high") == "gpt-6.2-sol:high"  # saved Grok choices move to GPT
    assert work_models.routing_for("auto")["model"] in {"gpt-6.2-sol", "claude-sonnet-5-5"}


def test_a_failing_provider_hands_the_turn_to_the_same_tier_elsewhere():
    assert work_models.stand_ins("claude-opus-5-5") == ["gpt-6.2-astra", "gemini-4-carbon"]
    assert work_models.stand_ins("gpt-6.2-sol") == ["claude-sonnet-5-5", "gemini-4-neon"]
    assert work_models.stand_ins("gemini-4-neon") == ["gpt-6.2-sol", "claude-sonnet-5-5"]
