from app.enterprise.billing.service import feature_allowed
from app.enterprise.billing.shared import PLAN_MAP


def test_free_is_a_real_plan_and_legacy_key_keeps_paid_features():
    assert PLAN_MAP["trial"] == "free" and PLAN_MAP["key"] == "pro" and PLAN_MAP["ultra"] == "ultra"
    assert feature_allowed("free", "computer") is False and feature_allowed("pro", "computer") is True
    assert feature_allowed("free", "work") is True and feature_allowed("free", "research") is True
    assert feature_allowed("free", "connectors") is False and feature_allowed("pro", "connectors") is True
