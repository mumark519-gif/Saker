from __future__ import annotations

import traceback
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
import requests

from app.finance.data import (
    AlphaVantageFinanceDataProvider,
    AssetType,
    FinanceDataAuthenticationError,
    FinanceDataNotFoundError,
    FinanceDataRateLimitError,
    FinanceDataUnavailableError,
    FinanceDataUpstreamError,
    FinanceDataValidationError,
    InMemoryFinanceDataProvider,
    MarketQuote,
    SourceCitation,
)


class Response:
    def __init__(self, payload, status_code: int = 200, headers=None):
        self.payload = payload
        self.status_code = status_code
        self.headers = headers or {}

    def json(self):
        return self.payload


class Session:
    def __init__(self, responses=None, error=None):
        self.responses = list(responses or [])
        self.error = error
        self.calls = []

    def get(self, url, *, params, timeout):
        self.calls.append({"url": url, "params": params, "timeout": timeout})
        if self.error:
            raise self.error
        return self.responses.pop(0)


def provider(payload, *, entitlement=None):
    session = Session([Response(payload)])
    client = AlphaVantageFinanceDataProvider(
        "secret-key",
        session=session,
        quote_entitlement=entitlement,
        clock=lambda: datetime(2026, 9, 4, 1, 2, 3, tzinfo=timezone.utc),
    )
    return client, session


def test_commodity_limit_selects_newest_observations_independent_of_provider_order():
    client, session = provider({"data": [
        {"date": "2026-01-01", "value": "10"},
        {"date": "2026-03-01", "value": "30"},
        {"date": "2026-02-01", "value": "20"},
    ]})

    result = client.get_commodity_series("GOLD", interval="monthly", limit=2)

    assert [(point.date, point.value) for point in result.points] == [
        ("2026-02-01", 20.0), ("2026-03-01", 30.0),
    ]
    assert result.citations[0].as_of == "2026-03-01"
    assert session.calls[0]["params"]["function"] == "GOLD_SILVER_HISTORY"


def test_quote_is_normalized_cited_and_does_not_leak_key():
    client, session = provider(
        {
            "Global Quote": {
                "01. symbol": "NVDA",
                "02. open": "170.00",
                "03. high": "175.00",
                "04. low": "169.00",
                "05. price": "173.50",
                "06. volume": "123456",
                "07. latest trading day": "2026-09-03",
                "08. previous close": "171.00",
                "09. change": "2.50",
                "10. change percent": "1.4619%",
            }
        },
        entitlement="realtime",
    )

    quote = client.get_quote("nvda", asset_type=AssetType.STOCK)

    assert quote.price == pytest.approx(173.5)
    assert quote.change_percent == pytest.approx(0.014619)
    assert quote.price_type == "realtime"
    assert quote.to_dict()["asset_type"] == "stock"
    assert session.calls[0]["params"]["apikey"] == "secret-key"
    citation = quote.citations[0].to_dict()
    assert citation["as_of"] == "2026-09-03"
    assert citation["retrieved_at"] == "2026-09-04T01:02:03Z"
    assert "apikey" not in citation["parameters"]
    assert "secret-key" not in str(citation)


def test_symbol_listing_requires_unique_exact_match_and_cites_currency():
    client, session = provider({"bestMatches": [
        {"1. symbol": "NVDA.LON", "8. currency": "GBP"},
        {"1. symbol": "NVDA", "3. type": "Equity", "4. region": "United States",
         "8. currency": "USD"},
    ]})
    listing = client.get_symbol_listing("nvda")
    assert listing.symbol == "NVDA"
    assert listing.currency == "USD"
    assert listing.citations[0].dataset == "SYMBOL_SEARCH"
    assert session.calls[0]["params"]["keywords"] == "NVDA"
    assert "secret-key" not in str(listing.to_dict())


def test_quote_rejects_different_returned_symbol():
    client, _ = provider({"Global Quote": {"01. symbol": "AMD", "05. price": "100"}})
    with pytest.raises(FinanceDataUpstreamError, match="different symbol"):
        client.get_quote("NVDA")


@pytest.mark.parametrize("matches", [
    [{"1. symbol": "NVDA.LON", "8. currency": "GBP"}],
    [{"1. symbol": "NVDA", "8. currency": "USD"}, {"1. symbol": "NVDA", "8. currency": "GBP"}],
    [{"1. symbol": "NVDA", "8. currency": "unknown"}],
])
def test_symbol_listing_rejects_missing_ambiguous_or_invalid_currency(matches):
    client, _ = provider({"bestMatches": matches})
    with pytest.raises(FinanceDataNotFoundError):
        client.get_symbol_listing("NVDA")


