"""Alpha Vantage adapter for normalized Falcon finance data.

The adapter follows the provider's documented REST response shapes and never
places the API key in citations or exception messages.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlparse

import requests

from app.finance.data.models import (
    AdjustedPriceSeries,
    AssetType,
    CommoditySeries,
    CompanyEarnings,
    CompanyFinancials,
    CompanyOverview,
    EarningsReport,
    ExchangeRate,
    MarketQuote,
    NewsArticle,
    NewsFeed,
    SourceCitation,
    StatementReport,
    StatementType,
    SymbolListing,
    TimeSeriesPoint,
)
from app.finance.data.provider import (
    FinanceDataAuthenticationError,
    FinanceDataNotFoundError,
    FinanceDataProvider,
    FinanceDataRateLimitError,
    FinanceDataUnavailableError,
    FinanceDataUpstreamError,
    FinanceDataValidationError,
)

_SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-_:]{0,31}$")
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_CRYPTO_RE = re.compile(r"^[A-Z0-9]{2,12}$")
_CAMEL_BOUNDARY_RE = re.compile(r"(?<!^)(?=[A-Z])")

_OVERVIEW_METRICS = {
    "EBITDA": "ebitda",
    "PERatio": "pe_ratio",
    "PEGRatio": "peg_ratio",
    "BookValue": "book_value",
    "DividendPerShare": "dividend_per_share",
    "DividendYield": "dividend_yield",
    "EPS": "eps",
    "RevenuePerShareTTM": "revenue_per_share_ttm",
    "ProfitMargin": "profit_margin",
    "OperatingMarginTTM": "operating_margin_ttm",
    "ReturnOnAssetsTTM": "return_on_assets_ttm",
    "ReturnOnEquityTTM": "return_on_equity_ttm",
    "RevenueTTM": "revenue_ttm",
    "GrossProfitTTM": "gross_profit_ttm",
    "DilutedEPSTTM": "diluted_eps_ttm",
    "QuarterlyEarningsGrowthYOY": "quarterly_earnings_growth_yoy",
    "QuarterlyRevenueGrowthYOY": "quarterly_revenue_growth_yoy",
    "AnalystTargetPrice": "analyst_target_price",
    "TrailingPE": "trailing_pe",
    "ForwardPE": "forward_pe",
    "PriceToSalesRatioTTM": "price_to_sales_ratio_ttm",
    "PriceToBookRatio": "price_to_book_ratio",
    "EVToRevenue": "ev_to_revenue",
    "EVToEBITDA": "ev_to_ebitda",
    "Beta": "beta",
    "52WeekHigh": "week_52_high",
    "52WeekLow": "week_52_low",
}

_FUNCTION_DOC_ANCHORS = {
    "SYMBOL_SEARCH": "symbolsearch",
    "TIME_SERIES_WEEKLY_ADJUSTED": "weeklyadj",
    "GLOBAL_QUOTE": "latestprice",
    "OVERVIEW": "company-information",
    "INCOME_STATEMENT": "income-statement",
    "BALANCE_SHEET": "balance-sheet",
    "CASH_FLOW": "cash-flow",
    "EARNINGS": "earnings",
    "NEWS_SENTIMENT": "news-sentiment",
    "CURRENCY_EXCHANGE_RATE": "currency-exchange",
    "GOLD_SILVER_HISTORY": "gold-silver-history",
    "WTI": "wti",
    "BRENT": "brent",
    "NATURAL_GAS": "natural-gas",
    "COPPER": "copper",
    "ALUMINUM": "aluminum",
    "WHEAT": "wheat",
    "CORN": "corn",
    "COTTON": "cotton",
    "SUGAR": "sugar",
    "COFFEE": "coffee",
    "ALL_COMMODITIES": "all-commodities",
}

_STATEMENT_FUNCTIONS = {
    StatementType.INCOME: "INCOME_STATEMENT",
    StatementType.BALANCE_SHEET: "BALANCE_SHEET",
    StatementType.CASH_FLOW: "CASH_FLOW",
}

_COMMODITY_ALIASES = {
    "XAU": "GOLD",
    "XAG": "SILVER",
}
_ENERGY_COMMODITIES = {"WTI", "BRENT", "NATURAL_GAS"}
_MACRO_COMMODITIES = {
    "COPPER",
    "ALUMINUM",
    "WHEAT",
    "CORN",
    "COTTON",
    "SUGAR",
    "COFFEE",
    "ALL_COMMODITIES",
}
_METALS = {"GOLD", "SILVER"}
_SUPPORTED_COMMODITIES = _ENERGY_COMMODITIES | _MACRO_COMMODITIES | _METALS


class AlphaVantageFinanceDataProvider(FinanceDataProvider):
    """Synchronous Alpha Vantage client with normalized, cited outputs."""

    name = "alpha_vantage"
    default_base_url = "https://www.alphavantage.co/query"
    documentation_url = "https://www.alphavantage.co/documentation/"

    def __init__(
        self,
        api_key: str | None = None,
        *,
        base_url: str | None = None,
        timeout: float = 15.0,
        quote_entitlement: str | None = None,
        session: requests.Session | Any | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.api_key = (api_key or "").strip() or None
        self.base_url = (base_url or self.default_base_url).strip()
        self.timeout = _validate_timeout(timeout)
        self.quote_entitlement = _normalize_entitlement(quote_entitlement)
        self.session = session or requests.Session()
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        _validate_base_url(self.base_url)

    def available(self) -> bool:
        return bool(self.api_key)

    def get_symbol_listing(self, symbol: str) -> SymbolListing:
        normalized_symbol = _validate_symbol(symbol)
        parameters = {"keywords": normalized_symbol}
        payload, retrieved_at = self._request("SYMBOL_SEARCH", parameters)
        matches = payload.get("bestMatches")
        if not isinstance(matches, list):
            raise FinanceDataNotFoundError(
                f"No symbol-search listing was found for {normalized_symbol}.", provider=self.name
            )
        exact = [item for item in matches if isinstance(item, Mapping)
                 and str(item.get("1. symbol") or "").strip().upper() == normalized_symbol]
        if len(exact) != 1:
            raise FinanceDataNotFoundError(
                f"An unambiguous exact listing was not found for {normalized_symbol}.", provider=self.name
            )
        match = exact[0]
        currency = str(match.get("8. currency") or "").strip().upper()
        if not _CURRENCY_RE.fullmatch(currency):
            raise FinanceDataNotFoundError(
                f"The exact listing for {normalized_symbol} has no usable currency.", provider=self.name
            )
        citation = self._citation(
            "SYMBOL_SEARCH", parameters, retrieved_at=retrieved_at, as_of=None,
            notes=("Currency is sourced from an exact symbol-search match, not the quote payload.",),
        )
        return SymbolListing(
            symbol=normalized_symbol, currency=currency,
            region=_optional_text(match.get("4. region")),
            instrument_type=_optional_text(match.get("3. type")),
            citations=(citation,),
        )

    def get_weekly_adjusted_prices(self, symbol: str) -> AdjustedPriceSeries:
        normalized_symbol = _validate_symbol(symbol)
        parameters = {"symbol": normalized_symbol}
        payload, retrieved_at = self._request("TIME_SERIES_WEEKLY_ADJUSTED", parameters)
        raw = payload.get("Weekly Adjusted Time Series")
        if not isinstance(raw, Mapping) or not raw:
            raise FinanceDataNotFoundError(
                f"No weekly adjusted prices were found for {normalized_symbol}.", provider=self.name
            )
        points: list[TimeSeriesPoint] = []
        for raw_date, values in raw.items():
            try:
                parsed_date = date.fromisoformat(str(raw_date))
            except ValueError as exc:
                raise FinanceDataUpstreamError("Alpha Vantage returned an invalid weekly price date.", provider=self.name) from exc
            if not isinstance(values, Mapping):
                raise FinanceDataUpstreamError("Alpha Vantage returned malformed weekly price data.", provider=self.name)
            price = _number(values.get("5. adjusted close"), "adjusted_close", required=True)
            if price <= 0:
                raise FinanceDataUpstreamError("Alpha Vantage returned a non-positive adjusted close.", provider=self.name)
            points.append(TimeSeriesPoint(date=parsed_date.isoformat(), value=price))
        points.sort(key=lambda item: item.date)
        if len(points) < 2:
            raise FinanceDataNotFoundError(
                f"Not enough weekly adjusted prices were found for {normalized_symbol}.", provider=self.name
            )
        citation = self._citation(
            "TIME_SERIES_WEEKLY_ADJUSTED", parameters, retrieved_at=retrieved_at,
            as_of=points[-1].date,
            notes=("Vendor-adjusted weekly close; historical data, not a live quote.",),
        )
        return AdjustedPriceSeries(
            symbol=normalized_symbol, interval="weekly", points=tuple(points), citations=(citation,)
        )

    def get_quote(self, symbol: str, *, asset_type: AssetType = AssetType.STOCK) -> MarketQuote:
        normalized_symbol = _validate_symbol(symbol)
        normalized_asset_type = _normalize_quote_asset_type(asset_type)
        parameters: dict[str, str] = {"symbol": normalized_symbol}
        if self.quote_entitlement:
            parameters["entitlement"] = self.quote_entitlement
        payload, retrieved_at = self._request("GLOBAL_QUOTE", parameters)
        raw = payload.get("Global Quote")
        if not isinstance(raw, Mapping) or not raw:
            raise FinanceDataNotFoundError(
                f"No Alpha Vantage quote was found for {normalized_symbol}.", provider=self.name
            )

        returned_symbol = _optional_text(raw.get("01. symbol")) or normalized_symbol
        if returned_symbol.upper() != normalized_symbol:
            raise FinanceDataUpstreamError(
                "Alpha Vantage returned a quote for a different symbol.", provider=self.name
            )
        market_time = _optional_text(raw.get("07. latest trading day"))
        price_type = self.quote_entitlement or "end_of_day"
        freshness_note = {
            "end_of_day": "The default quote feed is end-of-day; it must not be presented as real-time.",
            "delayed": "The quote was requested with the provider's delayed-data entitlement.",
            "realtime": "The quote was requested with the provider's real-time entitlement.",
        }[price_type]
        citation = self._citation(
            "GLOBAL_QUOTE",
            parameters,
            retrieved_at=retrieved_at,
            as_of=market_time,
            notes=(freshness_note,),
        )
        return MarketQuote(
            symbol=returned_symbol.upper(),
            asset_type=normalized_asset_type,
            price=_number(raw.get("05. price"), "price", required=True),
            currency=None,
            open=_number(raw.get("02. open"), "open"),
            high=_number(raw.get("03. high"), "high"),
            low=_number(raw.get("04. low"), "low"),
            previous_close=_number(raw.get("08. previous close"), "previous_close"),
            change=_number(raw.get("09. change"), "change"),
            change_percent=_percent(raw.get("10. change percent"), "change_percent"),
            volume=_integer(raw.get("06. volume"), "volume"),
            market_time=market_time,
            price_type=price_type,
            citations=(citation,),
        )

    def get_company_overview(self, symbol: str) -> CompanyOverview:
        normalized_symbol = _validate_symbol(symbol)
        parameters = {"symbol": normalized_symbol}
        payload, retrieved_at = self._request("OVERVIEW", parameters)
        returned_symbol = _optional_text(payload.get("Symbol"))
        name = _optional_text(payload.get("Name"))
        if not returned_symbol or not name:
            raise FinanceDataNotFoundError(
                f"No Alpha Vantage company overview was found for {normalized_symbol}.", provider=self.name
            )
        if returned_symbol.upper() != normalized_symbol:
            raise FinanceDataUpstreamError(
                "Alpha Vantage returned a company overview for a different symbol.", provider=self.name
            )

        latest_quarter = _optional_text(payload.get("LatestQuarter"))
        metrics = {
            normalized: _scalar(payload.get(upstream))
            for upstream, normalized in _OVERVIEW_METRICS.items()
        }
        citation = self._citation(
            "OVERVIEW", parameters, retrieved_at=retrieved_at, as_of=latest_quarter
        )
        return CompanyOverview(
            symbol=returned_symbol.upper(),
            name=name,
            description=_optional_text(payload.get("Description")),
            cik=_optional_text(payload.get("CIK")),
            exchange=_optional_text(payload.get("Exchange")),
            currency=_optional_text(payload.get("Currency")),
            country=_optional_text(payload.get("Country")),
            sector=_optional_text(payload.get("Sector")),
            industry=_optional_text(payload.get("Industry")),
            address=_optional_text(payload.get("Address")),
            fiscal_year_end=_optional_text(payload.get("FiscalYearEnd")),
            latest_quarter=latest_quarter,
            market_capitalization=_integer(payload.get("MarketCapitalization"), "market_capitalization"),
            shares_outstanding=_integer(payload.get("SharesOutstanding"), "shares_outstanding"),
            metrics=metrics,
            citations=(citation,),
        )

    def get_financial_statements(
        self,
        symbol: str,
        *,
        statement_types: Sequence[StatementType] = tuple(StatementType),
    ) -> CompanyFinancials:
        normalized_symbol = _validate_symbol(symbol)
        requested_types = _normalize_statement_types(statement_types)
        grouped: dict[StatementType, tuple[StatementReport, ...]] = {
            statement_type: () for statement_type in StatementType
        }
        citations: list[SourceCitation] = []
        for statement_type in requested_types:
            function = _STATEMENT_FUNCTIONS[statement_type]
            parameters = {"symbol": normalized_symbol}
            payload, retrieved_at = self._request(function, parameters)
            returned_symbol = _optional_text(payload.get("symbol"))
            if returned_symbol and returned_symbol.upper() != normalized_symbol:
                raise FinanceDataUpstreamError(
                    "Alpha Vantage returned financial statements for a different symbol.", provider=self.name
                )
            reports = _statement_reports(payload, statement_type)
            if not reports:
                raise FinanceDataNotFoundError(
                    f"No {statement_type.value.replace('_', ' ')} data was found for {normalized_symbol}.",
                    provider=self.name,
                )
            grouped[statement_type] = reports
            as_of = max(report.fiscal_date_ending for report in reports)
            citations.append(
                self._citation(function, parameters, retrieved_at=retrieved_at, as_of=as_of)
            )

        return CompanyFinancials(
            symbol=normalized_symbol,
            income_statement=grouped[StatementType.INCOME],
            balance_sheet=grouped[StatementType.BALANCE_SHEET],
            cash_flow=grouped[StatementType.CASH_FLOW],
            citations=tuple(citations),
        )

    def get_fx_rate(self, base_currency: str, quote_currency: str) -> ExchangeRate:
        return self._exchange_rate(
            _validate_currency(base_currency),
            _validate_currency(quote_currency),
            asset_type=AssetType.FX,
        )

    def get_company_earnings(self, symbol: str) -> CompanyEarnings:
        normalized_symbol = _validate_symbol(symbol)
        parameters = {"symbol": normalized_symbol}
        payload, retrieved_at = self._request("EARNINGS", parameters)
        returned_symbol = _optional_text(payload.get("symbol"))
        if returned_symbol and returned_symbol.upper() != normalized_symbol:
            raise FinanceDataUpstreamError(
                "Alpha Vantage returned earnings for a different symbol.", provider=self.name
            )
        annual = _earnings_reports(payload.get("annualEarnings"), "annual")
        quarterly = _earnings_reports(payload.get("quarterlyEarnings"), "quarterly")
        if not annual and not quarterly:
            raise FinanceDataNotFoundError(
                f"No Alpha Vantage earnings data was found for {normalized_symbol}.",
                provider=self.name,
            )
        all_reports = [*annual, *quarterly]
        as_of = max(report.fiscal_date_ending for report in all_reports)
        citation = self._citation(
            "EARNINGS", parameters, retrieved_at=retrieved_at, as_of=as_of
        )
        return CompanyEarnings(
            symbol=normalized_symbol,
            annual_earnings=annual,
            quarterly_earnings=quarterly,
            citations=(citation,),
        )

    def get_news(
        self,
        symbols: Sequence[str],
        *,
        topics: Sequence[str] = (),
        limit: int = 50,
    ) -> NewsFeed:
        normalized_symbols = _normalize_news_symbols(symbols)
        normalized_topics = _normalize_news_topics(topics)
        normalized_limit = _validate_news_limit(limit)
        parameters = {
            "tickers": ",".join(normalized_symbols),
            "limit": str(normalized_limit),
            "sort": "LATEST",
        }
        if normalized_topics:
            parameters["topics"] = ",".join(normalized_topics)
        payload, retrieved_at = self._request("NEWS_SENTIMENT", parameters)
        raw_feed = payload.get("feed")
        if not isinstance(raw_feed, list) or not raw_feed:
            raise FinanceDataNotFoundError(
                f"No Alpha Vantage news was found for {', '.join(normalized_symbols)}.",
                provider=self.name,
            )
        articles: list[NewsArticle] = []
        for item in raw_feed[:normalized_limit]:
            if not isinstance(item, Mapping):
                continue
            title = _optional_text(item.get("title"))
            url = _validated_article_url(item.get("url"))
            if not title or not url:
                continue
            ticker_sentiment: dict[str, float | None] = {}
            raw_tickers = item.get("ticker_sentiment")
            if isinstance(raw_tickers, list):
                for ticker in raw_tickers:
                    if not isinstance(ticker, Mapping):
                        continue
                    ticker_name = _optional_text(ticker.get("ticker"))
                    if ticker_name:
                        ticker_sentiment[ticker_name.upper()] = _number(
                            ticker.get("ticker_sentiment_score"),
                            "ticker_sentiment_score",
                        )
            raw_topics = item.get("topics")
            article_topics = tuple(
                topic
                for topic in (
                    _optional_text(raw.get("topic"))
                    for raw in raw_topics
                    if isinstance(raw, Mapping)
                )
                if topic
            ) if isinstance(raw_topics, list) else ()
            raw_authors = item.get("authors")
            authors = tuple(
                author for author in (_optional_text(value) for value in raw_authors) if author
            ) if isinstance(raw_authors, list) else ()
            articles.append(
                NewsArticle(
                    title=title,
                    url=url,
                    published_at=_news_timestamp(item.get("time_published")),
                    source=_optional_text(item.get("source")),
                    summary=_optional_text(item.get("summary")),
                    authors=authors,
                    topics=article_topics,
                    overall_sentiment_score=_number(
                        item.get("overall_sentiment_score"), "overall_sentiment_score"
                    ),
                    overall_sentiment_label=_optional_text(
                        item.get("overall_sentiment_label")
                    ),
                    ticker_sentiment=ticker_sentiment,
                )
            )
        if not articles:
            raise FinanceDataUpstreamError(
                "Alpha Vantage returned news records without usable titles and URLs.",
                provider=self.name,
            )
        newest = max(
            (article.published_at for article in articles if article.published_at),
            default=None,
        )
        citation = self._citation(
            "NEWS_SENTIMENT",
            parameters,
            retrieved_at=retrieved_at,
            as_of=newest,
            notes=("Article URLs identify the original publisher for row-level verification.",),
        )
        return NewsFeed(
            symbols=normalized_symbols,
            topics=normalized_topics,
            articles=tuple(articles),
            citations=(citation,),
        )

    def get_crypto_rate(self, symbol: str, quote_currency: str = "USD") -> ExchangeRate:
        normalized_symbol = _validate_crypto_symbol(symbol)
        return self._exchange_rate(
            normalized_symbol,
            _validate_currency(quote_currency),
            asset_type=AssetType.CRYPTO,
        )

    def get_commodity_series(
        self,
        symbol: str,
        *,
        interval: str = "monthly",
        limit: int | None = None,
    ) -> CommoditySeries:
        normalized_symbol = _validate_commodity(symbol)
        normalized_interval = _validate_commodity_interval(normalized_symbol, interval)
        normalized_limit = _validate_limit(limit)
        if normalized_symbol in _METALS:
            function = "GOLD_SILVER_HISTORY"
            parameters = {"symbol": normalized_symbol, "interval": normalized_interval}
        else:
            function = normalized_symbol
            parameters = {"interval": normalized_interval}

        payload, retrieved_at = self._request(function, parameters)
        raw_points = payload.get("data")
        if not isinstance(raw_points, list) or not raw_points:
            raise FinanceDataNotFoundError(
                f"No Alpha Vantage commodity data was found for {normalized_symbol}.", provider=self.name
            )

        points: list[TimeSeriesPoint] = []
        dropped = 0
        for item in raw_points:
            if not isinstance(item, Mapping):
                dropped += 1
                continue
            raw_date = _optional_text(item.get("date"))
            value = _number(item.get("value"), "commodity_value")
            if not raw_date or value is None or not _valid_iso_date(raw_date):
                dropped += 1
                continue
            points.append(TimeSeriesPoint(date=raw_date, value=value))
        points.sort(key=lambda point: point.date, reverse=True)
        if normalized_limit is not None:
            points = points[:normalized_limit]
        points.reverse()
        if not points:
            raise FinanceDataUpstreamError(
                f"Alpha Vantage returned no usable commodity observations for {normalized_symbol}.",
                provider=self.name,
            )

        warnings = (f"Dropped {dropped} malformed or missing observations.",) if dropped else ()
        as_of = points[-1].date
        citation = self._citation(
            function,
            parameters,
            retrieved_at=retrieved_at,
            as_of=as_of,
            notes=(
                "Commodity data may be sourced by Alpha Vantage from FRED or public agencies; consult provider documentation.",
            ),
        )
        return CommoditySeries(
            symbol=normalized_symbol,
            name=_optional_text(payload.get("name")) or normalized_symbol.replace("_", " ").title(),
            interval=_optional_text(payload.get("interval")) or normalized_interval,
            unit=_optional_text(payload.get("unit")),
            points=tuple(points),
            warnings=warnings,
            citations=(citation,),
        )

    def _exchange_rate(self, base: str, quote: str, *, asset_type: AssetType) -> ExchangeRate:
        if base == quote:
            raise FinanceDataValidationError("Base and quote currencies must be different.", provider=self.name)
        parameters = {"from_currency": base, "to_currency": quote}
        payload, retrieved_at = self._request("CURRENCY_EXCHANGE_RATE", parameters)
        raw = payload.get("Realtime Currency Exchange Rate")
        if not isinstance(raw, Mapping) or not raw:
            raise FinanceDataNotFoundError(
                f"No Alpha Vantage exchange rate was found for {base}/{quote}.", provider=self.name
            )
        refreshed_at = _optional_text(raw.get("6. Last Refreshed"))
        citation = self._citation(
            "CURRENCY_EXCHANGE_RATE",
            parameters,
            retrieved_at=retrieved_at,
            as_of=refreshed_at,
        )
        return ExchangeRate(
            base_currency=(_optional_text(raw.get("1. From_Currency Code")) or base).upper(),
            quote_currency=(_optional_text(raw.get("3. To_Currency Code")) or quote).upper(),
            asset_type=asset_type,
            rate=_number(raw.get("5. Exchange Rate"), "exchange_rate", required=True),
            bid=_number(raw.get("8. Bid Price"), "bid"),
            ask=_number(raw.get("9. Ask Price"), "ask"),
            refreshed_at=refreshed_at,
            timezone=_optional_text(raw.get("7. Time Zone")),
            citations=(citation,),
        )

    def _request(self, function: str, parameters: Mapping[str, str]) -> tuple[Mapping[str, Any], str]:
        if not self.api_key:
            raise FinanceDataUnavailableError(
                "Alpha Vantage is unavailable because ALPHA_VANTAGE_API_KEY is not configured.",
                provider=self.name,
            )
        request_parameters = {"function": function, **parameters, "apikey": self.api_key}
        try:
            response = self.session.get(self.base_url, params=request_parameters, timeout=self.timeout)
        except requests.Timeout:
            raise FinanceDataUnavailableError(
                f"Alpha Vantage timed out after {self.timeout:g} seconds.", provider=self.name
            ) from None
        except requests.RequestException:
            raise FinanceDataUnavailableError(
                "Alpha Vantage could not be reached.", provider=self.name
            ) from None

        status_code = int(getattr(response, "status_code", 0))
        if status_code in {401, 403}:
            raise FinanceDataAuthenticationError(
                "Alpha Vantage rejected the configured API credentials.", provider=self.name
            )
        if status_code == 429:
            retry_after = _bounded_retry_after(getattr(response, "headers", {}).get("Retry-After"))
            raise FinanceDataRateLimitError(
                "Alpha Vantage request quota was reached; retry after the provider limit resets.",
                provider=self.name,
                retry_after_seconds=retry_after,
            )
        if status_code < 200 or status_code >= 300:
            raise FinanceDataUpstreamError(
                f"Alpha Vantage returned HTTP {status_code or 'unknown'}.", provider=self.name
            )
        try:
            payload = response.json()
        except (TypeError, ValueError):
            raise FinanceDataUpstreamError(
                "Alpha Vantage returned a non-JSON response.", provider=self.name
            ) from None
        if not isinstance(payload, Mapping):
            raise FinanceDataUpstreamError(
                "Alpha Vantage returned an unexpected response shape.", provider=self.name
            )
        self._raise_provider_message(payload)
        return payload, self._iso_now()

    def _raise_provider_message(self, payload: Mapping[str, Any]) -> None:
        message = _optional_text(payload.get("Note")) or _optional_text(payload.get("Information"))
        if message:
            lowered = message.lower()
            if any(term in lowered for term in ("rate limit", "call frequency", "requests per day", "calls per day", "requests/day", "daily limit", "daily quota", "daily usage", "api calls")):
                daily_limit = any(term in lowered for term in ("per day", "requests/day", "daily limit", "daily quota", "daily usage"))
                raise FinanceDataRateLimitError(
                    "Alpha Vantage request quota was reached; retry after the provider limit resets.",
                    provider=self.name,
                    retry_after_seconds=86_400 if daily_limit else None,
                )
            if any(term in lowered for term in ("api key", "apikey", "authentication")):
                raise FinanceDataAuthenticationError(
                    "Alpha Vantage rejected the configured API credentials.", provider=self.name
                )
            if any(term in lowered for term in ("premium", "subscription", "entitlement")):
                raise FinanceDataUnavailableError(
                    "The requested Alpha Vantage dataset is not enabled for this subscription.",
                    provider=self.name,
                )
            raise FinanceDataUpstreamError("Alpha Vantage could not fulfill the request.", provider=self.name)
        if _optional_text(payload.get("Error Message")):
            raise FinanceDataUpstreamError(
                "Alpha Vantage rejected the finance data request.", provider=self.name
            )

    def _citation(
        self,
        function: str,
        parameters: Mapping[str, str],
        *,
        retrieved_at: str,
        as_of: str | None,
        notes: tuple[str, ...] = (),
    ) -> SourceCitation:
        safe_parameters = {key: str(value) for key, value in parameters.items() if key.lower() != "apikey"}
        fingerprint = json.dumps(
            {
                "provider": self.name,
                "function": function,
                "parameters": safe_parameters,
                "retrieved_at": retrieved_at,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        citation_id = "av-" + hashlib.sha256(fingerprint.encode("utf-8")).hexdigest()[:16]
        anchor = _FUNCTION_DOC_ANCHORS.get(function)
        url = self.documentation_url + (f"#{anchor}" if anchor else "")
        return SourceCitation(
            citation_id=citation_id,
            provider=self.name,
            dataset=function,
            title=f"Alpha Vantage {function.replace('_', ' ').title()}",
            url=url,
            retrieved_at=retrieved_at,
            as_of=as_of,
            parameters=safe_parameters,
            notes=notes,
        )

    def _iso_now(self) -> str:
        current = self._clock()
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        return current.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _bounded_retry_after(value: Any) -> int | None:
    """Accept only numeric Retry-After seconds; never persist provider text."""
    try:
        seconds = int(str(value))
    except (TypeError, ValueError):
        return None
    return min(max(seconds, 300), 86_400) if seconds >= 0 else None


def _validate_timeout(timeout: float) -> float:
    try:
        normalized = float(timeout)
    except (TypeError, ValueError) as exc:
        raise FinanceDataValidationError("Finance data timeout must be a number.") from exc
    if not math.isfinite(normalized) or normalized <= 0 or normalized > 120:
        raise FinanceDataValidationError("Finance data timeout must be greater than 0 and at most 120 seconds.")
    return normalized


def _validate_base_url(base_url: str) -> None:
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise FinanceDataValidationError("Alpha Vantage base URL must be an absolute HTTP(S) URL.")
    if parsed.username or parsed.password:
        raise FinanceDataValidationError("Alpha Vantage base URL must not contain credentials.")
    if parsed.scheme != "https" and parsed.hostname not in {"127.0.0.1", "localhost"}:
        raise FinanceDataValidationError("Alpha Vantage base URL must use HTTPS outside local tests.")


def _normalize_entitlement(entitlement: str | None) -> str | None:
    value = (entitlement or "").strip().lower()
    if value in {"", "historical", "end_of_day"}:
        return None
    if value not in {"delayed", "realtime"}:
        raise FinanceDataValidationError("Quote entitlement must be empty, delayed, or realtime.")
    return value


def _validate_symbol(symbol: str) -> str:
    value = str(symbol or "").strip().upper()
    if not _SYMBOL_RE.fullmatch(value):
        raise FinanceDataValidationError("Ticker symbol is invalid.")
    return value


def _normalize_quote_asset_type(asset_type: AssetType) -> AssetType:
    try:
        value = asset_type if isinstance(asset_type, AssetType) else AssetType(str(asset_type).strip().lower())
    except ValueError as exc:
        raise FinanceDataValidationError("Quote asset type must be stock or etf.") from exc
    if value not in {AssetType.STOCK, AssetType.ETF}:
        raise FinanceDataValidationError("Quote asset type must be stock or etf.")
    return value


def _validate_currency(currency: str) -> str:
    value = str(currency or "").strip().upper()
    if not _CURRENCY_RE.fullmatch(value):
        raise FinanceDataValidationError("Currency codes must contain exactly three letters.")
    return value


def _validate_crypto_symbol(symbol: str) -> str:
    value = str(symbol or "").strip().upper()
    if not _CRYPTO_RE.fullmatch(value):
        raise FinanceDataValidationError("Cryptocurrency symbol is invalid.")
    return value


def _normalize_statement_types(statement_types: Sequence[StatementType]) -> tuple[StatementType, ...]:
    if isinstance(statement_types, (str, StatementType)):
        raw_values: Sequence[StatementType | str] = (statement_types,)
    else:
        raw_values = statement_types
    normalized: list[StatementType] = []
    for value in raw_values:
        try:
            item = value if isinstance(value, StatementType) else StatementType(str(value).strip().lower())
        except ValueError as exc:
            raise FinanceDataValidationError(f"Unsupported financial statement type: {value}.") from exc
        if item not in normalized:
            normalized.append(item)
    if not normalized:
        raise FinanceDataValidationError("At least one financial statement type is required.")
    return tuple(normalized)


def _statement_reports(payload: Mapping[str, Any], statement_type: StatementType) -> tuple[StatementReport, ...]:
    reports: list[StatementReport] = []
    for source_key, period_type in (("annualReports", "annual"), ("quarterlyReports", "quarterly")):
        raw_reports = payload.get(source_key, [])
        if not isinstance(raw_reports, list):
            raise FinanceDataUpstreamError(f"Alpha Vantage returned malformed {statement_type.value} data.")
        for raw in raw_reports:
            if not isinstance(raw, Mapping):
                continue
            fiscal_date = _optional_text(raw.get("fiscalDateEnding"))
            if not fiscal_date or not _valid_iso_date(fiscal_date):
                continue
            values = {
                _snake_case(str(key)): _scalar(value)
                for key, value in raw.items()
                if key not in {"fiscalDateEnding", "reportedCurrency"}
            }
            reports.append(
                StatementReport(
                    statement_type=statement_type,
                    period_type=period_type,
                    fiscal_date_ending=fiscal_date,
                    reported_currency=_optional_text(raw.get("reportedCurrency")),
                    values=values,
                )
            )
    reports.sort(key=lambda report: (report.fiscal_date_ending, report.period_type), reverse=True)
    return tuple(reports)


def _earnings_reports(value: Any, period_type: str) -> tuple[EarningsReport, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise FinanceDataUpstreamError("Alpha Vantage returned malformed earnings data.")
    reports: list[EarningsReport] = []
    for raw in value:
        if not isinstance(raw, Mapping):
            continue
        fiscal_date = _optional_text(raw.get("fiscalDateEnding"))
        if not fiscal_date or not _valid_iso_date(fiscal_date):
            continue
        reported_date = _optional_text(raw.get("reportedDate"))
        if reported_date and not _valid_iso_date(reported_date):
            reported_date = None
        reports.append(
            EarningsReport(
                fiscal_date_ending=fiscal_date,
                period_type=period_type,
                reported_date=reported_date,
                reported_eps=_number(raw.get("reportedEPS"), "reported_eps"),
                estimated_eps=_number(raw.get("estimatedEPS"), "estimated_eps"),
                surprise=_number(raw.get("surprise"), "earnings_surprise"),
                surprise_percentage=_percent(
                    raw.get("surprisePercentage"), "earnings_surprise_percentage"
                ),
            )
        )
    reports.sort(key=lambda report: report.fiscal_date_ending, reverse=True)
    return tuple(reports)


def _normalize_news_symbols(symbols: Sequence[str]) -> tuple[str, ...]:
    if isinstance(symbols, (str, bytes)):
        raw_symbols: Sequence[str] = (str(symbols),)
    else:
        raw_symbols = symbols
    normalized = tuple(dict.fromkeys(_validate_symbol(symbol) for symbol in raw_symbols))
    if not normalized:
        raise FinanceDataValidationError("At least one news symbol is required.")
    if len(normalized) > 10:
        raise FinanceDataValidationError("At most ten news symbols are supported per request.")
    return normalized


def _normalize_news_topics(topics: Sequence[str]) -> tuple[str, ...]:
    if isinstance(topics, (str, bytes)):
        raw_topics: Sequence[str] = (str(topics),)
    else:
        raw_topics = topics
    normalized: list[str] = []
    for topic in raw_topics:
        value = str(topic).strip().lower().replace(" ", "_")
        if not value:
            continue
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,49}", value):
            raise FinanceDataValidationError("News topics may contain letters, numbers, and underscores.")
        if value not in normalized:
            normalized.append(value)
    return tuple(normalized)


def _validate_news_limit(limit: int) -> int:
    if isinstance(limit, bool):
        raise FinanceDataValidationError("News limit must be an integer from 1 to 1000.")
    try:
        normalized = int(limit)
    except (TypeError, ValueError) as exc:
        raise FinanceDataValidationError("News limit must be an integer from 1 to 1000.") from exc
    if normalized < 1 or normalized > 1000:
        raise FinanceDataValidationError("News limit must be an integer from 1 to 1000.")
    return normalized


def _validated_article_url(value: Any) -> str | None:
    text = _optional_text(value)
    if not text:
        return None
    parsed = urlparse(text)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password:
        return None
    return text


def _news_timestamp(value: Any) -> str | None:
    text = _optional_text(value)
    if not text:
        return None
    for pattern in ("%Y%m%dT%H%M%S", "%Y%m%dT%H%M"):
        try:
            parsed = datetime.strptime(text, pattern).replace(tzinfo=timezone.utc)
            return parsed.isoformat().replace("+00:00", "Z")
        except ValueError:
            continue
    return None


def _validate_commodity(symbol: str) -> str:
    value = str(symbol or "").strip().upper().replace(" ", "_")
    value = _COMMODITY_ALIASES.get(value, value)
    if value not in _SUPPORTED_COMMODITIES:
        allowed = ", ".join(sorted(_SUPPORTED_COMMODITIES))
        raise FinanceDataValidationError(f"Unsupported commodity. Supported values: {allowed}.")
    return value


def _validate_commodity_interval(symbol: str, interval: str) -> str:
    value = str(interval or "").strip().lower()
    allowed = {"daily", "weekly", "monthly"} if symbol in (_ENERGY_COMMODITIES | _METALS) else {
        "monthly",
        "quarterly",
        "annual",
    }
    if value not in allowed:
        raise FinanceDataValidationError(
            f"Unsupported interval for {symbol}. Supported values: {', '.join(sorted(allowed))}."
        )
    return value


def _validate_limit(limit: int | None) -> int | None:
    if limit is None:
        return None
    if isinstance(limit, bool):
        raise FinanceDataValidationError("Commodity series limit must be an integer from 1 to 5000.")
    try:
        value = int(limit)
    except (TypeError, ValueError) as exc:
        raise FinanceDataValidationError("Commodity series limit must be an integer from 1 to 5000.") from exc
    if value < 1 or value > 5000:
        raise FinanceDataValidationError("Commodity series limit must be an integer from 1 to 5000.")
    return value


def _optional_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in {"none", "null", "n/a", "-"}:
        return None
    return text


def _number(value: Any, field: str, *, required: bool = False) -> float | None:
    text = _optional_text(value)
    if text is None:
        if required:
            raise FinanceDataUpstreamError(f"Alpha Vantage response is missing required field: {field}.")
        return None
    try:
        result = float(Decimal(text.replace(",", "")))
    except (InvalidOperation, ValueError) as exc:
        raise FinanceDataUpstreamError(f"Alpha Vantage returned an invalid numeric value for {field}.") from exc
    if not math.isfinite(result):
        raise FinanceDataUpstreamError(f"Alpha Vantage returned an invalid numeric value for {field}.")
    return result


def _integer(value: Any, field: str) -> int | None:
    number = _number(value, field)
    if number is None:
        return None
    if not number.is_integer():
        raise FinanceDataUpstreamError(f"Alpha Vantage returned a non-integer value for {field}.")
    return int(number)


def _percent(value: Any, field: str) -> float | None:
    text = _optional_text(value)
    if text is None:
        return None
    number = _number(text.removesuffix("%").strip(), field)
    return None if number is None else number / 100


def _scalar(value: Any) -> float | int | str | None:
    text = _optional_text(value)
    if text is None:
        return None
    try:
        numeric = Decimal(text.replace(",", ""))
    except InvalidOperation:
        return text
    if not numeric.is_finite():
        return None
    if numeric == numeric.to_integral_value():
        return int(numeric)
    return float(numeric)


def _snake_case(value: str) -> str:
    if value[:1].isdigit():
        value = f"value_{value}"
    return _CAMEL_BOUNDARY_RE.sub("_", value).replace("-", "_").replace(" ", "_").lower()


def _valid_iso_date(value: str) -> bool:
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True
