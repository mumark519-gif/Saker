"""Every paid plan must cover its own model costs even when its weekly limit is used every week."""

from app.services.plans import CREDITS_PER_DOLLAR, FEATURE_MATRIX, MODEL_CREDIT_RATES, PLAN_CATALOG, estimate_credits, list_plans

PAYMENT_FEE = (0.05, 0.50)  # merchant-of-record fee: 5% + 50c
WEEKS_PER_MONTH = 4.35


def test_one_credit_is_a_ten_thousandth_of_a_dollar():
    assert CREDITS_PER_DOLLAR == 10_000
    # Claude Sonnet 5.6 list price is $2 in / $10 out per 1M tokens.
    assert estimate_credits("anthropic:claude-sonnet-5-6", 1_000_000, 1_000_000) == 120_000  # $12
    # Claude Haiku 5.5 is $0.50 / $2.50.
    assert estimate_credits("anthropic:claude-haiku-5-5", 1_000_000, 1_000_000) == 30_000  # $3
    # Unknown models are billed at least like a frontier model.
    assert MODEL_CREDIT_RATES["default"]["out_per_1k"] >= max(
        r["out_per_1k"] for k, r in MODEL_CREDIT_RATES.items() if "opus" in k
    )


def test_no_paid_plan_loses_money_at_full_use():
    for code in ("pro", "max", "ultra", "team"):
        p = PLAN_CATALOG[code]
        price = p["price_month_cents"] / 100
        cost = p["weekly_usage"] * WEEKS_PER_MONTH / CREDITS_PER_DOLLAR
        fee = price * PAYMENT_FEE[0] + PAYMENT_FEE[1]
        assert price - fee - cost > 0, (code, price, cost, fee)
        assert p["session_usage"] < p["weekly_usage"]


def test_yearly_is_two_months_free():
    for code in ("pro", "max", "ultra", "team"):
        p = PLAN_CATALOG[code]
        assert p["price_year_cents"] == p["price_month_cents"] * 10


def test_plans_on_sale_and_in_the_comparison():
    assert [p["code"] for p in list_plans()] == ["free", "pro", "max", "ultra", "team", "enterprise"]
    assert all({"free", "pro", "max", "ultra", "team", "enterprise"} <= set(row) for row in FEATURE_MATRIX)
