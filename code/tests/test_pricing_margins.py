"""Every paid plan must cover its own model costs even when fully used."""

from app.services.plans import (
    CREDITS_PER_DOLLAR,
    FEATURE_MATRIX,
    MODEL_CREDIT_RATES,
    PLAN_CATALOG,
    estimate_credits,
    list_plans,
)

WORK_TASK_UNIT_USD = 0.15  # work/app/services/work_usage.py TASK_UNIT_USD
PAYMENT_FEE = (0.05, 0.50)  # merchant-of-record fee: 5% + 50c


def test_one_credit_is_a_ten_thousandth_of_a_dollar():
    assert CREDITS_PER_DOLLAR == 10_000
    # Claude Sonnet 5.5 list price is $2 in / $10 out per 1M tokens.
    assert estimate_credits("anthropic:claude-sonnet-5-5", 1_000_000, 1_000_000) == 120_000  # $12
    # Unknown models are billed at least like a frontier model.
    assert MODEL_CREDIT_RATES["default"]["out_per_1k"] >= max(
        r["out_per_1k"] for k, r in MODEL_CREDIT_RATES.items() if "opus" in k
    )


def test_no_paid_plan_loses_money_at_full_use():
    for code in ("key", "pro", "max", "ultra", "team"):
        p = PLAN_CATALOG[code]
        price = p["price_month_cents"] / 100
        cost = p["monthly_credits"] / CREDITS_PER_DOLLAR + (p["work_tasks"] or 0) * WORK_TASK_UNIT_USD
        fee = price * PAYMENT_FEE[0] + PAYMENT_FEE[1]
        assert price - fee - cost > 0, (code, price, cost, fee)


def test_yearly_is_two_months_free():
    for code in ("key", "pro", "max", "team"):
        p = PLAN_CATALOG[code]
        assert p["price_year_cents"] == p["price_month_cents"] * 10


def test_key_plan_is_listed_everywhere():
    assert [p["code"] for p in list_plans()] == ["free", "key", "pro", "max", "team", "enterprise"]
    assert all("key" in row for row in FEATURE_MATRIX)
