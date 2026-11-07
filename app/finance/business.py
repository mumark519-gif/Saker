"""Cash-flow, budgeting, and business unit-economics calculations."""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping, Sequence
from typing import Any

from app.finance.audit import (
    build_audit_result,
    calculation_step,
    finite_number,
    require_non_negative,
    require_positive,
)

_CASH_FLOW_FIELDS = (
    "revenue",
    "other_inflows",
    "cost_of_goods_sold",
    "operating_expenses",
    "capital_expenditures",
    "debt_service",
    "taxes",
    "other_outflows",
)


def forecast_cash_flow(
    *,
    opening_cash: float,
    periods: Sequence[Mapping[str, Any]],
    periods_per_year: int = 12,
) -> dict[str, Any]:
    """Create a direct-method cash forecast from explicit period assumptions.

    Periods support ``revenue``, ``other_inflows``, ``cost_of_goods_sold``,
    ``operating_expenses``, ``capital_expenditures``, ``debt_service``,
    ``taxes``, and ``other_outflows``.  Missing fields are treated as zero and
    all flow components must be non-negative.
    """

    starting_cash = finite_number(opening_cash, "opening_cash")
    if not periods:
        raise ValueError("periods must contain at least one forecast period")
    if isinstance(periods_per_year, bool) or not isinstance(periods_per_year, int) or periods_per_year <= 0:
        raise ValueError("periods_per_year must be a positive integer")

    parsed_periods: list[dict[str, Any]] = []
    period_labels: set[str] = set()
    for index, raw_period in enumerate(periods):
        label = str(raw_period.get("period") or f"period_{index + 1}")
        if label in period_labels:
            raise ValueError(f"period labels must be unique; duplicate: {label}")
        period_labels.add(label)
        parsed: dict[str, Any] = {"period": label}
        for field in _CASH_FLOW_FIELDS:
            parsed[field] = require_non_negative(raw_period.get(field, 0.0), f"periods[{index}].{field}")
        parsed_periods.append(parsed)

    warnings: list[str] = []
    if starting_cash < 0:
        warnings.append("Opening cash is negative, indicating an initial funding shortfall or overdraft.")
    forecast: list[dict[str, Any]] = []
    trace: list[dict[str, Any]] = []
    cash_balance = starting_cash
    first_shortfall_period: str | None = None
    total_inflows = 0.0
    total_outflows = 0.0
    net_cash_flows: list[float] = []
    for period in parsed_periods:
        opening_balance = cash_balance
        period_inflows = period["revenue"] + period["other_inflows"]
        operating_outflows = period["cost_of_goods_sold"] + period["operating_expenses"] + period["taxes"]
        operating_cash_flow = period_inflows - operating_outflows
        free_cash_flow = operating_cash_flow - period["capital_expenditures"]
        period_outflows = (
            operating_outflows
            + period["capital_expenditures"]
            + period["debt_service"]
            + period["other_outflows"]
        )
        net_cash_flow = period_inflows - period_outflows
        cash_balance = opening_balance + net_cash_flow
        if cash_balance < 0 and first_shortfall_period is None:
            first_shortfall_period = period["period"]
        result = {
            **period,
            "opening_cash": opening_balance,
            "total_inflows": period_inflows,
            "operating_outflows": operating_outflows,
            "operating_cash_flow": operating_cash_flow,
            "free_cash_flow_after_capex": free_cash_flow,
            "total_outflows": period_outflows,
            "net_cash_flow": net_cash_flow,
            "closing_cash": cash_balance,
        }
        forecast.append(result)
        total_inflows += period_inflows
        total_outflows += period_outflows
        net_cash_flows.append(net_cash_flow)
        trace.append(
            calculation_step(
                f"cash_flow_{period['period']}",
                f"Calculate direct-method cash flow and closing cash for {period['period']}.",
                formula=(
                    "inflows = revenue + other_inflows; outflows = COGS + operating_expenses + taxes + capex + "
                    "debt_service + other_outflows; net_cash_flow = inflows - outflows; closing_cash = opening_cash + net_cash_flow"
                ),
                inputs={"opening_cash": opening_balance, **{field: period[field] for field in _CASH_FLOW_FIELDS}},
                result=result,
            )
        )

    negative_flows = [-flow for flow in net_cash_flows if flow < 0]
    average_burn = statistics.fmean(negative_flows) if negative_flows else 0.0
    cash_runway_periods = max(cash_balance, 0.0) / average_burn if average_burn > 0 else None
    if first_shortfall_period is not None:
        warnings.append(f"Forecast cash becomes negative in {first_shortfall_period}.")
    if average_burn == 0:
        warnings.append("Cash runway is not applicable because no forecast period has negative net cash flow.")
    if any(period["revenue"] == 0 for period in parsed_periods):
        warnings.append("At least one forecast period has zero revenue; confirm this is an intentional assumption.")

    return build_audit_result(
        analysis_type="cash_flow_forecast",
        inputs={
            "opening_cash": starting_cash,
            "periods": parsed_periods,
            "periods_per_year": periods_per_year,
            "cash_flow_convention": "positive input amounts classified as inflows or outflows by field",
        },
        formulas=[
            {"name": "total_inflows", "expression": "Total Inflows = Revenue + Other Inflows"},
            {
                "name": "operating_cash_flow",
                "expression": "Operating Cash Flow = Total Inflows - COGS - Operating Expenses - Taxes",
            },
            {"name": "free_cash_flow", "expression": "Free Cash Flow = Operating Cash Flow - Capital Expenditures"},
            {"name": "net_cash_flow", "expression": "Net Cash Flow = Total Inflows - Total Outflows"},
            {"name": "closing_cash", "expression": "Closing Cash = Opening Cash + Net Cash Flow"},
            {
                "name": "cash_runway",
                "expression": "Runway Periods = max(Ending Cash, 0) / Mean(Absolute Negative Net Cash Flows)",
            },
        ],
        methodology=[
            "Uses a direct-method cash forecast and carries each period's closing balance into the next period.",
            "Treats missing cash-flow fields as zero and does not infer accrual timing, working capital, or financing assumptions.",
            "Calculates runway from the mean burn only across periods with negative net cash flow.",
            "periods_per_year is disclosed for downstream annualization but does not alter the supplied period cash flows.",
        ],
        warnings=warnings,
        calculation_trace=trace,
        outputs={
            "forecast": forecast,
            "summary": {
                "total_inflows": total_inflows,
                "total_outflows": total_outflows,
                "cumulative_net_cash_flow": total_inflows - total_outflows,
                "ending_cash": cash_balance,
                "minimum_closing_cash": min(item["closing_cash"] for item in forecast),
                "first_cash_shortfall_period": first_shortfall_period,
                "average_burn_per_negative_period": average_burn,
                "cash_runway_periods": cash_runway_periods,
                "cash_runway_years": cash_runway_periods / periods_per_year if cash_runway_periods is not None else None,
            },
        },
    )


