"""Deterministic fixed-rate bond valuation and interest-rate risk metrics."""

from __future__ import annotations

import math

from app.finance.audit import build_audit_result, calculation_step, require_non_negative, require_positive, require_rate


def analyze_fixed_rate_bond(*, face_value: float, annual_coupon_rate: float, years_to_maturity: float,
                            annual_yield: float, payments_per_year: int = 2) -> dict:
    face = require_positive(face_value, "face_value")
    coupon_rate = require_non_negative(annual_coupon_rate, "annual_coupon_rate")
    maturity = require_positive(years_to_maturity, "years_to_maturity")
    yield_rate = require_rate(annual_yield, "annual_yield")
    if yield_rate <= -1:
        raise ValueError("annual_yield must be greater than -1")
    if isinstance(payments_per_year, bool) or not isinstance(payments_per_year, int) or payments_per_year not in {1, 2, 4, 12}:
        raise ValueError("payments_per_year must be 1, 2, 4, or 12")
    if maturity > 100:
        raise ValueError("years_to_maturity must not exceed 100")
    raw_periods = maturity * payments_per_year
    periods = round(raw_periods)
    if periods < 1 or abs(raw_periods - periods) > 1e-9:
        raise ValueError("years_to_maturity must contain a whole number of payment periods")

    coupon = face * coupon_rate / payments_per_year
    periodic_yield = yield_rate / payments_per_year
    if periodic_yield <= -1:
        raise ValueError("yield per payment period must be greater than -1")
    cash_flows = []
    present_values = []
    for period in range(1, periods + 1):
        cash_flow = coupon + (face if period == periods else 0)
        try:
            present_value = cash_flow * math.exp(-period * math.log1p(periodic_yield))
        except OverflowError as exc:
            raise ValueError("Bond inputs exceed the supported numeric range") from exc
        if not math.isfinite(cash_flow) or not math.isfinite(present_value):
            raise ValueError("Bond inputs exceed the supported numeric range")
        cash_flows.append({"period": period, "years": period / payments_per_year,
                           "cash_flow": cash_flow, "present_value": present_value})
        present_values.append(present_value)
    try:
        price = math.fsum(present_values)
    except OverflowError as exc:
        raise ValueError("Bond price exceeds the supported numeric range") from exc
    if price <= 0 or not math.isfinite(price):
        raise ValueError("Bond price is outside the supported numeric range")
    macaulay_duration = math.fsum(item["years"] * (item["present_value"] / price) for item in cash_flows)
    modified_duration = macaulay_duration / (1 + periodic_yield)
    convexity = math.fsum((item["present_value"] / price) * item["period"] * (item["period"] + 1)
                         for item in cash_flows) / (1 + periodic_yield) ** 2 / payments_per_year**2
    current_yield = face * coupon_rate / price
    if not all(math.isfinite(value) for value in (modified_duration, convexity, current_yield, price / face * 100)):
        raise ValueError("Bond risk metrics exceed the supported numeric range")
    classification = "par" if math.isclose(price, face, rel_tol=1e-12) else "discount" if price < face else "premium"
    warnings = []
    if yield_rate < 0:
        warnings.append("The supplied yield is negative; confirm this reflects the intended market convention.")
    if maturity > 30:
        warnings.append("Long-maturity duration and convexity imply high sensitivity to yield changes.")

    return build_audit_result(
        analysis_type="fixed_rate_bond",
        inputs={"face_value": face, "annual_coupon_rate": coupon_rate, "years_to_maturity": maturity,
                "annual_yield": yield_rate, "payments_per_year": payments_per_year,
                "compounding": "nominal yield compounded at payment frequency"},
        formulas=[
            {"name": "price", "expression": "Price = Σ Cash Flow_t / (1 + Yield/Frequency)^t"},
            {"name": "macaulay_duration", "expression": "Macaulay Duration = Σ(Time_t × PV_t) / Price"},
            {"name": "modified_duration", "expression": "Modified Duration = Macaulay Duration / (1 + Yield/Frequency)"},
            {"name": "convexity", "expression": "Convexity = Σ(PV_t × t × (t+1)) / (Price × (1+y)^2 × Frequency^2)"},
        ],
        methodology=["Values contractual fixed coupons and principal using one flat yield-to-maturity.",
                     "Assumes settlement on a coupon date immediately after payment, with one full period to the next coupon; accrued interest is zero.",
                     "Excludes taxes, fees, default risk, and embedded options; does not price settlement between coupon dates."],
        warnings=warnings,
        calculation_trace=[calculation_step("discount_cash_flows", "Discount every coupon and principal payment.",
                                            formula="PV_t = CF_t / (1 + annual_yield/frequency)^t",
                                            inputs={"periodic_coupon": coupon, "periodic_yield": periodic_yield,
                                                    "period_count": periods}, result=cash_flows)],
        outputs={"price": price, "price_per_100_face": price / face * 100, "classification": classification,
                 "annual_coupon": face * coupon_rate, "current_yield": current_yield,
                 "macaulay_duration_years": macaulay_duration, "modified_duration_years": modified_duration,
                 "convexity": convexity, "cash_flows": cash_flows},
    )
