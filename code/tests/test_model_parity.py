"""Saker Work and Saker Code offer the same models, with the same names, order, words and Max-only set.

The two backends ship in separate images, so each keeps its own copy of the lineup; this test keeps them equal.
"""
import importlib.util
from pathlib import Path

import pytest

WORK_MODELS = Path(__file__).resolve().parents[2] / "work" / "app" / "services" / "work_models.py"
PROVIDER = {"gemini": "google"}  # Work calls Google's models "gemini"


def _work():
    if not WORK_MODELS.exists():
        pytest.skip("Saker Work isn't checked out next to Saker Code")
    spec = importlib.util.spec_from_file_location("work_models_for_parity", WORK_MODELS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # only json and os at import time
    return module


def test_work_and_code_offer_the_same_models():
    from app.ai.registry import DESCRIPTIONS, MODELS
    from app.services.plans import MAX_ONLY_MODELS, TOP_MODEL_PLANS

    work = _work()
    work_rows = [(f"{PROVIDER.get(m['provider'], m['provider'])}:{m['id']}", m["label"], m["description"])
                 for m in work.MODELS if m["id"] != "auto"]
    code_rows = [(m.id, m.name, DESCRIPTIONS[m.id]) for m in MODELS]
    assert work_rows == code_rows
    assert {f"{PROVIDER.get(work.BY_ID[m]['provider'], work.BY_ID[m]['provider'])}:{m}" for m in work.MAX_ONLY} == MAX_ONLY_MODELS
    assert work.TOP_MODEL_PLANS == TOP_MODEL_PLANS


def test_gemini_shows_only_googles_three_newest():
    from app.ai.registry import MODELS

    assert [m.id for m in MODELS if m.provider == "google"] == [
        "google:gemini-4-carbon", "google:gemini-4-neon", "google:gemini-4-hydrogen"]


def test_saved_claude_5_5_choices_move_to_5_6():
    from app.ai import registry
    from app.services.plans import estimate_credits

    ids = {m.id for m in registry.MODELS}
    for old, new in (("opus-5-5", "opus-5-6"), ("sonnet-5-5", "sonnet-5-6")):
        assert registry.RENAMED[f"anthropic:claude-{old}"] == f"anthropic:claude-{new}"
        assert f"anthropic:claude-{new}" in ids and f"anthropic:claude-{old}" not in ids
        assert estimate_credits(f"anthropic:claude-{old}", 1000, 1000) == estimate_credits(f"anthropic:claude-{new}", 1000, 1000)