def analyze_budget(
    *,
    categories: Sequence[Mapping[str, Any]],
    materiality_threshold: float = 0.10,
) -> dict[str, Any]:
    """Compare actuals with a category budget and classify favorability."""

    if not categories:
        raise ValueError("categories must contain at least one budget category")
    threshold = require_non_negative(materiality_threshold, "materiality_threshold")
    parsed_categories: list[dict[str, Any]] = []
    category_names: set[str] = set()
    warnings: list[str] = []
    trace: list[dict[str, Any]] = []
    totals = {
        "budget_revenue": 0.0,
        "actual_revenue": 0.0,
        "budget_expense": 0.0,
        "actual_expense": 0.0,
        "budget_other": 0.0,
        "actual_other": 0.0,
    }

    for index, raw_category in enumerate(categories):
        name = str(raw_category.get("name") or f"category_{index + 1}")
        if name in category_names:
            raise ValueError(f"budget category names must be unique; duplicate: {name}")
        category_names.add(name)
        category_type = str(raw_category.get("category_type") or "other").lower().strip()
        if category_type not in {"revenue", "expense", "other"}:
            raise ValueError(f"categories[{index}].category_type must be revenue, expense, or other")
        budget = finite_number(raw_category.get("budget"), f"categories[{index}].budget")
        actual = finite_number(raw_category.get("actual"), f"categories[{index}].actual")
        default_direction = "higher" if category_type == "revenue" else "lower" if category_type == "expense" else None
        raw_direction = raw_category.get("favorable_when", default_direction)
        favorable_when = None if raw_direction is None else str(raw_direction).lower().strip()
        if favorable_when not in {None, "higher", "lower"}:
            raise ValueError(f"categories[{index}].favorable_when must be higher or lower")
        variance = actual - budget
        variance_percent = variance / abs(budget) if budget != 0 else None
        if variance_percent is None and actual != 0:
            warnings.append(f"{name}: percentage variance is undefined because budget is zero.")
        favorable_variance = None
        status = "not_classified"
        if favorable_when is not None:
            favorable_variance = variance if favorable_when == "higher" else -variance
            status = "favorable" if favorable_variance > 0 else "unfavorable" if favorable_variance < 0 else "on_budget"
        else:
            warnings.append(f"{name}: favorability was not classified because favorable_when was not provided.")
        is_material = variance_percent is not None and abs(variance_percent) >= threshold
        result = {
            "name": name,
            "category_type": category_type,
            "budget": budget,
            "actual": actual,
            "variance": variance,
            "variance_percent": variance_percent,
            "favorable_when": favorable_when,
            "favorable_variance": favorable_variance,
            "status": status,
            "is_material": is_material,
        }
        parsed_categories.append(result)
        totals[f"budget_{category_type}"] += budget
        totals[f"actual_{category_type}"] += actual
        trace.append(
            calculation_step(
                f"budget_variance_{name}",
                f"Calculate budget variance and favorability for {name}.",
                formula=(
                    "variance = actual - budget; variance_percent = variance / abs(budget); "
                    "favorable_variance = variance if higher_is_favorable else -variance"
                ),
                inputs={
                    "budget": budget,
                    "actual": actual,
                    "category_type": category_type,
                    "favorable_when": favorable_when,
                    "materiality_threshold": threshold,
                },
                result=result,
            )
        )

    budget_operating_profit = totals["budget_revenue"] - totals["budget_expense"]
    actual_operating_profit = totals["actual_revenue"] - totals["actual_expense"]
    operating_profit_variance = actual_operating_profit - budget_operating_profit
    material_items = [item["name"] for item in parsed_categories if item["is_material"]]
    unfavorable_items = [item["name"] for item in parsed_categories if item["status"] == "unfavorable"]
    trace.append(
        calculation_step(
            "budget_operating_profit",
            "Aggregate revenue and expense categories into budget and actual operating profit.",
            formula="operating_profit = sum(revenue) - sum(expenses)",
            inputs=totals,
            result={
                "budget_operating_profit": budget_operating_profit,
                "actual_operating_profit": actual_operating_profit,
                "operating_profit_variance": operating_profit_variance,
            },
        )
    )

    return build_audit_result(
        analysis_type="budget_variance",
        inputs={"categories": list(categories), "materiality_threshold": threshold},
        formulas=[
            {"name": "variance", "expression": "Variance = Actual - Budget"},
            {
                "name": "variance_percent",
                "expression": "Variance % = (Actual - Budget) / abs(Budget)",
            },
            {
                "name": "favorable_variance",
                "expression": "Favorable Variance = Variance for revenue/higher-is-better; -Variance for expense/lower-is-better",
            },
            {"name": "operating_profit", "expression": "Operating Profit = Total Revenue - Total Expenses"},
        ],
        methodology=[
            "Calculates actual-minus-budget variance for every category.",
            "Defaults revenue to higher-is-favorable and expenses to lower-is-favorable; other categories require an explicit direction.",
            "Uses the absolute budget as the percentage denominator so sign conventions do not reverse variance magnitude.",
            "Excludes 'other' categories from operating profit while reporting their totals separately.",
        ],
        warnings=warnings,
        calculation_trace=trace,
        outputs={
            "categories": parsed_categories,
            "totals": {
                **totals,
                "budget_operating_profit": budget_operating_profit,
                "actual_operating_profit": actual_operating_profit,
                "operating_profit_variance": operating_profit_variance,
            },
            "material_category_names": material_items,
            "unfavorable_category_names": unfavorable_items,
        },
    )


