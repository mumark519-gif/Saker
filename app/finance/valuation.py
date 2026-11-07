"""Deterministic company valuation calculations for Falcon Finance."""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping, Sequence
from typing import Any

from app.finance.audit import (
    build_audit_result,
    calculation_step,
    finite_number,
    require_positive,
    require_rate,
)

DCF_FORMULAS = [
    {
        "name": "projected_free_cash_flow",
        "expression": "FCF_t = FCF_(t-1) * (1 + growth_rate_t)",
    },
    {
        "name": "present_value_of_free_cash_flow",
        "expression": "PV(FCF_t) = FCF_t / (1 + discount_rate)^t",
    },
    {
        "name": "gordon_growth_terminal_value",
        "expression": "TV_n = FCF_n * (1 + terminal_growth_rate) / (discount_rate - terminal_growth_rate)",
    },
    {
        "name": "enterprise_value",
        "expression": "Enterprise Value = sum(PV(FCF_1..n)) + PV(TV_n)",
    },
    {
        "name": "equity_value",
        "expression": "Equity Value = Enterprise Value - Net Debt",
    },
    {
        "name": "value_per_share",
        "expression": "Value Per Share = Equity Value / Diluted Shares Outstanding",
    },
]


class FinanceCalculationRangeError(ValueError):
    """A model intermediate exceeded finite arithmetic and is unusable."""


