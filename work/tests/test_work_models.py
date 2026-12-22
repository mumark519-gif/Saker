import pytest

from app.services import work_models


def test_choices_list_real_models_with_providers_and_efforts():
    choices = work_models.list_choices()
    ids = [m["id"] for m in choices["models"]]
    assert ids[:5] == ["auto", "claude-fable-5-2", "claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"]
    assert ids[5:] == ["gpt-6.3-astra", "gpt-6.2-sol", "gpt-6-luna", "gemini-4-carbon", "gemini-4-neon", "gemini-4-hydrogen", "grok-4.7"]
    assert [i for i in ids if "grok" in i] == ["grok-4.7"]  # Grok 4.7 only; no other Grok model
    assert all(m["provider_name"] and "available" in m for m in choices["models"])
    assert [e["id"] for e in choices["efforts"]] == ["low", "medium", "high", "max"]
    assert choices["default_model"] == "auto"


def test_a_model_without_a_cost_ceiling_is_not_offered(monkeypatch):
    monkeypatch.setattr(work_models, "_available_providers", lambda: {"anthropic", "openai"})
    monkeypatch.setattr(work_models, "_ceilings", lambda: {"anthropic:claude-opus-5-6", "openai:gpt-6.2-sol"})
    models = {m["id"]: m for m in work_models.list_choices()["models"]}
    assert models["claude-opus-5-6"]["available"] is True and models["gpt-6.2-sol"]["available"] is True
    assert models["gpt-6.3-astra"]["available"] is False
    assert models["gpt-6.3-astra"]["reason"] == "Not set up for tasks yet"
    assert models["gemini-4-carbon"]["reason"] == "Not connected on this server"


def test_validate_normalizes_aliases_and_effort():
    assert work_models.validate_choice("claude-sonnet-5-6") == "claude-sonnet-5-6:medium"
    assert work_models.validate_choice("saker-max:high") == "claude-opus-5-6:high"
    assert work_models.validate_choice("provider:gemini") == "provider:gemini:medium"
    assert work_models.validate_choice("auto") == "auto"
    for bad in ("provider:not-a-real-one", "gpt-9", "claude-sonnet-5-6:extreme"):
        with pytest.raises(ValueError):
            work_models.validate_choice(bad)


def test_routing_maps_model_and_effort():
    assert work_models.routing_for("claude-opus-5-6:max") == {
        "max_tokens": 16000, "complexity": "complex", "preferred": "anthropic", "model": "claude-opus-5-6"}
    assert work_models.routing_for("gemini-4-neon:low") == {
        "max_tokens": 2048, "complexity": "simple", "preferred": "gemini", "model": "gemini-4-neon"}
    assert work_models.validate_choice("grok-4.6:high") == "gpt-6.2-sol:high"  # saved Grok 4.6 choices move to GPT
    assert work_models.routing_for("grok-4.7:high") == {
        "max_tokens": 8192, "complexity": "complex", "preferred": "xai", "model": "grok-4.7"}
    assert work_models.routing_for("auto")["model"] in {"gpt-6.2-sol", "claude-sonnet-5-6"}


def test_a_failing_provider_hands_the_turn_to_the_same_tier_elsewhere():
    assert work_models.stand_ins("claude-opus-5-6") == ["gpt-6.2-sol", "gemini-4-carbon", "grok-4.7"]  # never Max-only
    assert work_models.stand_ins("gpt-6.3-astra") == ["claude-opus-5-6", "gemini-4-carbon", "grok-4.7"]
    assert work_models.stand_ins("gpt-6.2-sol") == ["claude-sonnet-5-6", "gemini-4-neon", "grok-4.7"]
    assert work_models.stand_ins("gemini-4-neon") == ["gpt-6.2-sol", "claude-sonnet-5-6", "grok-4.7"]


def test_grok_4_7_is_offered_only_when_xai_is_connected(monkeypatch):
    monkeypatch.setattr(work_models, "_ceilings", lambda: {"xai:grok-4.7"})
    monkeypatch.setattr(work_models, "_available_providers", lambda: set())
    grok = {m["id"]: m for m in work_models.list_choices()["models"]}["grok-4.7"]
    assert grok["provider_name"] == "xAI" and grok["available"] is False
    assert grok["reason"] == "Not connected on this server"
    monkeypatch.setattr(work_models, "_available_providers", lambda: {"xai"})
    assert {m["id"]: m for m in work_models.list_choices()["models"]}["grok-4.7"]["available"] is True
    assert work_models.stand_ins("grok-4.7") == ["gpt-6.2-sol", "claude-sonnet-5-6", "gemini-4-neon"]


def test_fable_and_astra_are_on_max_and_above(monkeypatch):
    monkeypatch.setattr(work_models, "_available_providers", lambda: {"anthropic", "openai", "gemini"})
    pro = {m["id"]: m for m in work_models.list_choices("pro")["models"]}
    for model in ("claude-fable-5-2", "gpt-6.3-astra"):
        assert pro[model]["available"] is False and pro[model]["plan_locked"] is True
        assert pro[model]["reason"] == "On Max and above"
    assert pro["gpt-6.2-sol"]["available"] is True and pro["claude-opus-5-6"]["available"] is True
    for plan in ("max", "ultra", "enterprise"):
        rows = {m["id"]: m for m in work_models.list_choices(plan)["models"]}
        assert rows["claude-fable-5-2"]["available"] is True and rows["gpt-6.3-astra"]["available"] is True
    with pytest.raises(PermissionError, match="Max plan"):
        work_models.require_plan("claude-fable-5-2:high", "pro")
    with pytest.raises(PermissionError, match="GPT-6.3 Astra"):
        work_models.require_plan("gpt-6.2-astra", "business")  # the old Astra name is the same model
    work_models.require_plan("gpt-6.2-sol:high", "pro")
    work_models.require_plan("claude-fable-5-2", "max")
    work_models.require_plan("claude-fable-5-2", None)  # no shared billing (local development): nothing locked
    assert work_models.validate_choice("gpt-6.2-astra:high") == "gpt-6.3-astra:high"


def test_saved_claude_5_5_choices_move_to_5_6():
    assert work_models.validate_choice("claude-opus-5-5:high") == "claude-opus-5-6:high"
    assert work_models.validate_choice("claude-sonnet-5-5") == "claude-sonnet-5-6:medium"
    assert work_models.routing_for("claude-opus-5-5:high")["model"] == "claude-opus-5-6"


def test_free_gets_only_low_cost_models_and_auto_picks_the_cheapest(monkeypatch):
    from app.services import work_models

    assert work_models.plan_allows("claude-haiku-5-5", "free")
    assert not work_models.plan_allows("claude-opus-5-5", "free")
    assert not work_models.plan_allows("grok-4.7", "free")
    assert work_models.plan_allows("auto", "free")
    assert work_models.plan_allows("claude-opus-5-5", "pro")
    assert work_models.plan_needed("claude-opus-5-5") == "pro"
    assert work_models.plan_needed("claude-fable-5-2") == "max"
    monkeypatch.setattr(work_models, "task_providers", lambda: ["anthropic", "openai"])
    hard = "Research this deeply and write a long report"
    assert work_models.auto_pick(hard, "max", research=True, plan="free") == "gpt-6-luna"
    assert work_models.auto_pick(hard, "max", research=True, plan="pro") != "gpt-6-luna"
    try:
        work_models.require_plan("claude-opus-5-5:high", "free")
        raise AssertionError("should be locked")
    except PermissionError as exc:
        assert "Pro plan" in str(exc)