def analyze_unit_economics(
    *,
    selling_price_per_unit: float,
    variable_cost_per_unit: float,
    fixed_costs: float,
    expected_units: float,
    customer_acquisition_cost: float | None = None,
    customer_lifetime_units: float = 1.0,
) -> dict[str, Any]:
    """Calculate contribution, break-even, operating, and optional LTV/CAC metrics."""

    price = require_non_negative(selling_price_per_unit, "selling_price_per_unit")
    variable_cost = require_non_negative(variable_cost_per_unit, "variable_cost_per_unit")
    fixed = require_non_negative(fixed_costs, "fixed_costs")
    units = require_non_negative(expected_units, "expected_units")
    acquisition_cost = (
        None if customer_acquisition_cost is None else require_non_negative(customer_acquisition_cost, "customer_acquisition_cost")
    )
    lifetime_units = require_positive(customer_lifetime_units, "customer_lifetime_units")

    warnings: list[str] = []
    contribution_per_unit = price - variable_cost
    contribution_margin_rate = contribution_per_unit / price if price > 0 else None
    break_even_units_exact = fixed / contribution_per_unit if contribution_per_unit > 0 else None
    break_even_whole_units = math.ceil(break_even_units_exact) if break_even_units_exact is not None else None
    break_even_revenue = break_even_units_exact * price if break_even_units_exact is not None else None
    projected_revenue = price * units
    projected_variable_cost = variable_cost * units
    projected_contribution = contribution_per_unit * units
    projected_operating_profit = projected_contribution - fixed
    operating_margin = projected_operating_profit / projected_revenue if projected_revenue > 0 else None
    margin_of_safety_units = units - break_even_units_exact if break_even_units_exact is not None else None
    margin_of_safety_rate = margin_of_safety_units / units if margin_of_safety_units is not None and units > 0 else None

    if price == 0:
        warnings.append("Selling price is zero, so percentage margins are undefined.")
    if contribution_per_unit <= 0:
        warnings.append("Contribution per unit is non-positive; a finite break-even volume does not exist.")
    if projected_operating_profit < 0:
        warnings.append("Expected volume produces a projected operating loss before financing and taxes.")
    if break_even_units_exact is not None and units < break_even_units_exact:
        warnings.append("Expected volume is below break-even volume.")

    customer_metrics = None
    if acquisition_cost is not None:
        lifetime_contribution = contribution_per_unit * lifetime_units
        ltv_to_cac = lifetime_contribution / acquisition_cost if acquisition_cost > 0 else None
        payback_units = acquisition_cost / contribution_per_unit if contribution_per_unit > 0 else None
        customer_metrics = {
            "customer_acquisition_cost": acquisition_cost,
            "customer_lifetime_units": lifetime_units,
            "lifetime_contribution_value": lifetime_contribution,
            "ltv_to_cac": ltv_to_cac,
            "cac_payback_units": payback_units,
        }
        if acquisition_cost == 0:
            warnings.append("LTV/CAC is undefined because customer acquisition cost is zero.")
        if ltv_to_cac is not None and ltv_to_cac < 1:
            warnings.append("Lifetime contribution value is below customer acquisition cost (LTV/CAC below 1.0).")

    trace = [
        calculation_step(
            "unit_contribution",
            "Calculate contribution per unit and contribution margin.",
            formula="contribution_per_unit = selling_price_per_unit - variable_cost_per_unit",
            inputs={"selling_price_per_unit": price, "variable_cost_per_unit": variable_cost},
            result={"contribution_per_unit": contribution_per_unit, "contribution_margin_rate": contribution_margin_rate},
        ),
        calculation_step(
            "unit_break_even",
            "Calculate exact and whole-unit break-even volume.",
            formula="break_even_units = fixed_costs / contribution_per_unit",
            inputs={"fixed_costs": fixed, "contribution_per_unit": contribution_per_unit},
            result={
                "break_even_units_exact": break_even_units_exact,
                "break_even_whole_units": break_even_whole_units,
                "break_even_revenue": break_even_revenue,
            },
        ),
        calculation_step(
            "projected_unit_economics",
            "Calculate projected revenue, contribution, and operating profit at expected volume.",
            formula=(
                "revenue = price * units; contribution = contribution_per_unit * units; "
                "operating_profit = contribution - fixed_costs"
            ),
            inputs={
                "selling_price_per_unit": price,
                "variable_cost_per_unit": variable_cost,
                "expected_units": units,
                "fixed_costs": fixed,
            },
            result={
                "projected_revenue": projected_revenue,
                "projected_variable_cost": projected_variable_cost,
                "projected_contribution": projected_contribution,
                "projected_operating_profit": projected_operating_profit,
            },
        ),
    ]
    if customer_metrics is not None:
        trace.append(
            calculation_step(
                "customer_economics",
                "Estimate contribution-based lifetime value and acquisition payback.",
                formula=(
                    "lifetime_contribution = contribution_per_unit * customer_lifetime_units; "
                    "LTV/CAC = lifetime_contribution / CAC; payback_units = CAC / contribution_per_unit"
                ),
                inputs={
                    "contribution_per_unit": contribution_per_unit,
                    "customer_lifetime_units": lifetime_units,
                    "customer_acquisition_cost": acquisition_cost,
                },
                result=customer_metrics,
            )
        )

    return build_audit_result(
        analysis_type="unit_economics",
        inputs={
            "selling_price_per_unit": price,
            "variable_cost_per_unit": variable_cost,
            "fixed_costs": fixed,
            "expected_units": units,
            "customer_acquisition_cost": acquisition_cost,
            "customer_lifetime_units": lifetime_units,
        },
        formulas=[
            {"name": "contribution_per_unit", "expression": "Contribution/Unit = Price/Unit - Variable Cost/Unit"},
            {"name": "contribution_margin", "expression": "Contribution Margin % = Contribution/Unit / Price/Unit"},
            {"name": "break_even_units", "expression": "Break-even Units = Fixed Costs / Contribution/Unit"},
            {"name": "operating_profit", "expression": "Operating Profit = Contribution/Unit * Expected Units - Fixed Costs"},
            {"name": "lifetime_contribution", "expression": "Contribution LTV = Contribution/Unit * Customer Lifetime Units"},
            {"name": "ltv_to_cac", "expression": "LTV/CAC = Contribution LTV / Customer Acquisition Cost"},
        ],
        methodology=[
            "Uses a single-product contribution-margin model with explicit per-unit price and variable cost.",
            "Rounds only the operational whole-unit break-even output upward; exact break-even remains available.",
            "Treats customer lifetime value as contribution value, not revenue, and does not discount future contributions.",
            "Excludes interest, taxes, working capital, and capacity constraints unless they are embedded in supplied costs.",
        ],
        warnings=warnings,
        calculation_trace=trace,
        outputs={
            "per_unit": {
                "contribution_per_unit": contribution_per_unit,
                "contribution_margin_rate": contribution_margin_rate,
            },
            "break_even": {
                "break_even_units_exact": break_even_units_exact,
                "break_even_whole_units": break_even_whole_units,
                "break_even_revenue": break_even_revenue,
            },
            "at_expected_volume": {
                "projected_revenue": projected_revenue,
                "projected_variable_cost": projected_variable_cost,
                "projected_contribution": projected_contribution,
                "projected_operating_profit": projected_operating_profit,
                "operating_margin": operating_margin,
                "margin_of_safety_units": margin_of_safety_units,
                "margin_of_safety_rate": margin_of_safety_rate,
            },
            "customer_economics": customer_metrics,
        },
    )