def discounted_cash_flow(
    *,
    base_free_cash_flow: float,
    growth_rates: Sequence[float],
    discount_rate: float,
    terminal_growth_rate: float,
    net_debt: float = 0.0,
    shares_outstanding: float | None = None,
    cash_flow_basis: str = "unspecified",
    scenarios: Mapping[str, Mapping[str, Any]] | None = None,
    sensitivity_discount_rates: Sequence[float] | None = None,
    sensitivity_terminal_growth_rates: Sequence[float] | None = None,
) -> dict[str, Any]:
    """Build an enterprise-value DCF with scenario and sensitivity output.

    The caller must establish that base free cash flow is suitable for an
    enterprise-value DCF; this deterministic calculation cannot verify its
    accounting basis. All rates are decimal fractions (``0.10`` means 10%). ``net_debt`` is
    debt minus cash, so it may be negative for a net-cash company.  Scenario
    definitions may provide explicit ``growth_rates``, ``discount_rate``, or
    ``terminal_growth_rate`` values, or the corresponding
    ``*_adjustment`` values.  The base case is always included.
    """

    base_fcf = finite_number(base_free_cash_flow, "base_free_cash_flow")
    if not growth_rates:
        raise ValueError("growth_rates must contain at least one forecast period")
    parsed_growth_rates = [require_rate(value, f"growth_rates[{index}]") for index, value in enumerate(growth_rates)]
    wacc = require_rate(discount_rate, "discount_rate")
    terminal_growth = require_rate(terminal_growth_rate, "terminal_growth_rate")
    debt_less_cash = finite_number(net_debt, "net_debt")
    diluted_shares = None if shares_outstanding is None else require_positive(shares_outstanding, "shares_outstanding")
    if cash_flow_basis not in {"unspecified", "operating_cash_flow_less_capex_proxy", "user_supplied_unverified", "analyst_supplied_fcff_components_unverified"}:
        raise ValueError("cash_flow_basis must be a supported unlevered-cash-flow classification")
    _validate_terminal_spread(wacc, terminal_growth, "base case")

    warnings: list[str] = []
    if cash_flow_basis == "operating_cash_flow_less_capex_proxy":
        warnings.append("Operating cash flow less capex is a proxy, not verified unlevered free cash flow; the enterprise-to-equity bridge may require financing, tax, and accounting adjustments.")
    elif cash_flow_basis == "user_supplied_unverified":
        warnings.append("User-supplied cash flow is not independently verified as unlevered; confirm its basis before using the enterprise-to-equity bridge.")
    elif cash_flow_basis == "analyst_supplied_fcff_components_unverified":
        warnings.append("FCFF was calculated from analyst-supplied EBIT, tax, depreciation/amortization, capex and working-capital inputs; verify source periods, tax and accounting treatment before using the enterprise-to-equity bridge.")
    else:
        warnings.append("Cash-flow accounting basis is unspecified; confirm unlevered free cash flow before interpreting enterprise and equity values.")
    if base_fcf <= 0:
        warnings.append("Base free cash flow is non-positive; DCF conclusions may be unstable or not meaningful.")
    if wacc - terminal_growth < 0.02:
        warnings.append("The base terminal growth spread is below 2%; terminal value is highly sensitive to small rate changes.")
    if any(abs(rate) > 1 for rate in [*parsed_growth_rates, wacc, terminal_growth]):
        warnings.append("At least one rate exceeds 100%; confirm that all rates were supplied as decimal fractions.")

    base_case, base_trace, base_warnings = _run_dcf_case(
        name="base",
        base_free_cash_flow=base_fcf,
        growth_rates=parsed_growth_rates,
        discount_rate=wacc,
        terminal_growth_rate=terminal_growth,
        net_debt=debt_less_cash,
        shares_outstanding=diluted_shares,
    )
    warnings.extend(base_warnings)
    scenario_results: dict[str, Any] = {"base": base_case}
    scenario_trace = list(base_trace)

    for scenario_name in sorted((scenarios or {}).keys()):
        if scenario_name == "base":
            raise ValueError("'base' is reserved for the unadjusted DCF scenario")
        definition = scenarios[scenario_name]
        scenario_growth = _scenario_growth_rates(parsed_growth_rates, definition, scenario_name)
        scenario_wacc = _scenario_rate(wacc, definition, "discount_rate", scenario_name)
        scenario_terminal_growth = _scenario_rate(
            terminal_growth,
            definition,
            "terminal_growth_rate",
            scenario_name,
        )
        _validate_terminal_spread(scenario_wacc, scenario_terminal_growth, f"scenario '{scenario_name}'")
        result, trace, case_warnings = _run_dcf_case(
            name=scenario_name,
            base_free_cash_flow=base_fcf,
            growth_rates=scenario_growth,
            discount_rate=scenario_wacc,
            terminal_growth_rate=scenario_terminal_growth,
            net_debt=debt_less_cash,
            shares_outstanding=diluted_shares,
        )
        scenario_results[scenario_name] = result
        scenario_trace.extend(trace)
        warnings.extend(case_warnings)

    discount_grid = _sensitivity_rates(
        sensitivity_discount_rates,
        defaults=(wacc - 0.01, wacc, wacc + 0.01),
        label="sensitivity_discount_rates",
    )
    terminal_grid = _sensitivity_rates(
        sensitivity_terminal_growth_rates,
        defaults=(terminal_growth - 0.005, terminal_growth, terminal_growth + 0.005),
        label="sensitivity_terminal_growth_rates",
    )
    sensitivity: list[dict[str, Any]] = []
    sensitivity_trace: list[dict[str, Any]] = []
    for sensitivity_wacc in discount_grid:
        for sensitivity_growth in terminal_grid:
            if sensitivity_wacc <= sensitivity_growth:
                warnings.append(
                    "A sensitivity cell was omitted because discount_rate must exceed terminal_growth_rate: "
                    f"{sensitivity_wacc} <= {sensitivity_growth}."
                )
                sensitivity.append(
                    {
                        "discount_rate": sensitivity_wacc,
                        "terminal_growth_rate": sensitivity_growth,
                        "enterprise_value": None,
                        "equity_value": None,
                        "value_per_share": None,
                    }
                )
                continue
            cell, trace, cell_warnings = _run_dcf_case(
                name=f"sensitivity_{sensitivity_wacc}_{sensitivity_growth}",
                base_free_cash_flow=base_fcf,
                growth_rates=parsed_growth_rates,
                discount_rate=sensitivity_wacc,
                terminal_growth_rate=sensitivity_growth,
                net_debt=debt_less_cash,
                shares_outstanding=diluted_shares,
            )
            sensitivity.append(
                {
                    "discount_rate": sensitivity_wacc,
                    "terminal_growth_rate": sensitivity_growth,
                    "enterprise_value": cell["enterprise_value"],
                    "equity_value": cell["equity_value"],
                    "value_per_share": cell["value_per_share"],
                }
            )
            sensitivity_trace.append(trace[-1])
            warnings.extend(cell_warnings)

    raw_inputs = {
        "base_free_cash_flow": base_fcf,
        "cash_flow_basis": cash_flow_basis,
        "growth_rates": parsed_growth_rates,
        "discount_rate": wacc,
        "terminal_growth_rate": terminal_growth,
        "net_debt": debt_less_cash,
        "shares_outstanding": diluted_shares,
        "scenarios": scenarios or {},
        "sensitivity_discount_rates": discount_grid,
        "sensitivity_terminal_growth_rates": terminal_grid,
        "rate_convention": "decimal_fraction",
    }
    return build_audit_result(
        analysis_type="discounted_cash_flow",
        inputs=raw_inputs,
        formulas=DCF_FORMULAS,
        methodology=[
            "Projects the supplied base cash flow sequentially; its unlevered basis is not verified by this calculator.",
            "Discounts forecast cash flows and a Gordon Growth terminal value at the supplied discount rate.",
            "Treats discounted cash flows as enterprise value, subtracts net debt and optionally divides by diluted shares; this bridge is only economically consistent when the supplied cash flow is unlevered.",
            "Recalculates the complete model for every scenario and sensitivity cell; no interpolation is used.",
            "This deterministic model does not fetch market data and is not investment advice.",
        ],
        warnings=warnings,
        calculation_trace=[*scenario_trace, *sensitivity_trace],
        outputs={
            "base_case": base_case,
            "scenarios": scenario_results,
            "sensitivity": {
                "discount_rates": discount_grid,
                "terminal_growth_rates": terminal_grid,
                "cells": sensitivity,
            },
        },
    )


