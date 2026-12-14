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
    # Grok runs in Work only for now (Code has no xAI connection), so it's left out of the comparison.
    work_rows = [(f"{PROVIDER.get(m['provider'], m['provider'])}:{m['id']}", m["label"], m["description"])
                 for m in work.MODELS if m["id"] != "auto" and m["provider"] != "xai"]
    code_rows = [(m.id, m.name, DESCRIPTIONS[m.id]) for m in MODELS]
    assert work_rows == code_rows
    assert {f"{PROVIDER.get(work.BY_ID[m]['provider'], work.BY_ID[m]['provider'])}:{m}" for m in work.MAX_ONLY} == MAX_ONLY_MODELS
    assert work.TOP_MODEL_PLANS == TOP_MODEL_PLANS


def test_gemini_shows_only_googles_three_newest():
    from app.ai.registry import MODELS

    assert [m.id for m in MODELS if m.provider == "google"] == [
        "google:gemini-4-carbon", "google:gemini-4-neon", "google:gemini-4-hydrogen"]
