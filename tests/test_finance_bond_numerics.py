import pytest

from app.finance.fixed_income import analyze_fixed_rate_bond


def bond(**overrides):
    inputs = dict(face_value=1000, annual_coupon_rate=0.06, years_to_maturity=10,
                  annual_yield=0.05, payments_per_year=2)
    inputs.update(overrides)
    return analyze_fixed_rate_bond(**inputs)["outputs"]


def test_zero_coupon_duration_equals_maturity():
    result = bond(annual_coupon_rate=0)
    assert result["price"] == pytest.approx(1000 / 1.025**20)
    assert result["macaulay_duration_years"] == pytest.approx(10)


def test_duration_and_convexity_match_repricing():
    center = bond()
    bump = 0.00001
    lower = bond(annual_yield=0.05 - bump)["price"]
    upper = bond(annual_yield=0.05 + bump)["price"]
    price = center["price"]
    assert center["modified_duration_years"] == pytest.approx((lower - upper) / (2 * bump * price), rel=1e-7)
    assert center["convexity"] == pytest.approx((lower + upper - 2 * price) / (price * bump**2), rel=1e-5)


@pytest.mark.parametrize("overrides", [
    {"payments_per_year": True}, {"years_to_maturity": 1e100},
    {"annual_yield": -0.999999, "payments_per_year": 1, "years_to_maturity": 100},
    {"face_value": 1e308, "annual_coupon_rate": 5},
])
def test_invalid_or_unrepresentable_bond_inputs_are_rejected(overrides):
    with pytest.raises(ValueError):
        bond(**overrides)
