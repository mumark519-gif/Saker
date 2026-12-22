"""Every plan stays profitable even when someone uses all of it, every week, on the cheaper yearly price."""

import pytest

from app.services.plans import PLAN_CATALOG

WEEKS_PER_MONTH = 4.35
CREDIT_USD = 0.0001  # 1 credit = $0.0001 at cost


def _net_monthly(plan: dict) -> float:
    """What Saker keeps each month on the yearly price, after Paddle's 5% + $0.50 a payment."""
    year = plan["price_year_cents"] / 100
    return (year * 0.95 - 0.50) / 12


@pytest.mark.parametrize("code", ["pro", "max", "ultra", "team"])
def test_full_use_costs_at_most_half_of_what_the_plan_brings_in(code):
    plan = PLAN_CATALOG[code]
    worst = plan["weekly_usage"] * WEEKS_PER_MONTH * CREDIT_USD
    assert worst <= 0.50 * _net_monthly(plan), f"{code}: ${worst:.2f} of use for ${_net_monthly(plan):.2f}"


def test_free_accounts_cost_little():
    assert PLAN_CATALOG["free"]["weekly_usage"] * WEEKS_PER_MONTH * CREDIT_USD <= 0.60


def test_bigger_plans_give_what_they_promise():
    pro = PLAN_CATALOG["pro"]["weekly_usage"]
    assert PLAN_CATALOG["max"]["weekly_usage"] == 5 * pro
    assert PLAN_CATALOG["ultra"]["weekly_usage"] == 10 * pro
    assert PLAN_CATALOG["team"]["weekly_usage"] == 2 * pro


@pytest.mark.parametrize("code", ["free", "pro", "max", "ultra", "team", "enterprise"])
def test_a_session_is_about_a_third_of_the_week(code):
    plan = PLAN_CATALOG[code]
    assert 0.25 <= plan["session_usage"] / plan["weekly_usage"] <= 0.40


def test_cloud_computer_time_counts_once_per_window(monkeypatch, tmp_path):
    from app.services import cloud_box, usage_limits

    calls = []
    monkeypatch.setattr(cloud_box, "_save", lambda state: None)
    monkeypatch.setattr(usage_limits, "record", lambda db, user, credits, **kw: calls.append(credits))
    clock = [1_000_000.0]
    monkeypatch.setattr(cloud_box.time, "time", lambda: clock[0])
    entry: dict = {}
    cloud_box._meter("00000000-0000-0000-0000-000000000000", entry, {})
    # No such project here, so nothing is recorded; but the window is marked as paid.
    assert entry["paid_until"] == clock[0] + cloud_box.get_settings().e2b_idle_seconds
    first_paid = entry["paid_until"]
    clock[0] += 60  # used again a minute later: only that minute is new
    cloud_box._meter("00000000-0000-0000-0000-000000000000", entry, {})
    assert entry["paid_until"] == first_paid + 60


def test_free_only_gets_low_cost_models():
    from app.services.plans import plan_allows

    assert plan_allows("anthropic:claude-haiku-5-5", "free")
    assert plan_allows("openai:gpt-6.2-sol", "free")
    assert not plan_allows("anthropic:claude-opus-5-5", "free")
    assert not plan_allows("xai:grok-4.7", "free")
    assert not plan_allows("anthropic:claude-fable-5-2", "free")
    assert plan_allows("anthropic:claude-opus-5-5", "pro")
    assert not plan_allows("anthropic:claude-fable-5-2", "pro")
    assert plan_allows("anthropic:claude-fable-5-2", "max")
