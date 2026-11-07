"""Source-linked portfolio analysis from vendor-adjusted weekly prices."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from app.finance.data.provider import FinanceDataProvider, FinanceDataValidationError
from app.finance.portfolio import analyze_portfolio


def analyze_market_portfolio(
    provider: FinanceDataProvider,
    *,
    holdings: Sequence[Mapping[str, Any]],
    weeks: int = 52,
    risk_free_rate: float = 0.0,
    confidence_level: float = 0.95,
    normalize_weights: bool = False,
    scenarios: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    if not holdings:
        raise FinanceDataValidationError("At least one holding is required.")
    if not 8 <= weeks <= 260:
        raise FinanceDataValidationError("weeks must be between 8 and 260.")
    symbols: set[str] = set()
    series = []
    currencies: set[str] = set()
    citations = []
    for holding in holdings:
        symbol = str(holding["symbol"]).strip().upper()
        if symbol in symbols:
            raise FinanceDataValidationError(f"Duplicate holding symbol: {symbol}.")
        symbols.add(symbol)
        price_series = provider.get_weekly_adjusted_prices(symbol)
        listing = provider.get_symbol_listing(symbol)
        if price_series.symbol.upper() != symbol or listing.symbol.upper() != symbol:
            raise FinanceDataValidationError(f"Provider returned conflicting identities for {symbol}.")
        currency = (listing.currency or "").strip().upper()
        if not currency or len(currency) != 3 or not currency.isalpha():
            raise FinanceDataValidationError(f"Provider did not report a usable currency for {symbol}.")
        currencies.add(currency)
        points = {point.date: point.value for point in price_series.points}
        if len(points) != len(price_series.points) or any(not math.isfinite(value) or value <= 0 for value in points.values()):
            raise FinanceDataValidationError(f"Provider returned invalid adjusted prices for {symbol}.")
        series.append((holding, points))
        citations.extend((*price_series.citations, *listing.citations))
    if len(currencies) != 1:
        raise FinanceDataValidationError("Holdings have different currencies; FX conversion is not yet supported.")
    common_dates = sorted(set.intersection(*(set(points) for _, points in series)))[-(weeks + 1):]
    if len(common_dates) < 9:
        raise FinanceDataValidationError("Fewer than eight aligned weekly returns are available.")
    if any(
        (date.fromisoformat(end) - date.fromisoformat(start)).days > 10
        for start, end in zip(common_dates, common_dates[1:])
    ):
        raise FinanceDataValidationError(
            "Aligned weekly history has a gap longer than ten days; annualized risk would be misleading."
        )
    calculated_holdings = []
    for holding, points in series:
        calculated_holdings.append({
            "name": str(holding["symbol"]).strip().upper(),
            "weight": holding["weight"],
            "returns": [points[end] / points[start] - 1 for start, end in zip(common_dates, common_dates[1:])],
        })
    result = analyze_portfolio(
        holdings=calculated_holdings, periods_per_year=52, risk_free_rate=risk_free_rate,
        confidence_level=confidence_level, normalize_weights=normalize_weights,
        scenarios=scenarios,
    )
    result["analysis_type"] = "market_portfolio_analysis"
    result["inputs"]["market_request"] = {
        "holdings": [{"symbol": str(item["symbol"]).strip().upper(), "weight": item["weight"]} for item in holdings],
        "weeks": weeks,
    }
    result["market_data"] = {
        "currency": next(iter(currencies)),
        "price_basis": "vendor_adjusted_weekly_close",
        "aligned_dates": common_dates,
        "adjusted_closes": {
            str(holding["symbol"]).strip().upper(): [points[day] for day in common_dates]
            for holding, points in series
        },
        "citations": [citation.to_dict() for citation in citations],
    }
    result["methodology"].append(
        "Historical weekly returns are ratios of vendor-adjusted closes on common dates; "
        "this is an approximation to total return, subject to the provider's adjustment methodology."
    )
    result["warnings"].append(
        "Prices are historical, not live. Annualization assumes 52 weekly observations per year; "
        "missing common dates and changing portfolio weights can alter realized returns."
    )
    return result


def render_market_portfolio_report(result: Mapping[str, Any]) -> str:
    """Render a source-linked, reproducible snapshot without inventing a recommendation."""

    outputs = result["outputs"]
    market = result["market_data"]
    dates = market["aligned_dates"]

    def percent(value: float | None) -> str:
        return "N/A" if value is None else f"{value * 100:.2f}%"

    def plain(value: Any) -> str:
        return str(value).replace("|", "\\|").replace("\n", " ").replace("\r", " ")

    lines = [
        "# Falcon Finance — Portfolio Risk Report", "",
        f"Historical window: {dates[0]} to {dates[-1]} ({outputs['observation_count']} aligned weekly returns)",
        f"Currency: {plain(market['currency'])}; price basis: vendor-adjusted weekly close.", "",
        "## Holdings and exposure", "", "| Holding | Input weight | Effective weight | Annualized return contribution |",
        "| --- | ---: | ---: | ---: |",
    ]
    for holding in outputs["asset_statistics"]:
        lines.append(
            f"| {plain(holding['name'])} | {percent(holding['input_weight'])} | "
            f"{percent(holding['effective_weight'])} | {percent(holding['annualized_return_contribution'])} |"
        )
    returns = outputs["return_metrics"]
    risk = outputs["risk_metrics"]
    exposure = outputs["exposure_and_concentration"]
    lines.extend([
        "", "## Historical return and risk", "",
        f"- Cumulative return: {percent(returns['total_return'])}",
        f"- Annualized geometric return: {percent(returns['annualized_geometric_return'])}",
        f"- Annualized volatility: {percent(risk['annualized_volatility'])}",
        f"- Maximum drawdown: {percent(risk['maximum_drawdown'])}",
        f"- Historical VaR ({percent(risk['confidence_level'])} confidence, weekly): {percent(risk['historical_value_at_risk'])}",
        f"- Historical expected shortfall (weekly): {percent(risk['historical_expected_shortfall'])}",
        f"- Gross exposure: {percent(exposure['gross_exposure'])}; effective holdings: {exposure['effective_number_of_holdings']:.2f}",
    ])
    if outputs["stress_scenarios"]:
        lines.extend(["", "## Hypothetical one-period stress scenarios", "", "| Scenario | Portfolio return | Ending value per unit |", "| --- | ---: | ---: |"])
        for case in outputs["stress_scenarios"]:
            lines.append(f"| {plain(case['name'])} | {percent(case['portfolio_return'])} | {case['ending_value_per_unit']:.4f} |")
        for case in outputs["stress_scenarios"]:
            lines.append("")
            lines.append(f"Contributions — {plain(case['name'])}:")
            for item in case["contributions"]:
                lines.append(f"- {plain(item['name'])}: {percent(item['return_contribution'])} ({percent(item['shock'])} shock)")
    lines.extend(["", "## Sources", ""])
    for citation in market["citations"]:
        lines.append(
            f"- {plain(citation['provider'])} — {plain(citation['title'])}; "
            f"as of {plain(citation.get('as_of') or 'not supplied')}; retrieved {plain(citation['retrieved_at'])}; "
            f"{plain(citation['url'])}"
        )
    lines.extend(["", "## Methodology and limitations", ""])
    lines.extend(f"- {plain(item)}" for item in result["methodology"])
    lines.extend(f"- Warning: {plain(item)}" for item in result["warnings"])
    lines.extend(["", "The accompanying JSON calculation record contains full inputs, aligned dates, adjusted closes, formulas and calculation trace. This report is not investment advice.", ""])
    return "\n".join(lines)
