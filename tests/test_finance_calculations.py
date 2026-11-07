"""Focused tests for Falcon's deterministic finance calculation layer."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

import pytest

from app import finance
from app.finance.audit import build_audit_result, finite_number, json_safe
from app.finance.business import analyze_budget, analyze_unit_economics, forecast_cash_flow
from app.finance.portfolio import analyze_portfolio
from app.finance.valuation import (
    calculate_trading_multiples,
    comparable_company_valuation,
    discounted_cash_flow,
)


def assert_audit_result(result: dict[str, Any], analysis_type: str) -> None:
    """Assert the common contract and strict JSON serializability."""

    assert result["analysis_type"] == analysis_type
    assert result["contract_version"] == "1.0"
    assert isinstance(result["inputs"], dict)
    assert isinstance(result["formulas"], list)
    assert isinstance(result["methodology"], list)
    assert isinstance(result["warnings"], list)
    assert isinstance(result["calculation_trace"], list)
    assert isinstance(result["outputs"], dict)
    json.dumps(result, allow_nan=False)


def test_finance_package_exports_stable_public_engines() -> None:
    expected = {
        "CALCULATION_CONTRACT_VERSION",
        "analyze_budget",
        "analyze_portfolio",
        "analyze_unit_economics",
        "calculate_trading_multiples",
        "comparable_company_valuation",
        "discounted_cash_flow",
        "forecast_cash_flow",
    }

    assert set(finance.__all__) == expected
    assert finance.CALCULATION_CONTRACT_VERSION == "1.0"
    for name in expected - {"CALCULATION_CONTRACT_VERSION"}:
        assert callable(getattr(finance, name))


def test_json_safe_recurses_and_rejects_non_finite_float_and_decimal_values() -> None:
    converted = json_safe(
        {
            7: Decimal("1.2500000000001"),
            "sequence": (0.1 + 0.2, float("nan"), Decimal("Infinity")),
            "set": {"beta", "alpha"},
        }
    )

    assert converted == {
        "7": 1.25,
        "sequence": [0.3, None, None],
        "set": ["alpha", "beta"],
    }
    json.dumps(converted, allow_nan=False)


def test_audit_envelope_deduplicates_warnings_and_sanitizes_outputs() -> None:
    result = build_audit_result(
        analysis_type="test_analysis",
        inputs={"amount": Decimal("2.5")},
        outputs={"ratio": float("inf")},
        formulas=[{"name": "identity", "expression": "y = x"}],
        methodology=["Use the supplied input."],
        warnings=["review", "review", ""],
    )

    assert result["warnings"] == ["review"]
    assert result["inputs"]["amount"] == 2.5
    assert result["outputs"]["ratio"] is None
    assert_audit_result(result, "test_analysis")


@pytest.mark.parametrize("value", [True, None, "not-a-number", float("nan"), float("inf")])
def test_finite_number_rejects_non_numeric_or_non_finite_values(value: Any) -> None:
    with pytest.raises(ValueError, match="amount must be"):
        finite_number(value, "amount")


def test_discounted_cash_flow_recalculates_scenarios_and_sensitivity() -> None:
    result = discounted_cash_flow(
        base_free_cash_flow=100,
        growth_rates=[0.10, 0.05],
        discount_rate=0.10,
        terminal_growth_rate=0.03,
        net_debt=100,
        shares_outstanding=10,
        scenarios={
            "bull": {
                "growth_rate_adjustment": 0.02,
                "discount_rate_adjustment": -0.01,
                "terminal_growth_rate_adjustment": 0.005,
            }
        },
        sensitivity_discount_rates=[0.03, 0.10],
        sensitivity_terminal_growth_rates=[0.03, 0.04],
    )

    assert_audit_result(result, "discounted_cash_flow")
    assert result["inputs"]["cash_flow_basis"] == "unspecified"
    assert any("accounting basis is unspecified" in item for item in result["warnings"])
    assert any("unlevered basis is not verified" in item for item in result["methodology"])
    assert any("only economically consistent" in item for item in result["methodology"])
    base = result["outputs"]["base_case"]
    assert base["forecast"][0] == {
        "year": 1,
        "growth_rate": 0.1,
        "projected_free_cash_flow": 110.0,
        "discount_factor": 1.1,
        "present_value": 100.0,
    }
    assert base["enterprise_value"] == pytest.approx(1600.0)
    assert base["equity_value"] == pytest.approx(1500.0)
    assert base["value_per_share"] == pytest.approx(150.0)

    bull = result["outputs"]["scenarios"]["bull"]
    assert bull["assumptions"]["growth_rates"] == [0.12, 0.07]
    assert bull["assumptions"]["discount_rate"] == pytest.approx(0.09)
    assert bull["assumptions"]["terminal_growth_rate"] == pytest.approx(0.035)
    assert bull["enterprise_value"] > base["enterprise_value"]

    cells = result["outputs"]["sensitivity"]["cells"]
    invalid_cells = [cell for cell in cells if cell["enterprise_value"] is None]
    assert len(cells) == 4
    assert len(invalid_cells) == 2
    assert all(cell["discount_rate"] == 0.03 for cell in invalid_cells)
    assert any("sensitivity cell was omitted" in warning for warning in result["warnings"])


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"growth_rates": []}, "growth_rates must contain"),
        ({"discount_rate": 0.03}, "discount_rate must exceed terminal_growth_rate"),
        ({"shares_outstanding": 0}, "shares_outstanding must be greater than zero"),
        ({"scenarios": {"base": {}}}, "'base' is reserved"),
        ({"scenarios": {"short": {"growth_rates": [0.01]}}}, "must match the base forecast length"),
        ({"sensitivity_discount_rates": []}, "sensitivity_discount_rates must contain"),
        ({"cash_flow_basis": "verified"}, "cash_flow_basis must be"),
    ],
)
def test_discounted_cash_flow_validates_model_assumptions(
    overrides: dict[str, Any],
    message: str,
) -> None:
    inputs: dict[str, Any] = {
        "base_free_cash_flow": 100,
        "growth_rates": [0.05, 0.04],
        "discount_rate": 0.10,
        "terminal_growth_rate": 0.03,
    }
    inputs.update(overrides)

    with pytest.raises(ValueError, match=message):
        discounted_cash_flow(**inputs)


def test_discounted_cash_flow_rejects_nonfinite_intermediate_value() -> None:
    with pytest.raises(ValueError, match="projected cash flow exceeds the finite model range"):
        discounted_cash_flow(
            base_free_cash_flow=1e308,
            growth_rates=[1.0],
            discount_rate=0.1,
            terminal_growth_rate=0.03,
        )


def test_calculate_trading_multiples_uses_correct_value_bases() -> None:
    result = calculate_trading_multiples(
        {
            "name": "Comparable A",
            "enterprise_value": 600,
            "market_cap": 500,
            "revenue": 200,
            "ebitda": 50,
            "net_income": 25,
        }
    )

    assert_audit_result(result, "trading_multiples")
    assert result["outputs"]["multiples"] == {
        "ev_revenue": 3.0,
        "ev_ebitda": 12.0,
        "price_earnings": 20.0,
    }
    assert len(result["calculation_trace"]) == 3


def test_trading_multiples_omit_missing_and_non_positive_denominators() -> None:
    result = calculate_trading_multiples(
        {
            "enterprise_value": 100,
            "market_cap": 80,
            "revenue": 0,
            "ebitda": -5,
            "net_income": None,
        }
    )

    assert result["outputs"]["multiples"] == {
        "ev_revenue": None,
        "ev_ebitda": None,
        "price_earnings": None,
    }
    assert len(result["warnings"]) == 3
    assert_audit_result(result, "trading_multiples")


def test_trading_multiples_omit_non_positive_value_numerators() -> None:
    result = calculate_trading_multiples(
        {
            "name": "Non-positive values",
            "enterprise_value": -100,
            "market_cap": 0,
            "revenue": 50,
            "ebitda": 10,
            "net_income": 5,
        }
    )

    assert result["outputs"]["multiples"] == {
        "ev_revenue": None,
        "ev_ebitda": None,
        "price_earnings": None,
    }
    assert sum("enterprise_value is non-positive" in warning for warning in result["warnings"]) == 2
    assert any("market_cap is non-positive" in warning for warning in result["warnings"])
    assert result["calculation_trace"] == []


def test_comparable_company_valuation_selects_medians_and_builds_consensus() -> None:
    result = comparable_company_valuation(
        target_financials={
            "revenue": 100,
            "ebitda": 20,
            "net_income": 8,
            "net_debt": 30,
            "shares_outstanding": 10,
        },
        comparable_companies=[
            {
                "name": "A",
                "enterprise_value": 400,
                "market_cap": 300,
                "revenue": 100,
                "ebitda": 25,
                "net_income": 15,
            },
            {
                "name": "B",
                "enterprise_value": 750,
                "market_cap": 480,
                "revenue": 150,
                "ebitda": 50,
                "net_income": 24,
            },
        ],
    )

    assert_audit_result(result, "comparable_company_valuation")
    summary = result["outputs"]["multiple_summary"]
    assert summary["ev_revenue"]["selected"] == pytest.approx(4.5)
    assert summary["ev_ebitda"]["selected"] == pytest.approx(15.5)
    assert summary["price_earnings"]["selected"] == pytest.approx(20.0)

    implied = result["outputs"]["implied_valuations"]
    assert implied["ev_revenue"]["equity_value"] == pytest.approx(420.0)
    assert implied["ev_revenue"]["value_per_share"] == pytest.approx(42.0)
    assert implied["ev_ebitda"]["equity_value"] == pytest.approx(280.0)
    assert implied["price_earnings"]["equity_value"] == pytest.approx(160.0)
    assert result["outputs"]["consensus"] == {
        "method": "median_of_available_implied_equity_values",
        "equity_value": 280.0,
        "value_per_share": 28.0,
        "minimum_equity_value": 160.0,
        "maximum_equity_value": 420.0,
        "estimate_count": 3,
    }


@pytest.mark.parametrize(
    ("comparables", "statistic", "message"),
    [
        ([], "median", "comparable_companies must contain"),
        ([{"revenue": 1}], "mode", "selected_statistic must be"),
    ],
)
def test_comparable_company_valuation_validates_selection(
    comparables: list[dict[str, Any]],
    statistic: str,
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        comparable_company_valuation(
            target_financials={"revenue": 10},
            comparable_companies=comparables,
            selected_statistic=statistic,
        )


def test_portfolio_analysis_calculates_returns_risk_drawdown_and_concentration() -> None:
    result = analyze_portfolio(
        holdings=[
            {"name": "A", "weight": 0.6, "returns": [0.10, -0.05, 0.02, -0.02]},
            {"name": "B", "weight": 0.4, "returns": [0.00, 0.05, -0.01, -0.03]},
        ],
        periods_per_year=4,
        risk_free_rate=0.01,
        confidence_level=0.75,
    )

    assert_audit_result(result, "portfolio_analysis")
    outputs = result["outputs"]
    assert outputs["periodic_portfolio_returns"] == pytest.approx([0.06, -0.01, 0.008, -0.024])
    assert outputs["return_metrics"]["total_return"] == pytest.approx(0.0324081152)
    assert outputs["return_metrics"]["annualized_arithmetic_return"] == pytest.approx(0.034)
    assert outputs["risk_metrics"]["maximum_drawdown"] == pytest.approx(0.02603008)
    assert outputs["risk_metrics"]["drawdown_peak_period_index"] == 1
    assert outputs["risk_metrics"]["drawdown_trough_period_index"] == 4
    assert outputs["risk_metrics"]["historical_value_at_risk"] == pytest.approx(0.0135)
    assert outputs["risk_metrics"]["historical_expected_shortfall"] == pytest.approx(0.024)

    concentration = outputs["exposure_and_concentration"]
    assert concentration["gross_exposure"] == pytest.approx(1.0)
    assert concentration["herfindahl_hirschman_index"] == pytest.approx(0.52)
    assert concentration["effective_number_of_holdings"] == pytest.approx(1 / 0.52)
    variance_contributions = sum(item["period_variance_contribution"] for item in outputs["asset_statistics"])
    assert variance_contributions == pytest.approx(outputs["risk_metrics"]["period_volatility"] ** 2)


def test_portfolio_normalizes_weights_and_handles_zero_volatility() -> None:
    result = analyze_portfolio(
        holdings=[
            {"name": "A", "weight": 2, "returns": [0.01, 0.01]},
            {"name": "B", "weight": 1, "returns": [0.01, 0.01]},
        ],
        periods_per_year=12,
        normalize_weights=True,
    )

    assert [item["effective_weight"] for item in result["inputs"]["holdings"]] == pytest.approx([2 / 3, 1 / 3])
    assert result["outputs"]["exposure_and_concentration"]["net_exposure"] == pytest.approx(1.0)
    assert result["outputs"]["risk_metrics"]["annualized_volatility"] == 0.0
    assert result["outputs"]["risk_metrics"]["sharpe_ratio"] is None
    assert result["outputs"]["risk_metrics"]["sortino_ratio"] is None
    assert any("normalized" in warning for warning in result["warnings"])
    assert_audit_result(result, "portfolio_analysis")


def test_portfolio_stress_scenario_uses_effective_weights_and_audits_contributions() -> None:
    result = analyze_portfolio(
        holdings=[
            {"name": "A", "weight": 0.6, "returns": [0.01, -0.02]},
            {"name": "B", "weight": 0.2, "returns": [0.02, -0.01]},
        ],
        normalize_weights=True,
        scenarios=[{"name": "Selloff", "shocks": {"A": -0.2, "B": -0.3}}],
    )
    case = result["outputs"]["stress_scenarios"][0]
    assert case["portfolio_return"] == pytest.approx(-0.225)
    assert sum(item["return_contribution"] for item in case["contributions"]) == pytest.approx(-0.225)
    assert result["inputs"]["scenarios"][0]["shocks"] == {"A": -0.2, "B": -0.3}
    assert any(step["step"] == "portfolio_stress_scenarios" for step in result["calculation_trace"])


def test_portfolio_stress_scenario_rejects_unknown_holding() -> None:
    with pytest.raises(ValueError, match="unknown holdings"):
        analyze_portfolio(
            holdings=[{"name": "A", "weight": 1, "returns": [0.01, 0.02]}],
            scenarios=[{"name": "Invalid", "shocks": {"B": -0.2}}],
        )


@pytest.mark.parametrize(
    ("inputs", "message"),
    [
        ({"holdings": []}, "holdings must contain"),
        (
            {
                "holdings": [
                    {"name": "same", "weight": 0.5, "returns": [0.01]},
                    {"name": "same", "weight": 0.5, "returns": [0.01]},
                ]
            },
            "holding names must be unique",
        ),
        (
            {
                "holdings": [
                    {"name": "A", "weight": 0.5, "returns": [0.01, 0.02]},
                    {"name": "B", "weight": 0.5, "returns": [0.01]},
                ]
            },
            "same number of aligned return observations",
        ),
        ({"holdings": [{"name": "A", "weight": 1, "returns": [-1]}]}, "must be greater than -1.0"),
        ({"holdings": [{"name": "A", "weight": 0, "returns": [0]}]}, "gross exposure must be greater"),
        (
            {
                "holdings": [
                    {"name": "A", "weight": 1, "returns": [0]},
                    {"name": "B", "weight": -1, "returns": [0]},
                ],
                "normalize_weights": True,
            },
            "zero net sum cannot be normalized",
        ),
        ({"holdings": [{"name": "A", "weight": 1, "returns": [0]}], "confidence_level": 1}, "between 0 and 1"),
    ],
)
def test_portfolio_validates_inputs(inputs: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        analyze_portfolio(**inputs)


def test_cash_flow_forecast_carries_cash_and_identifies_shortfall() -> None:
    result = forecast_cash_flow(
        opening_cash=100,
        periods=[
            {
                "period": "January",
                "revenue": 100,
                "other_inflows": 10,
                "cost_of_goods_sold": 30,
                "operating_expenses": 40,
                "capital_expenditures": 5,
                "debt_service": 3,
                "taxes": 2,
                "other_outflows": 1,
            },
            {
                "period": "February",
                "revenue": 50,
                "cost_of_goods_sold": 20,
                "operating_expenses": 200,
            },
        ],
    )

    assert_audit_result(result, "cash_flow_forecast")
    january, february = result["outputs"]["forecast"]
    assert january["total_inflows"] == pytest.approx(110)
    assert january["operating_cash_flow"] == pytest.approx(38)
    assert january["free_cash_flow_after_capex"] == pytest.approx(33)
    assert january["net_cash_flow"] == pytest.approx(29)
    assert january["closing_cash"] == pytest.approx(129)
    assert february["opening_cash"] == pytest.approx(129)
    assert february["net_cash_flow"] == pytest.approx(-170)
    assert february["closing_cash"] == pytest.approx(-41)
    assert result["outputs"]["summary"]["first_cash_shortfall_period"] == "February"
    assert result["outputs"]["summary"]["ending_cash"] == pytest.approx(-41)
    assert result["outputs"]["summary"]["cash_runway_periods"] == 0.0
    assert any("February" in warning for warning in result["warnings"])


@pytest.mark.parametrize(
    ("inputs", "message"),
    [
        ({"opening_cash": 0, "periods": []}, "periods must contain"),
        (
            {
                "opening_cash": 0,
                "periods": [{"period": "one", "revenue": 1}, {"period": "one", "revenue": 2}],
            },
            "period labels must be unique",
        ),
        ({"opening_cash": 0, "periods": [{"revenue": -1}]}, "must be greater than or equal to zero"),
        ({"opening_cash": 0, "periods": [{"revenue": 1}], "periods_per_year": True}, "positive integer"),
    ],
)
def test_cash_flow_forecast_validates_inputs(inputs: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        forecast_cash_flow(**inputs)


def test_budget_analysis_classifies_variances_and_operating_profit() -> None:
    result = analyze_budget(
        categories=[
            {"name": "Sales", "category_type": "revenue", "budget": 100, "actual": 110},
            {"name": "Payroll", "category_type": "expense", "budget": 60, "actual": 75},
            {"name": "Other", "category_type": "other", "budget": 0, "actual": 5},
        ],
        materiality_threshold=0.10,
    )

    assert_audit_result(result, "budget_variance")
    sales, payroll, other = result["outputs"]["categories"]
    assert (sales["variance"], sales["status"], sales["is_material"]) == (10.0, "favorable", True)
    assert (payroll["variance"], payroll["status"], payroll["is_material"]) == (15.0, "unfavorable", True)
    assert other["variance_percent"] is None
    assert other["status"] == "not_classified"
    assert result["outputs"]["material_category_names"] == ["Sales", "Payroll"]
    assert result["outputs"]["unfavorable_category_names"] == ["Payroll"]
    totals = result["outputs"]["totals"]
    assert totals["budget_operating_profit"] == pytest.approx(40)
    assert totals["actual_operating_profit"] == pytest.approx(35)
    assert totals["operating_profit_variance"] == pytest.approx(-5)


@pytest.mark.parametrize(
    ("categories", "message"),
    [
        ([], "categories must contain"),
        ([{"name": "A", "budget": 1, "actual": 1, "category_type": "asset"}], "category_type must be"),
        (
            [
                {"name": "A", "budget": 1, "actual": 1},
                {"name": "A", "budget": 2, "actual": 2},
            ],
            "budget category names must be unique",
        ),
        ([{"name": "A", "budget": 1, "actual": 1, "favorable_when": "sideways"}], "favorable_when must be"),
    ],
)
def test_budget_analysis_validates_inputs(categories: list[dict[str, Any]], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        analyze_budget(categories=categories)


def test_unit_economics_calculates_break_even_profit_and_customer_metrics() -> None:
    result = analyze_unit_economics(
        selling_price_per_unit=50,
        variable_cost_per_unit=20,
        fixed_costs=300,
        expected_units=20,
        customer_acquisition_cost=100,
        customer_lifetime_units=10,
    )

    assert_audit_result(result, "unit_economics")
    assert result["outputs"]["per_unit"] == {
        "contribution_per_unit": 30.0,
        "contribution_margin_rate": 0.6,
    }
    assert result["outputs"]["break_even"] == {
        "break_even_units_exact": 10.0,
        "break_even_whole_units": 10,
        "break_even_revenue": 500.0,
    }
    expected = result["outputs"]["at_expected_volume"]
    assert expected["projected_revenue"] == pytest.approx(1000)
    assert expected["projected_operating_profit"] == pytest.approx(300)
    assert expected["operating_margin"] == pytest.approx(0.3)
    assert expected["margin_of_safety_rate"] == pytest.approx(0.5)
    customer = result["outputs"]["customer_economics"]
    assert customer["lifetime_contribution_value"] == pytest.approx(300)
    assert customer["ltv_to_cac"] == pytest.approx(3)
    assert customer["cac_payback_units"] == pytest.approx(100 / 30)


def test_unit_economics_reports_undefined_break_even_and_ltv_to_zero_cac() -> None:
    result = analyze_unit_economics(
        selling_price_per_unit=10,
        variable_cost_per_unit=12,
        fixed_costs=100,
        expected_units=50,
        customer_acquisition_cost=0,
        customer_lifetime_units=5,
    )

    assert result["outputs"]["per_unit"]["contribution_per_unit"] == -2.0
    assert result["outputs"]["break_even"]["break_even_units_exact"] is None
    assert result["outputs"]["customer_economics"]["ltv_to_cac"] is None
    assert result["outputs"]["customer_economics"]["cac_payback_units"] is None
    assert any("finite break-even volume" in warning for warning in result["warnings"])
    assert any("acquisition cost is zero" in warning for warning in result["warnings"])
    assert_audit_result(result, "unit_economics")


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"selling_price_per_unit": -1}, "must be greater than or equal to zero"),
        ({"variable_cost_per_unit": -1}, "must be greater than or equal to zero"),
        ({"fixed_costs": -1}, "must be greater than or equal to zero"),
        ({"expected_units": -1}, "must be greater than or equal to zero"),
        ({"customer_acquisition_cost": -1}, "must be greater than or equal to zero"),
        ({"customer_lifetime_units": 0}, "must be greater than zero"),
    ],
)
def test_unit_economics_validates_non_negative_inputs(overrides: dict[str, Any], message: str) -> None:
    inputs: dict[str, Any] = {
        "selling_price_per_unit": 10,
        "variable_cost_per_unit": 5,
        "fixed_costs": 100,
        "expected_units": 20,
    }
    inputs.update(overrides)

    with pytest.raises(ValueError, match=message):
        analyze_unit_economics(**inputs)