def test_overview_uses_stable_acronym_aware_metric_names():
    client, _ = provider(
        {
            "Symbol": "NVDA",
            "Name": "NVIDIA Corporation",
            "LatestQuarter": "2026-07-31",
            "MarketCapitalization": "4000000000000",
            "SharesOutstanding": "24000000000",
            "EBITDA": "100",
            "PERatio": "42.5",
            "RevenueTTM": "200",
            "DilutedEPSTTM": "3.5",
            "QuarterlyRevenueGrowthYOY": "0.55",
            "EVToRevenue": "20",
        }
    )

    result = client.get_company_overview("NVDA")

    assert result.metrics["ebitda"] == 100
    assert result.metrics["pe_ratio"] == pytest.approx(42.5)
    assert result.metrics["revenue_ttm"] == 200
    assert result.metrics["diluted_eps_ttm"] == pytest.approx(3.5)
    assert result.metrics["quarterly_revenue_growth_yoy"] == pytest.approx(0.55)
    assert result.metrics["ev_to_revenue"] == 20


def test_overview_rejects_different_returned_symbol():
    client, _ = provider({"Symbol": "AMD", "Name": "Advanced Micro Devices"})
    with pytest.raises(FinanceDataUpstreamError, match="different symbol"):
        client.get_company_overview("NVDA")


@pytest.mark.parametrize(
    ("payload", "error"),
    [
        ({"Note": "API call frequency rate limit reached"}, FinanceDataRateLimitError),
        ({"Information": "Invalid API key"}, FinanceDataAuthenticationError),
        ({"Information": "Premium entitlement required"}, FinanceDataUnavailableError),
    ],
)
def test_provider_messages_become_safe_domain_errors(payload, error):
    client, _ = provider(payload)
    with pytest.raises(error) as exc_info:
        client.get_quote("NVDA")
    assert "secret-key" not in str(exc_info.value)


def test_daily_quota_and_retry_after_headers_provide_bounded_safe_retry_hints():
    daily, _ = provider({"Information": "You have reached the daily usage limit of 25 API calls."})
    with pytest.raises(FinanceDataRateLimitError) as daily_error:
        daily.get_quote("NVDA")
    assert daily_error.value.retry_after_seconds == 86_400
    assert "25" not in str(daily_error.value)

    session = Session([Response({}, status_code=429, headers={"Retry-After": "120"})])
    client = AlphaVantageFinanceDataProvider("secret-key", session=session)
    with pytest.raises(FinanceDataRateLimitError) as short_error:
        client.get_quote("NVDA")
    assert short_error.value.retry_after_seconds == 300


def test_transport_and_configuration_errors_are_explicit():
    missing = AlphaVantageFinanceDataProvider(None)
    with pytest.raises(FinanceDataUnavailableError, match="not configured"):
        missing.get_quote("NVDA")
    timed_out = AlphaVantageFinanceDataProvider(
        "key", session=Session(error=requests.Timeout())
    )
    with pytest.raises(FinanceDataUnavailableError, match="timed out"):
        timed_out.get_quote("NVDA")
    with pytest.raises(FinanceDataValidationError):
        AlphaVantageFinanceDataProvider("key", base_url="http://example.com/query")
    with pytest.raises(FinanceDataValidationError):
        missing.get_quote("bad symbol!")


def test_transport_traceback_never_echoes_api_key():
    secret = "private-alpha-vantage-key"
    client = AlphaVantageFinanceDataProvider(
        secret, session=Session(error=requests.ConnectionError(f"request failed: ?apikey={secret}")),
    )
    with pytest.raises(FinanceDataUnavailableError) as captured:
        client.get_quote("NVDA")
    rendered = "".join(traceback.format_exception(captured.value))
    assert secret not in str(captured.value)
    assert secret not in rendered


def test_earnings_history_normalizes_surprise_percentages():
    client, _ = provider(
        {
            "symbol": "NVDA",
            "annualEarnings": [{"fiscalDateEnding": "2025-12-31", "reportedEPS": "3.00"}],
            "quarterlyEarnings": [
                {
                    "fiscalDateEnding": "2025-12-31",
                    "reportedDate": "2026-02-20",
                    "reportedEPS": "0.90",
                    "estimatedEPS": "0.80",
                    "surprise": "0.10",
                    "surprisePercentage": "12.5",
                }
            ],
        }
    )

    result = client.get_company_earnings("NVDA")

    assert result.quarterly_earnings[0].surprise_percentage == pytest.approx(0.125)
    assert result.annual_earnings[0].reported_eps == pytest.approx(3.0)
    assert result.citations[0].dataset == "EARNINGS"


