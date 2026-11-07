"""Portfolio return, concentration, drawdown, and risk calculations."""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping, Sequence
from typing import Any

from app.finance.audit import (
    build_audit_result,
    calculation_step,
    finite_number,
    require_rate,
)


def analyze_portfolio(
    *,
    holdings: Sequence[Mapping[str, Any]],
    periods_per_year: int = 252,
    risk_free_rate: float = 0.0,
    confidence_level: float = 0.95,
    normalize_weights: bool = False,
    scenarios: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Analyze a portfolio from aligned periodic total-return observations.

    Each holding must provide ``name``, ``weight``, and ``returns``.  Returns
    and rates are decimal fractions.  Data must be aligned and use the same
    periodicity; this pure engine does not infer dates or fetch prices.
    """

    if not holdings:
        raise ValueError("holdings must contain at least one asset")
    if isinstance(periods_per_year, bool) or not isinstance(periods_per_year, int) or periods_per_year <= 0:
        raise ValueError("periods_per_year must be a positive integer")
    annual_risk_free_rate = require_rate(risk_free_rate, "risk_free_rate")
    confidence = finite_number(confidence_level, "confidence_level")
    if not 0 < confidence < 1:
        raise ValueError("confidence_level must be between 0 and 1")

    parsed_holdings: list[dict[str, Any]] = []
    names: set[str] = set()
    observation_count: int | None = None
    for index, raw_holding in enumerate(holdings):
        name = str(raw_holding.get("name") or f"asset_{index + 1}")
        if name in names:
            raise ValueError(f"holding names must be unique; duplicate: {name}")
        names.add(name)
        weight = finite_number(raw_holding.get("weight"), f"holdings[{index}].weight")
        raw_returns = raw_holding.get("returns")
        if not isinstance(raw_returns, Sequence) or isinstance(raw_returns, (str, bytes)) or not raw_returns:
            raise ValueError(f"holdings[{index}].returns must be a non-empty sequence")
        returns = [require_rate(value, f"holdings[{index}].returns[{period}]") for period, value in enumerate(raw_returns)]
        if observation_count is None:
            observation_count = len(returns)
        elif len(returns) != observation_count:
            raise ValueError("all holdings must have the same number of aligned return observations")
        parsed_holdings.append({"name": name, "weight": weight, "returns": returns})

    warnings: list[str] = []
    raw_weight_sum = sum(item["weight"] for item in parsed_holdings)
    if normalize_weights:
        if math.isclose(raw_weight_sum, 0.0, abs_tol=1e-12):
            raise ValueError("weights with a zero net sum cannot be normalized")
        for item in parsed_holdings:
            item["effective_weight"] = item["weight"] / raw_weight_sum
        if not math.isclose(raw_weight_sum, 1.0, rel_tol=1e-9, abs_tol=1e-9):
            warnings.append(f"Portfolio weights were normalized from a net sum of {raw_weight_sum:.6f} to 1.0.")
    else:
        for item in parsed_holdings:
            item["effective_weight"] = item["weight"]
        if raw_weight_sum < 1 - 1e-9:
            warnings.append(
                "Portfolio weights sum to less than 1.0; the unallocated amount is treated as zero-return cash only if that was intended."
            )
        elif raw_weight_sum > 1 + 1e-9:
            warnings.append("Portfolio weights exceed 1.0, indicating leverage or inconsistent inputs.")

    assert observation_count is not None
    effective_weights = [item["effective_weight"] for item in parsed_holdings]
    portfolio_returns = [
        sum(item["effective_weight"] * item["returns"][period] for item in parsed_holdings)
        for period in range(observation_count)
    ]
    cumulative_values = [1.0]
    for period_return in portfolio_returns:
        cumulative_values.append(cumulative_values[-1] * (1 + period_return))
    ending_value = cumulative_values[-1]
    total_return = ending_value - 1
    arithmetic_period_return = statistics.fmean(portfolio_returns)
    annualized_arithmetic_return = arithmetic_period_return * periods_per_year
    annualized_geometric_return = (
        ending_value ** (periods_per_year / observation_count) - 1 if ending_value > 0 else None
    )
    if annualized_geometric_return is None:
        warnings.append("Geometric annualized return is undefined because cumulative portfolio wealth is non-positive.")
    if observation_count < 2:
        period_volatility = 0.0
        warnings.append("Volatility and covariance require at least two observations; zero was reported for volatility.")
    else:
        period_volatility = statistics.stdev(portfolio_returns)
    annualized_volatility = period_volatility * math.sqrt(periods_per_year)
    sharpe_ratio = (
        (annualized_arithmetic_return - annual_risk_free_rate) / annualized_volatility
        if annualized_volatility > 0
        else None
    )
    if sharpe_ratio is None:
        warnings.append("Sharpe ratio is undefined because annualized volatility is zero.")

    downside_deviation_period = math.sqrt(
        statistics.fmean(min(period_return, 0.0) ** 2 for period_return in portfolio_returns)
    )
    annualized_downside_deviation = downside_deviation_period * math.sqrt(periods_per_year)
    sortino_ratio = (
        (annualized_arithmetic_return - annual_risk_free_rate) / annualized_downside_deviation
        if annualized_downside_deviation > 0
        else None
    )
    if sortino_ratio is None:
        warnings.append("Sortino ratio is undefined because there are no negative-return observations.")

    max_drawdown, max_drawdown_signed, peak_index, trough_index = _maximum_drawdown(cumulative_values)
    tail_cutoff = _quantile(portfolio_returns, 1 - confidence)
    tail_returns = [value for value in portfolio_returns if value <= tail_cutoff]
    value_at_risk = max(0.0, -tail_cutoff)
    expected_shortfall = max(0.0, -statistics.fmean(tail_returns)) if tail_returns else 0.0

    gross_exposure = sum(abs(weight) for weight in effective_weights)
    net_exposure = sum(effective_weights)
    if gross_exposure <= 0:
        raise ValueError("portfolio gross exposure must be greater than zero")
    concentration_weights = [abs(weight) / gross_exposure for weight in effective_weights]
    concentration_hhi = sum(weight**2 for weight in concentration_weights)
    effective_number_of_holdings = 1 / concentration_hhi
    concentration_order = sorted(
        zip(parsed_holdings, concentration_weights, strict=True),
        key=lambda pair: pair[1],
        reverse=True,
    )
    top_holding = concentration_order[0]
    top_three_concentration = sum(pair[1] for pair in concentration_order[:3])
    if top_holding[1] > 0.40:
        warnings.append(f"{top_holding[0]['name']} represents more than 40% of gross exposure.")
    if concentration_hhi > 0.25:
        warnings.append("Portfolio concentration is high (HHI above 0.25).")
    if gross_exposure > 1 + 1e-9:
        warnings.append("Gross exposure exceeds 100%; leverage and short-position risks may amplify losses.")
    if observation_count < max(30, periods_per_year // 4):
        warnings.append("The return history is short relative to the annualization factor; annualized metrics may be unstable.")

    portfolio_variance = period_volatility**2
    asset_statistics: list[dict[str, Any]] = []
    for item in parsed_holdings:
        asset_mean = statistics.fmean(item["returns"])
        asset_volatility = statistics.stdev(item["returns"]) if observation_count >= 2 else 0.0
        covariance_with_portfolio = (
            _sample_covariance(item["returns"], portfolio_returns) if observation_count >= 2 else 0.0
        )
        component_variance = item["effective_weight"] * covariance_with_portfolio
        asset_statistics.append(
            {
                "name": item["name"],
                "input_weight": item["weight"],
                "effective_weight": item["effective_weight"],
                "annualized_arithmetic_return": asset_mean * periods_per_year,
                "annualized_volatility": asset_volatility * math.sqrt(periods_per_year),
                "annualized_return_contribution": item["effective_weight"] * asset_mean * periods_per_year,
                "period_variance_contribution": component_variance,
                "percentage_of_portfolio_variance": (
                    component_variance / portfolio_variance if portfolio_variance > 0 else None
                ),
            }
        )

    scenario_results: list[dict[str, Any]] = []
    if scenarios:
        if len(scenarios) > 12:
            raise ValueError("scenarios must contain no more than 12 cases")
        scenario_names: set[str] = set()
        for index, scenario in enumerate(scenarios):
            name = str(scenario.get("name") or "").strip()
            if not name or len(name) > 100 or name in scenario_names:
                raise ValueError("scenario names must be nonempty, unique, and at most 100 characters")
            scenario_names.add(name)
            shocks = scenario.get("shocks")
            if not isinstance(shocks, Mapping) or not shocks:
                raise ValueError(f"scenarios[{index}].shocks must contain at least one holding")
            unknown = set(shocks) - names
            if unknown:
                raise ValueError(f"scenarios[{index}] refers to unknown holdings: {', '.join(sorted(unknown))}")
            contributions = []
            for holding in parsed_holdings:
                shock = finite_number(shocks.get(holding["name"], 0), f"scenarios[{index}].shocks.{holding['name']}")
                if not -1 <= shock <= 10:
                    raise ValueError("scenario shocks must be between -1 and 10")
                contributions.append({
                    "name": holding["name"], "shock": shock,
                    "effective_weight": holding["effective_weight"],
                    "return_contribution": holding["effective_weight"] * shock,
                })
            portfolio_return = sum(item["return_contribution"] for item in contributions)
            scenario_results.append({
                "name": name, "portfolio_return": portfolio_return,
                "ending_value_per_unit": 1 + portfolio_return,
                "contributions": contributions,
            })

    trace = [
        calculation_step(
            "portfolio_period_returns",
            "Combine aligned asset returns using effective portfolio weights.",
            formula="portfolio_return_t = sum(weight_i * asset_return_i,t)",
            inputs={"effective_weights": dict(zip((item["name"] for item in parsed_holdings), effective_weights, strict=True))},
            result=portfolio_returns,
        ),
        calculation_step(
            "portfolio_return_and_volatility",
            "Calculate cumulative, annualized arithmetic, geometric, and volatility metrics.",
            formula=(
                "total_return = product(1 + r_t) - 1; annual_arithmetic = mean(r_t) * periods_per_year; "
                "annual_volatility = sample_stdev(r_t) * sqrt(periods_per_year)"
            ),
            inputs={
                "portfolio_returns": portfolio_returns,
                "periods_per_year": periods_per_year,
                "observation_count": observation_count,
            },
            result={
                "total_return": total_return,
                "annualized_arithmetic_return": annualized_arithmetic_return,
                "annualized_geometric_return": annualized_geometric_return,
                "annualized_volatility": annualized_volatility,
            },
        ),
        calculation_step(
            "portfolio_drawdown",
            "Measure the largest peak-to-trough decline in compounded portfolio wealth.",
            formula="drawdown_t = cumulative_value_t / running_peak_t - 1",
            inputs={"cumulative_values": cumulative_values},
            result={
                "maximum_drawdown": max_drawdown,
                "maximum_drawdown_signed": max_drawdown_signed,
                "peak_period_index": peak_index,
                "trough_period_index": trough_index,
            },
        ),
        calculation_step(
            "portfolio_tail_risk",
            "Estimate non-parametric historical VaR and expected shortfall.",
            formula=(
                "VaR = max(0, -quantile(returns, 1-confidence)); "
                "expected_shortfall = max(0, -mean(returns <= quantile))"
            ),
            inputs={"confidence_level": confidence, "tail_cutoff": tail_cutoff, "tail_observation_count": len(tail_returns)},
            result={"historical_value_at_risk": value_at_risk, "historical_expected_shortfall": expected_shortfall},
        ),
        calculation_step(
            "portfolio_concentration",
            "Calculate concentration using absolute exposure so short positions are represented.",
            formula="HHI = sum((abs(weight_i) / gross_exposure)^2); effective_holdings = 1 / HHI",
            inputs={"effective_weights": effective_weights, "gross_exposure": gross_exposure},
            result={
                "herfindahl_hirschman_index": concentration_hhi,
                "effective_number_of_holdings": effective_number_of_holdings,
                "top_holding": top_holding[0]["name"],
                "top_holding_concentration": top_holding[1],
            },
        ),
    ]
    if scenario_results:
        trace.append(calculation_step(
            "portfolio_stress_scenarios", "Apply user-specified one-period asset shocks at effective weights.",
            formula="scenario_portfolio_return = sum(effective_weight_i * shock_i)",
            inputs={"scenarios": scenarios, "effective_weights": {
                item["name"]: item["effective_weight"] for item in parsed_holdings
            }},
            result=scenario_results,
        ))

    return build_audit_result(
        analysis_type="portfolio_analysis",
        inputs={
            "holdings": parsed_holdings,
            "periods_per_year": periods_per_year,
            "risk_free_rate": annual_risk_free_rate,
            "confidence_level": confidence,
            "normalize_weights": normalize_weights,
            "scenarios": [{"name": item["name"], "shocks": dict(item["shocks"])} for item in scenarios or []],
            "return_convention": "decimal_total_return",
            "alignment_assumption": "all observations represent the same ordered periods",
        },
        formulas=[
            {"name": "portfolio_period_return", "expression": "r_p,t = sum(w_i * r_i,t)"},
            {"name": "total_return", "expression": "R_total = product(1 + r_p,t) - 1"},
            {
                "name": "annualized_geometric_return",
                "expression": "R_annual = (1 + R_total)^(periods_per_year / observations) - 1",
            },
            {
                "name": "annualized_volatility",
                "expression": "sigma_annual = sample_stdev(r_p,t) * sqrt(periods_per_year)",
            },
            {"name": "sharpe_ratio", "expression": "Sharpe = (annual_arithmetic_return - risk_free_rate) / sigma_annual"},
            {"name": "maximum_drawdown", "expression": "MDD = -min(cumulative_value / running_peak - 1)"},
            {"name": "concentration_hhi", "expression": "HHI = sum((abs(w_i) / gross_exposure)^2)"},
            {
                "name": "historical_value_at_risk",
                "expression": "VaR_confidence = max(0, -quantile(period_returns, 1-confidence))",
            },
        ],
        methodology=[
            "Combines aligned periodic total returns with the supplied or explicitly normalized weights.",
            "Uses sample standard deviation and covariance and annualizes with the supplied observations-per-year factor.",
            "Calculates drawdown on a wealth index beginning at 1.0.",
            "Calculates historical VaR and expected shortfall from the empirical return distribution with linear quantile interpolation.",
            "Measures concentration on gross absolute exposure so both long and short positions contribute.",
            "These historical statistics do not predict future performance and are not investment advice.",
        ],
        warnings=warnings,
        calculation_trace=trace,
        outputs={
            "observation_count": observation_count,
            "periodic_portfolio_returns": portfolio_returns,
            "cumulative_values": cumulative_values,
            "return_metrics": {
                "total_return": total_return,
                "arithmetic_mean_period_return": arithmetic_period_return,
                "annualized_arithmetic_return": annualized_arithmetic_return,
                "annualized_geometric_return": annualized_geometric_return,
            },
            "risk_metrics": {
                "period_volatility": period_volatility,
                "annualized_volatility": annualized_volatility,
                "annualized_downside_deviation": annualized_downside_deviation,
                "sharpe_ratio": sharpe_ratio,
                "sortino_ratio": sortino_ratio,
                "maximum_drawdown": max_drawdown,
                "maximum_drawdown_signed": max_drawdown_signed,
                "drawdown_peak_period_index": peak_index,
                "drawdown_trough_period_index": trough_index,
                "historical_value_at_risk": value_at_risk,
                "historical_expected_shortfall": expected_shortfall,
                "confidence_level": confidence,
            },
            "exposure_and_concentration": {
                "net_exposure": net_exposure,
                "gross_exposure": gross_exposure,
                "herfindahl_hirschman_index": concentration_hhi,
                "effective_number_of_holdings": effective_number_of_holdings,
                "top_holding": top_holding[0]["name"],
                "top_holding_concentration": top_holding[1],
                "top_three_concentration": top_three_concentration,
            },
            "asset_statistics": asset_statistics,
            "stress_scenarios": scenario_results,
        },
    )


def _maximum_drawdown(cumulative_values: Sequence[float]) -> tuple[float, float, int, int]:
    running_peak = cumulative_values[0]
    running_peak_index = 0
    worst_drawdown = 0.0
    worst_peak_index = 0
    worst_trough_index = 0
    for index, value in enumerate(cumulative_values):
        if value > running_peak:
            running_peak = value
            running_peak_index = index
        drawdown = value / running_peak - 1 if running_peak != 0 else 0.0
        if drawdown < worst_drawdown:
            worst_drawdown = drawdown
            worst_peak_index = running_peak_index
            worst_trough_index = index
    return -worst_drawdown, worst_drawdown, worst_peak_index, worst_trough_index


def _quantile(values: Sequence[float], probability: float) -> float:
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * probability
    lower_index = math.floor(position)
    upper_index = math.ceil(position)
    if lower_index == upper_index:
        return ordered[lower_index]
    fraction = position - lower_index
    return ordered[lower_index] + (ordered[upper_index] - ordered[lower_index]) * fraction


def _sample_covariance(left: Sequence[float], right: Sequence[float]) -> float:
    left_mean = statistics.fmean(left)
    right_mean = statistics.fmean(right)
    return sum((x - left_mean) * (y - right_mean) for x, y in zip(left, right, strict=True)) / (len(left) - 1)
