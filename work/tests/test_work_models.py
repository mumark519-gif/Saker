import pytest

from app.services import work_models


def test_choices_offer_saker_tiers_more_models_and_efforts():
    choices = work_models.list_choices()
    ids = [m["id"] for m in choices["models"]]
    assert ids[:3] == ["saker-max", "saker", "saker-swift"]
    assert "provider:openai" in ids and "provider:gemini" in ids
    assert [e["id"] for e in choices["efforts"]] == ["low", "medium", "high", "max"]
    assert choices["default_model"] == "saker" and choices["default_effort"] == "medium"


def test_validate_normalizes_effort_and_rejects_unknown():
    assert work_models.validate_choice("saker") == "saker:medium"
    assert work_models.validate_choice("saker-max:high") == "saker-max:high"
    assert work_models.validate_choice("provider:gemini") == "provider:gemini:medium"
    assert work_models.validate_choice("auto") == "auto"
    for bad in ("provider:not-a-real-one", "gpt-9", "saker:extreme"):
        with pytest.raises(ValueError):
            work_models.validate_choice(bad)


def test_routing_maps_tier_and_effort_to_model_and_output_size():
    assert work_models.routing_for("saker-max:max") == {
        "max_tokens": 4096, "complexity": "complex", "preferred": "anthropic", "model": "claude-opus-5-5"}
    assert work_models.routing_for("saker-swift:low") == {
        "max_tokens": 1200, "complexity": "simple", "preferred": "anthropic", "model": "claude-haiku-5-5"}
    assert work_models.routing_for("provider:openai:medium") == {"max_tokens": 2048, "preferred": "openai"}
    assert work_models.routing_for("auto") == {}
    assert work_models.routing_for("fast") == {"complexity": "simple"}
