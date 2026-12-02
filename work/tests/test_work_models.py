import pytest

from app.services import work_models


def test_choices_include_auto_speed_and_providers():
    ids = [c["id"] for c in work_models.list_choices()]
    assert ids[:3] == ["auto", "fast", "thorough"]
    assert "provider:anthropic" in ids and "provider:openai" in ids


def test_unknown_choice_is_rejected():
    assert work_models.validate_choice("provider:gemini") == "provider:gemini"
    with pytest.raises(ValueError):
        work_models.validate_choice("provider:not-a-real-one")
