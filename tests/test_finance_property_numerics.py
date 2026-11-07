import pytest

from app.finance.real_estate import analyze_income_property


def property_outputs(rate, **overrides):
    inputs = dict(purchase_price=400000, monthly_rent=3000, vacancy_rate=0.05,
                  annual_operating_expenses=6000, loan_amount=300000,
                  annual_interest_rate=rate, loan_term_years=30)
    inputs.update(overrides)
    return analyze_income_property(**inputs)["outputs"]


def test_mortgage_payment_known_value():
    assert property_outputs(0.06)["monthly_debt_service"] == pytest.approx(1798.651575, abs=0.000001)


def test_near_zero_rate_converges_to_interest_free_payment():
    zero = property_outputs(0)["monthly_debt_service"]
    tiny = property_outputs(1e-18)["monthly_debt_service"]
    assert zero == pytest.approx(300000 / 360)
    assert tiny == pytest.approx(zero, rel=1e-14)


def test_large_rate_does_not_overflow_amortization_power():
    assert property_outputs(12)["monthly_debt_service"] == pytest.approx(300000)


def test_overflowing_rental_income_is_rejected():
    with pytest.raises(ValueError, match="numeric range"):
        property_outputs(0.06, monthly_rent=1e308)