def test_earnings_and_statements_reject_mismatched_response_symbols():
    earnings_client, _ = provider({
        "symbol": "AMD", "annualEarnings": [{"fiscalDateEnding": "2025-12-31", "reportedEPS": "3.00"}],
    })
    with pytest.raises(FinanceDataUpstreamError, match="different symbol"):
        earnings_client.get_company_earnings("NVDA")
    statement_client, _ = provider({
        "symbol": "AMD", "annualReports": [{"fiscalDateEnding": "2025-12-31", "reportedCurrency": "USD", "totalRevenue": "100"}],
    })
    with pytest.raises(FinanceDataUpstreamError, match="different symbol"):
        statement_client.get_financial_statements("NVDA")


def test_news_feed_preserves_original_article_links_and_ticker_sentiment():
    client, session = provider(
        {
            "feed": [
                {
                    "title": "Chip demand rises",
                    "url": "https://publisher.example/article",
                    "time_published": "20260903T101500",
                    "source": "Publisher",
                    "summary": "A cited market update.",
                    "authors": ["Reporter"],
                    "topics": [{"topic": "Technology", "relevance_score": "0.9"}],
                    "overall_sentiment_score": "0.22",
                    "overall_sentiment_label": "Somewhat Bullish",
                    "ticker_sentiment": [
                        {"ticker": "NVDA", "ticker_sentiment_score": "0.31"}
                    ],
                }
            ]
        }
    )

    result = client.get_news(["NVDA", "AMD"], topics=["technology"], limit=10)

    article = result.articles[0]
    assert article.url == "https://publisher.example/article"
    assert article.published_at == "2026-09-03T10:15:00Z"
    assert article.ticker_sentiment["NVDA"] == pytest.approx(0.31)
    assert session.calls[0]["params"]["tickers"] == "NVDA,AMD"
    assert session.calls[0]["params"]["topics"] == "technology"
    assert "apikey" not in result.citations[0].parameters


def test_in_memory_provider_is_deterministic_and_rejects_missing_records():
    citation = SourceCitation(
        citation_id="fixture-1",
        provider="memory",
        dataset="GLOBAL_QUOTE",
        title="Fixture",
        url="memory://quote/NVDA",
        retrieved_at="2026-09-04T00:00:00Z",
        as_of="2026-09-03",
        parameters={"symbol": "NVDA"},
    )
    quote = MarketQuote(
        symbol="NVDA",
        asset_type=AssetType.STOCK,
        price=173.5,
        currency="USD",
        open=None,
        high=None,
        low=None,
        previous_close=None,
        change=None,
        change_percent=None,
        volume=None,
        market_time="2026-09-03",
        price_type="fixture",
        citations=(citation,),
    )
    client = InMemoryFinanceDataProvider(quotes={(AssetType.STOCK, "NVDA"): quote})

    first = client.get_quote("nvda")
    second = client.get_quote("NVDA")
    assert first == second == quote
    assert first is not quote
    with pytest.raises(FinanceDataNotFoundError):
        client.get_quote("AMD")
    with pytest.raises(FinanceDataValidationError):
        client.get_quote("NVDA", asset_type=AssetType.CRYPTO)


def test_factory_uses_explicit_configuration(monkeypatch):
    import app.finance.data.factory as factory

    monkeypatch.setattr(
        factory,
        "settings",
        SimpleNamespace(
            finance_data_provider="alpha_vantage",
            alpha_vantage_api_key="configured",
            alpha_vantage_base_url="https://www.alphavantage.co/query",
            finance_data_timeout=9.0,
            alpha_vantage_quote_entitlement="delayed",
        ),
    )
    result = factory.create_finance_data_provider()
    assert isinstance(result, AlphaVantageFinanceDataProvider)
    assert result.available()
    assert result.timeout == 9.0
    assert result.quote_entitlement == "delayed"
    assert isinstance(factory.create_finance_data_provider("memory"), InMemoryFinanceDataProvider)
    with pytest.raises(FinanceDataValidationError):
        factory.create_finance_data_provider("unknown")


def test_existing_finance_key_name_is_reused(monkeypatch):
    from app.core.settings import finance_api_key

    monkeypatch.delenv("ALPHA_VANTAGE_API_KEY", raising=False)
    monkeypatch.setenv("ALPE_API_KEY", "existing-key")
    assert finance_api_key() == "existing-key"

    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", "canonical-key")
    assert finance_api_key() == "canonical-key"