def calculate_trading_multiples(company: Mapping[str, Any]) -> dict[str, Any]:
    """Calculate EV/Revenue, EV/EBITDA, and P/E from explicit inputs."""

    name = str(company.get("name") or "company")
    values = _parse_company_values(company, name)
    multiples, warnings, trace = _derive_multiples(name, values)
    return build_audit_result(
        analysis_type="trading_multiples",
        inputs={"company": values},
        outputs={"company": name, "multiples": multiples},
        formulas=_multiples_formulas(),
        methodology=[
            "Uses enterprise value for revenue and EBITDA multiples and equity market capitalization for P/E.",
            "A multiple is omitted when its required numerator is absent or non-positive, or its denominator is non-positive.",
            "No normalization for leases, stock compensation, one-time items, or accounting differences is performed.",
        ],
        warnings=warnings,
        calculation_trace=trace,
    )


def comparable_company_valuation(
    *,
    target_financials: Mapping[str, Any],
    comparable_companies: Sequence[Mapping[str, Any]],
    selected_statistic: str = "median",
) -> dict[str, Any]:
    """Value a target from observable comparable-company trading multiples."""

    if not comparable_companies:
        raise ValueError("comparable_companies must contain at least one company")
    statistic_name = selected_statistic.lower().strip()
    if statistic_name not in {"median", "mean"}:
        raise ValueError("selected_statistic must be 'median' or 'mean'")

    target = _parse_target_financials(target_financials)
    comparable_outputs: list[dict[str, Any]] = []
    buckets: dict[str, list[float]] = {"ev_revenue": [], "ev_ebitda": [], "price_earnings": []}
    warnings: list[str] = []
    trace: list[dict[str, Any]] = []
    for index, raw_company in enumerate(comparable_companies):
        company_name = str(raw_company.get("name") or f"comparable_{index + 1}")
        parsed = _parse_company_values(raw_company, company_name)
        multiples, company_warnings, company_trace = _derive_multiples(company_name, parsed)
        comparable_outputs.append({"name": company_name, "inputs": parsed, "multiples": multiples})
        warnings.extend(company_warnings)
        trace.extend(company_trace)
        for multiple_name, value in multiples.items():
            if value is not None:
                buckets[multiple_name].append(value)

    summaries: dict[str, Any] = {}
    for multiple_name, values in buckets.items():
        if values:
            summaries[multiple_name] = {
                "count": len(values),
                "minimum": min(values),
                "maximum": max(values),
                "mean": statistics.fmean(values),
                "median": statistics.median(values),
                "selected": statistics.median(values) if statistic_name == "median" else statistics.fmean(values),
            }
        else:
            summaries[multiple_name] = {
                "count": 0,
                "minimum": None,
                "maximum": None,
                "mean": None,
                "median": None,
                "selected": None,
            }
            warnings.append(f"No valid {multiple_name} observations were available.")

    implied_valuations: dict[str, Any] = {}
    equity_estimates: list[float] = []
    valuation_specs = {
        "ev_revenue": ("revenue", "enterprise_value"),
        "ev_ebitda": ("ebitda", "enterprise_value"),
        "price_earnings": ("net_income", "equity_value"),
    }
    for multiple_name, (metric_name, value_basis) in valuation_specs.items():
        multiple = summaries[multiple_name]["selected"]
        metric = target.get(metric_name)
        if multiple is None or metric is None:
            implied_valuations[multiple_name] = None
            continue
        if metric <= 0:
            warnings.append(f"Target {metric_name} is non-positive; {multiple_name} implied valuation was omitted.")
            implied_valuations[multiple_name] = None
            continue
        preliminary_value = multiple * metric
        equity_value = preliminary_value - target["net_debt"] if value_basis == "enterprise_value" else preliminary_value
        per_share = equity_value / target["shares_outstanding"] if target["shares_outstanding"] is not None else None
        implied_valuations[multiple_name] = {
            "selected_multiple": multiple,
            "target_metric": metric,
            "enterprise_value": preliminary_value if value_basis == "enterprise_value" else None,
            "equity_value": equity_value,
            "value_per_share": per_share,
        }
        equity_estimates.append(equity_value)
        trace.append(
            calculation_step(
                f"target_{multiple_name}",
                f"Apply the selected {multiple_name} multiple to the target.",
                formula=(
                    "equity_value = selected_multiple * target_metric - net_debt"
                    if value_basis == "enterprise_value"
                    else "equity_value = selected_multiple * target_net_income"
                ),
                inputs={
                    "selected_multiple": multiple,
                    "target_metric": metric,
                    "net_debt": target["net_debt"],
                },
                result=implied_valuations[multiple_name],
            )
        )

    consensus = None
    if equity_estimates:
        consensus_equity = statistics.median(equity_estimates)
        consensus = {
            "method": "median_of_available_implied_equity_values",
            "equity_value": consensus_equity,
            "value_per_share": (
                consensus_equity / target["shares_outstanding"] if target["shares_outstanding"] is not None else None
            ),
            "minimum_equity_value": min(equity_estimates),
            "maximum_equity_value": max(equity_estimates),
            "estimate_count": len(equity_estimates),
        }
    else:
        warnings.append("No implied target valuations could be calculated from the supplied data.")

    return build_audit_result(
        analysis_type="comparable_company_valuation",
        inputs={
            "target_financials": target,
            "comparable_companies": list(comparable_companies),
            "selected_statistic": statistic_name,
        },
        formulas=[
            *_multiples_formulas(),
            {
                "name": "implied_enterprise_value",
                "expression": "Implied EV = Selected EV Multiple * Target Financial Metric",
            },
            {
                "name": "implied_equity_value_from_ev",
                "expression": "Implied Equity Value = Implied EV - Target Net Debt",
            },
            {
                "name": "implied_equity_value_from_pe",
                "expression": "Implied Equity Value = Selected P/E * Target Net Income",
            },
        ],
        methodology=[
            f"Calculates valid multiples for each comparable and selects the {statistic_name} observation.",
            "Excludes multiples with missing or non-positive numerators or non-positive denominators rather than treating them as zero.",
            "Applies EV multiples to target operating metrics, subtracts net debt, and applies P/E directly to net income.",
            "The consensus is the median of available implied equity values and is not a market-price recommendation.",
        ],
        warnings=warnings,
        calculation_trace=trace,
        outputs={
            "comparables": comparable_outputs,
            "multiple_summary": summaries,
            "implied_valuations": implied_valuations,
            "consensus": consensus,
        },
    )


