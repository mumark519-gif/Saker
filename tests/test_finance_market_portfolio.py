from __future__ import annotations

from datetime import datetime, timezone

import pytest
from test_finance_api import _auth
from test_finance_calculation_artifacts import auth_as

from app.finance.data import (
    AdjustedPriceSeries,
    AlphaVantageFinanceDataProvider,
    FinanceDataUnavailableError,
    InMemoryFinanceDataProvider,
    SymbolListing,
    TimeSeriesPoint,
)
from app.finance.portfolio_market import analyze_market_portfolio


def _listing(symbol: str, currency: str = "USD") -> SymbolListing:
    return SymbolListing(
        symbol=symbol, currency=currency, region="United States", instrument_type="Equity",
        citations=(InMemoryFinanceDataProvider.citation("SYMBOL_SEARCH", symbol),),
    )


def _series(symbol: str, *, skip: int = -1) -> AdjustedPriceSeries:
    dates = [f"2026-0{month}-{day:02d}" for month in (1, 2, 3) for day in (1, 8, 15, 22)]
    points = tuple(
        TimeSeriesPoint(date=date, value=100 + index * (2 if symbol == "AAA" else 1))
        for index, date in enumerate(dates) if index != skip
    )
    return AdjustedPriceSeries(
        symbol=symbol, interval="weekly", points=points,
        citations=(InMemoryFinanceDataProvider.citation("TIME_SERIES_WEEKLY_ADJUSTED", symbol),),
    )


def _provider(currency: str = "USD") -> InMemoryFinanceDataProvider:
    return InMemoryFinanceDataProvider(
        weekly_adjusted_prices={"AAA": _series("AAA"), "BBB": _series("BBB", skip=11)},
        listings={"AAA": _listing("AAA"), "BBB": _listing("BBB", currency)},
    )


def test_market_portfolio_aligns_dates_and_retains_sources():
    result = analyze_market_portfolio(_provider(), holdings=[
        {"symbol": "AAA", "weight": 0.6}, {"symbol": "BBB", "weight": 0.4},
    ], weeks=10)
    assert result["outputs"]["observation_count"] == 10
    assert result["market_data"]["currency"] == "USD"
    assert len(result["market_data"]["aligned_dates"]) == 11
    assert len(result["market_data"]["citations"]) == 4
    assert result["analysis_type"] == "market_portfolio_analysis"
    closes = result["market_data"]["adjusted_closes"]
    expected_first = 0.6 * (closes["AAA"][1] / closes["AAA"][0] - 1) + 0.4 * (
        closes["BBB"][1] / closes["BBB"][0] - 1
    )
    assert result["outputs"]["periodic_portfolio_returns"][0] == pytest.approx(expected_first)
    assert result["outputs"]["periodic_portfolio_returns"][0] > 0


def test_market_portfolio_rejects_mixed_currency():
    with pytest.raises(ValueError, match="different currencies"):
        analyze_market_portfolio(_provider("EUR"), holdings=[
            {"symbol": "AAA", "weight": 0.5}, {"symbol": "BBB", "weight": 0.5},
        ])


def test_market_portfolio_rejects_sparse_common_history():
    sparse = InMemoryFinanceDataProvider(
        weekly_adjusted_prices={"AAA": _series("AAA"), "BBB": _series("BBB", skip=4)},
        listings={"AAA": _listing("AAA"), "BBB": _listing("BBB")},
    )
    with pytest.raises(ValueError, match="gap longer than ten days"):
        analyze_market_portfolio(sparse, holdings=[
            {"symbol": "AAA", "weight": 0.5}, {"symbol": "BBB", "weight": 0.5},
        ])


def test_market_portfolio_api_is_authenticated_and_cited(client, monkeypatch):
    monkeypatch.setattr("app.api.finance.create_finance_data_provider", _provider)
    payload = {"holdings": [{"symbol": "AAA", "weight": 0.6}, {"symbol": "BBB", "weight": 0.4}],
               "scenarios": [{"name": "Selloff", "shocks": {"AAA": -0.2, "BBB": -0.3}}]}
    assert client.post("/api/v1/finance/portfolio/analyze-market", json=payload).status_code == 401
    _, headers = _auth(client)
    response = client.post("/api/v1/finance/portfolio/analyze-market", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    assert response.json()["market_data"]["citations"]
    assert response.json()["outputs"]["stress_scenarios"][0]["portfolio_return"] == pytest.approx(-0.24)
    artifact = response.json()["artifact"]
    stored = client.get(artifact["download"], headers=headers)
    assert stored.status_code == 200
    assert stored.json()["market_data"]["adjusted_closes"] == response.json()["market_data"]["adjusted_closes"]
    assert "artifact" not in stored.json()
    report = response.json()["report_artifact"]
    listed = client.get("/api/v1/finance/calculations", headers=headers).json()["calculations"]
    saved = next(item for item in listed if item["artifact_id"] == artifact["artifact_id"])
    assert saved["report_artifact"]["download"] == report["download"]
    assert saved["record"]["market_data"]["adjusted_closes"] == response.json()["market_data"]["adjusted_closes"]
    downloaded_report = client.get(report["download"], headers=headers)
    assert downloaded_report.status_code == 200
    text = downloaded_report.text
    assert "Portfolio Risk Report" in text
    assert "Selloff" in text and "-24.00%" in text
    assert "Sources" in text and "TIME_SERIES_WEEKLY_ADJUSTED" in text
    _, other_headers = auth_as(client, "portfolio-other")
    assert client.get(report["download"], headers=other_headers).status_code == 404


class _Response:
    status_code = 200

    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload


class _Session:
    def __init__(self, payload):
        self.payload = payload

    def get(self, _url, *, params, timeout):
        assert params["function"] == "TIME_SERIES_WEEKLY_ADJUSTED"
        assert timeout > 0
        return _Response(self.payload)


def test_weekly_adjusted_provider_parses_and_cites_prices():
    provider = AlphaVantageFinanceDataProvider(
        "secret", session=_Session({"Weekly Adjusted Time Series": {
            "2026-01-09": {"5. adjusted close": "102"},
            "2026-01-02": {"5. adjusted close": "100"},
        }}), clock=lambda: datetime(2026, 1, 10, tzinfo=timezone.utc),
    )
    result = provider.get_weekly_adjusted_prices("aaa")
    assert [point.value for point in result.points] == [100, 102]
    assert "secret" not in str(result.to_dict())
    assert result.citations[0].as_of == "2026-01-09"


def test_weekly_adjusted_entitlement_error_is_explicit():
    provider = AlphaVantageFinanceDataProvider(
        "secret", session=_Session({"Information": "Premium subscription required"})
    )
    with pytest.raises(FinanceDataUnavailableError, match="subscription"):
        provider.get_weekly_adjusted_prices("AAA")
