"""Auto sends hands-on tasks (a site, an app, the person's accounts) to a model strong with tools, however short."""
from __future__ import annotations

import pytest

from app.services import work_models


@pytest.mark.parametrize("text", [
    "Go to daraz.pk and find the 3 best-rated wireless earbuds under PKR 5,000.",
    "Book me a table for two tonight",
    "Look through my Gmail from the last 3 days",
    "open youtube and play a song",
    "check https://example.com for broken links",
])
def test_short_hands_on_tasks_are_not_quick(text):
    assert work_models.task_kind(text) == "action"


@pytest.mark.parametrize("text, kind", [
    ("what is the capital of France?", "quick"),
    ("write a poem about rain", "writing"),
    ("fix this python bug", "code"),
])
def test_other_kinds_stay(text, kind):
    assert work_models.task_kind(text) == kind


def test_action_tasks_never_get_the_lightest_models():
    assert not {"claude-haiku-5-5", "gemini-4-hydrogen"} & set(work_models.AUTO_PICKS["action"])


def test_only_the_providers_you_pay_for_are_used(monkeypatch):
    import dataclasses

    from app.core import settings as settings_module

    monkeypatch.setattr(settings_module, "settings", dataclasses.replace(
        settings_module.settings, openai_api_key="k", anthropic_api_key="k", google_api_key="k", xai_api_key="k"))
    monkeypatch.setenv("SAKER_MODEL_PROVIDERS", "openai")
    assert work_models.task_providers() == ["openai"]
    assert work_models.auto_pick("Go to daraz.pk and find earbuds", "medium") == "gpt-6.2-sol"
    assert work_models.auto_pick("hi", "medium") == "gpt-6-luna"  # quick replies take the lightest model
    monkeypatch.delenv("SAKER_MODEL_PROVIDERS")
    assert set(work_models.task_providers()) == {"openai", "anthropic", "gemini", "xai"}