def _run_dcf_case(
    *,
    name: str,
    base_free_cash_flow: float,
    growth_rates: Sequence[float],
    discount_rate: float,
    terminal_growth_rate: float,
    net_debt: float,
    shares_outstanding: float | None,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    trace: list[dict[str, Any]] = []
    warnings: list[str] = []
    forecast: list[dict[str, Any]] = []
    previous_fcf = base_free_cash_flow
    present_value_forecast = 0.0
    for year, growth_rate in enumerate(growth_rates, start=1):
        projected_fcf = _finite_dcf_result(previous_fcf * (1 + growth_rate), f"{name} year {year} projected cash flow")
        try:
            discount_factor = (1 + discount_rate) ** year
        except OverflowError as exc:
            raise FinanceCalculationRangeError(f"{name} year {year} discount factor exceeds the finite model range") from exc
        discount_factor = _finite_dcf_result(discount_factor, f"{name} year {year} discount factor")
        present_value = _finite_dcf_result(projected_fcf / discount_factor, f"{name} year {year} present value")
        forecast.append(
            {
                "year": year,
                "growth_rate": growth_rate,
                "projected_free_cash_flow": projected_fcf,
                "discount_factor": discount_factor,
                "present_value": present_value,
            }
        )
        trace.append(
            calculation_step(
                f"{name}_forecast_year_{year}",
                f"Project and discount free cash flow for year {year} in the {name} case.",
                formula="projected_fcf = prior_fcf * (1 + growth_rate); pv = projected_fcf / (1 + discount_rate)^year",
                inputs={
                    "prior_fcf": previous_fcf,
                    "growth_rate": growth_rate,
                    "discount_rate": discount_rate,
                    "year": year,
                },
                result={"projected_free_cash_flow": projected_fcf, "present_value": present_value},
            )
        )
        present_value_forecast = _finite_dcf_result(present_value_forecast + present_value, f"{name} forecast present value")
        previous_fcf = projected_fcf

    terminal_value = _finite_dcf_result(
        previous_fcf * (1 + terminal_growth_rate) / (discount_rate - terminal_growth_rate),
        f"{name} terminal value",
    )
    try:
        terminal_discount_factor = (1 + discount_rate) ** len(growth_rates)
    except OverflowError as exc:
        raise FinanceCalculationRangeError(f"{name} terminal discount factor exceeds the finite model range") from exc
    terminal_discount_factor = _finite_dcf_result(terminal_discount_factor, f"{name} terminal discount factor")
    present_value_terminal = _finite_dcf_result(terminal_value / terminal_discount_factor, f"{name} terminal present value")
    enterprise_value = _finite_dcf_result(present_value_forecast + present_value_terminal, f"{name} enterprise value")
    equity_value = _finite_dcf_result(enterprise_value - net_debt, f"{name} equity value")
    value_per_share = (
        _finite_dcf_result(equity_value / shares_outstanding, f"{name} value per share")
        if shares_outstanding is not None else None
    )
    terminal_contribution = (
        _finite_dcf_result(present_value_terminal / enterprise_value, f"{name} terminal contribution")
        if enterprise_value != 0 else None
    )
    if terminal_contribution is not None and terminal_contribution > 0.75:
        warnings.append(
            f"Terminal value contributes {terminal_contribution:.1%} of enterprise value in '{name}', indicating high assumption sensitivity."
        )
    if equity_value < 0:
        warnings.append(f"The implied equity value is negative in the '{name}' case.")

    result = {
        "assumptions": {
            "growth_rates": list(growth_rates),
            "discount_rate": discount_rate,
            "terminal_growth_rate": terminal_growth_rate,
            "net_debt": net_debt,
            "shares_outstanding": shares_outstanding,
        },
        "forecast": forecast,
        "present_value_of_forecast_cash_flows": present_value_forecast,
        "terminal_value": terminal_value,
        "present_value_of_terminal_value": present_value_terminal,
        "terminal_value_contribution": terminal_contribution,
        "enterprise_value": enterprise_value,
        "equity_value": equity_value,
        "value_per_share": value_per_share,
    }
    trace.append(
        calculation_step(
            f"{name}_terminal_and_equity_value",
            f"Calculate terminal, enterprise, and equity values for the {name} case.",
            formula=(
                "TV = final_fcf * (1 + terminal_growth) / (discount_rate - terminal_growth); "
                "EV = sum(pv_forecast) + pv_terminal; equity = EV - net_debt"
            ),
            inputs={
                "final_forecast_fcf": previous_fcf,
                "terminal_growth_rate": terminal_growth_rate,
                "discount_rate": discount_rate,
                "present_value_of_forecast_cash_flows": present_value_forecast,
                "net_debt": net_debt,
                "shares_outstanding": shares_outstanding,
            },
            result=result,
        )
    )
    return result, trace, warnings


def _scenario_growth_rates(
    base_growth_rates: Sequence[float],
    definition: Mapping[str, Any],
    scenario_name: str,
) -> list[float]:
    if "growth_rates" in definition:
        raw_rates = definition["growth_rates"]
        if not isinstance(raw_rates, Sequence) or isinstance(raw_rates, (str, bytes)) or not raw_rates:
            raise ValueError(f"scenario '{scenario_name}' growth_rates must be a non-empty sequence")
        if len(raw_rates) != len(base_growth_rates):
            raise ValueError(f"scenario '{scenario_name}' growth_rates must match the base forecast length")
        return [require_rate(value, f"scenario '{scenario_name}' growth_rates[{index}]") for index, value in enumerate(raw_rates)]
    adjustment = finite_number(definition.get("growth_rate_adjustment", 0.0), f"scenario '{scenario_name}' growth_rate_adjustment")
    return [require_rate(rate + adjustment, f"scenario '{scenario_name}' adjusted growth rate") for rate in base_growth_rates]


def _scenario_rate(base_rate: float, definition: Mapping[str, Any], field: str, scenario_name: str) -> float:
    if field in definition:
        return require_rate(definition[field], f"scenario '{scenario_name}' {field}")
    adjustment_name = f"{field}_adjustment"
    adjustment = finite_number(definition.get(adjustment_name, 0.0), f"scenario '{scenario_name}' {adjustment_name}")
    return require_rate(base_rate + adjustment, f"scenario '{scenario_name}' adjusted {field}")


def _sensitivity_rates(values: Sequence[float] | None, *, defaults: Sequence[float], label: str) -> list[float]:
    source = defaults if values is None else values
    if not source:
        raise ValueError(f"{label} must contain at least one rate")
    parsed = [require_rate(value, f"{label}[{index}]") for index, value in enumerate(source)]
    return sorted(set(parsed))


def _finite_dcf_result(value: float, label: str) -> float:
    if not math.isfinite(value):
        raise FinanceCalculationRangeError(f"{label} exceeds the finite model range")
    return value


def _validate_terminal_spread(discount_rate: float, terminal_growth_rate: float, context: str) -> None:
    if discount_rate <= terminal_growth_rate:
        raise ValueError(f"discount_rate must exceed terminal_growth_rate in {context}")


def _parse_company_values(company: Mapping[str, Any], name: str) -> dict[str, Any]:
    parsed: dict[str, Any] = {"name": name}
    for field in ("enterprise_value", "market_cap", "revenue", "ebitda", "net_income"):
        raw_value = company.get(field)
        parsed[field] = None if raw_value is None else finite_number(raw_value, f"{name}.{field}")
    return parsed


def _parse_target_financials(target: Mapping[str, Any]) -> dict[str, Any]:
    parsed: dict[str, Any] = {}
    for field in ("revenue", "ebitda", "net_income"):
        raw_value = target.get(field)
        parsed[field] = None if raw_value is None else finite_number(raw_value, f"target_financials.{field}")
    parsed["net_debt"] = finite_number(target.get("net_debt", 0.0), "target_financials.net_debt")
    shares = target.get("shares_outstanding")
    parsed["shares_outstanding"] = None if shares is None else require_positive(shares, "target_financials.shares_outstanding")
    return parsed


def _derive_multiples(
    name: str,
    values: Mapping[str, Any],
) -> tuple[dict[str, float | None], list[str], list[dict[str, Any]]]:
    warnings: list[str] = []
    trace: list[dict[str, Any]] = []
    specifications = {
        "ev_revenue": ("enterprise_value", "revenue"),
        "ev_ebitda": ("enterprise_value", "ebitda"),
        "price_earnings": ("market_cap", "net_income"),
    }
    multiples: dict[str, float | None] = {}
    for multiple_name, (numerator_name, denominator_name) in specifications.items():
        numerator = values.get(numerator_name)
        denominator = values.get(denominator_name)
        if numerator is None or denominator is None:
            multiples[multiple_name] = None
            warnings.append(f"{name}: {multiple_name} was omitted because required data is missing.")
            continue
        if numerator <= 0:
            multiples[multiple_name] = None
            warnings.append(f"{name}: {multiple_name} was omitted because {numerator_name} is non-positive.")
            continue
        if denominator <= 0:
            multiples[multiple_name] = None
            warnings.append(f"{name}: {multiple_name} was omitted because {denominator_name} is non-positive.")
            continue
        multiple = numerator / denominator
        if not math.isfinite(multiple):
            multiples[multiple_name] = None
            warnings.append(f"{name}: {multiple_name} was omitted because the result is not finite.")
            continue
        multiples[multiple_name] = multiple
        trace.append(
            calculation_step(
                f"{name}_{multiple_name}",
                f"Calculate {multiple_name} for {name}.",
                formula=f"{multiple_name} = {numerator_name} / {denominator_name}",
                inputs={numerator_name: numerator, denominator_name: denominator},
                result=multiple,
            )
        )
    return multiples, warnings, trace


def _multiples_formulas() -> list[dict[str, str]]:
    return [
        {"name": "ev_revenue", "expression": "EV/Revenue = Enterprise Value / Revenue"},
        {"name": "ev_ebitda", "expression": "EV/EBITDA = Enterprise Value / EBITDA"},
        {"name": "price_earnings", "expression": "P/E = Equity Market Capitalization / Net Income"},
    ]
