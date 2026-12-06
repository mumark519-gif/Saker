import pytest

from app.services.work_v1_budget import model_call_reservation


def test_default_claude_models_have_a_ceiling_without_configuration(monkeypatch):
    monkeypatch.delenv("FALCON_WORK_MODEL_COST_CEILINGS_JSON", raising=False)
    amount, kind = model_call_reservation("anthropic", "claude-sonnet-5-5", "hello", 1000)
    assert kind == "configured_upper_bound_reserved"
    assert amount == pytest.approx((10 * 2 + 1000 * 10) / 1_000_000, abs=1e-6)


def test_configured_ceilings_override_and_unknown_models_fail_closed(monkeypatch):
    monkeypatch.setenv("FALCON_WORK_MODEL_COST_CEILINGS_JSON",
                       '{"anthropic:claude-sonnet-5-5": {"input_usd_per_million": 3, "output_usd_per_million": 15}}')
    amount, _ = model_call_reservation("anthropic", "claude-sonnet-5-5", "hello", 1000)
    assert amount == pytest.approx((10 * 3 + 1000 * 15) / 1_000_000, abs=1e-6)
    with pytest.raises(ValueError, match="No certified cost ceiling"):
        model_call_reservation("openai", "unknown-model", "hello", 1000)
