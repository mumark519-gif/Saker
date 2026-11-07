"""Deterministic in-memory finance provider for tests and local fixtures."""

from __future__ import annotations

import copy
import hashlib
from collections.abc import Mapping, Sequence

from app.finance.data.models import (
    AdjustedPriceSeries,
    AssetType,
    CommoditySeries,
    CompanyEarnings,
    CompanyFinancials,
    CompanyOverview,
    ExchangeRate,
    MarketQuote,
    NewsFeed,
    SourceCitation,
    StatementType,
    SymbolListing,
)
from app.finance.data.provider import (
    FinanceDataNotFoundError,
    FinanceDataProvider,
    FinanceDataValidationError,
)


class InMemoryFinanceDataProvider(FinanceDataProvider):
    """Network-free provider whose records are supplied explicitly by tests.

    It intentionally ships without fabricated market values. Callers seed the
    exact immutable records they need, keeping every test deterministic while
    preventing demo prices from being mistaken for live data.
    """

    name = "memory"

    def __init__(
        self,
        *,
        quotes: Mapping[tuple[AssetType | str, str], MarketQuote] | None = None,
        listings: Mapping[str, SymbolListing] | None = None,
        weekly_adjusted_prices: Mapping[str, AdjustedPriceSeries] | None = None,
        overviews: Mapping[str, CompanyOverview] | None = None,
        financials: Mapping[str, CompanyFinancials] | None = None,
        earnings: Mapping[str, CompanyEarnings] | None = None,
        news: Mapping[tuple[tuple[str, ...], tuple[str, ...]], NewsFeed] | None = None,
        fx_rates: Mapping[tuple[str, str], ExchangeRate] | None = None,
        crypto_rates: Mapping[tuple[str, str], ExchangeRate] | None = None,
        commodity_series: Mapping[tuple[str, str], CommoditySeries] | None = None,
    ) -> None:
        self._quotes = {
            (_asset_type(asset_type), _key(symbol)): copy.deepcopy(record)
            for (asset_type, symbol), record in (quotes or {}).items()
        }
        self._weekly_adjusted_prices = {
            _key(symbol): copy.deepcopy(record) for symbol, record in (weekly_adjusted_prices or {}).items()
        }
        self._listings = {_key(symbol): copy.deepcopy(record) for symbol, record in (listings or {}).items()}
        self._overviews = {_key(symbol): copy.deepcopy(record) for symbol, record in (overviews or {}).items()}
        self._financials = {
            _key(symbol): copy.deepcopy(record) for symbol, record in (financials or {}).items()
        }
        self._earnings = {_key(symbol): copy.deepcopy(record) for symbol, record in (earnings or {}).items()}
        self._news = {
            (
                tuple(sorted(_key(symbol) for symbol in symbols)),
                tuple(sorted(str(topic).strip().lower() for topic in topics if str(topic).strip())),
            ): copy.deepcopy(record)
            for (symbols, topics), record in (news or {}).items()
        }
        self._fx_rates = {
            (_key(base), _key(quote)): copy.deepcopy(record)
            for (base, quote), record in (fx_rates or {}).items()
        }
        self._crypto_rates = {
            (_key(base), _key(quote)): copy.deepcopy(record)
            for (base, quote), record in (crypto_rates or {}).items()
        }
        self._commodity_series = {
            (_key(symbol), str(interval).strip().lower()): copy.deepcopy(record)
            for (symbol, interval), record in (commodity_series or {}).items()
        }

    def available(self) -> bool:
        return True

    def get_quote(self, symbol: str, *, asset_type: AssetType = AssetType.STOCK) -> MarketQuote:
        normalized_type = _asset_type(asset_type)
        if normalized_type not in {AssetType.STOCK, AssetType.ETF}:
            raise FinanceDataValidationError("Quote asset type must be stock or etf.", provider=self.name)
        key = (normalized_type, _key(symbol))
        return self._get(self._quotes, key, f"quote for {key[1]}")

    def get_weekly_adjusted_prices(self, symbol: str) -> AdjustedPriceSeries:
        key = _key(symbol)
        return self._get(self._weekly_adjusted_prices, key, f"weekly adjusted prices for {key}")

    def get_symbol_listing(self, symbol: str) -> SymbolListing:
        key = _key(symbol)
        return self._get(self._listings, key, f"symbol listing for {key}")

    def get_company_overview(self, symbol: str) -> CompanyOverview:
        key = _key(symbol)
        return self._get(self._overviews, key, f"company overview for {key}")

    def get_financial_statements(
        self,
        symbol: str,
        *,
        statement_types: Sequence[StatementType] = tuple(StatementType),
    ) -> CompanyFinancials:
        key = _key(symbol)
        record = self._get(self._financials, key, f"financial statements for {key}")
        selected = _statement_types(statement_types)
        citations = tuple(
            citation
            for citation in record.citations
            if citation.dataset.lower() in {item.value for item in selected}
            or citation.dataset.upper()
            in {
                {
                    StatementType.INCOME: "INCOME_STATEMENT",
                    StatementType.BALANCE_SHEET: "BALANCE_SHEET",
                    StatementType.CASH_FLOW: "CASH_FLOW",
                }[item]
                for item in selected
            }
        )
        return CompanyFinancials(
            symbol=record.symbol,
            income_statement=record.income_statement if StatementType.INCOME in selected else (),
            balance_sheet=record.balance_sheet if StatementType.BALANCE_SHEET in selected else (),
            cash_flow=record.cash_flow if StatementType.CASH_FLOW in selected else (),
            citations=citations or record.citations,
        )

    def get_fx_rate(self, base_currency: str, quote_currency: str) -> ExchangeRate:
        key = (_key(base_currency), _key(quote_currency))
        return self._get(self._fx_rates, key, f"FX rate for {key[0]}/{key[1]}")

    def get_company_earnings(self, symbol: str) -> CompanyEarnings:
        key = _key(symbol)
        return self._get(self._earnings, key, f"earnings for {key}")

    def get_news(
        self,
        symbols: Sequence[str],
        *,
        topics: Sequence[str] = (),
        limit: int = 50,
    ) -> NewsFeed:
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise FinanceDataValidationError("News limit must be a positive integer.", provider=self.name)
        normalized_symbols = tuple(sorted({_key(symbol) for symbol in symbols}))
        if not normalized_symbols:
            raise FinanceDataValidationError("At least one news symbol is required.", provider=self.name)
        normalized_topics = tuple(
            sorted({str(topic).strip().lower() for topic in topics if str(topic).strip()})
        )
        record = self._get(
            self._news,
            (normalized_symbols, normalized_topics),
            f"news for {', '.join(normalized_symbols)}",
        )
        return NewsFeed(
            symbols=record.symbols,
            topics=record.topics,
            articles=record.articles[:limit],
            citations=record.citations,
        )

    def get_crypto_rate(self, symbol: str, quote_currency: str = "USD") -> ExchangeRate:
        key = (_key(symbol), _key(quote_currency))
        return self._get(self._crypto_rates, key, f"crypto rate for {key[0]}/{key[1]}")

    def get_commodity_series(
        self,
        symbol: str,
        *,
        interval: str = "monthly",
        limit: int | None = None,
    ) -> CommoditySeries:
        key = (_key(symbol).replace(" ", "_"), str(interval).strip().lower())
        record = self._get(self._commodity_series, key, f"commodity series for {key[0]} ({key[1]})")
        if limit is None:
            return record
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise FinanceDataValidationError("Commodity series limit must be a positive integer.", provider=self.name)
        return CommoditySeries(
            symbol=record.symbol,
            name=record.name,
            interval=record.interval,
            unit=record.unit,
            points=record.points[-limit:],
            warnings=record.warnings,
            citations=record.citations,
        )

    @staticmethod
    def citation(
        dataset: str,
        record_key: str,
        *,
        as_of: str | None = None,
        retrieved_at: str = "2000-01-01T00:00:00Z",
    ) -> SourceCitation:
        """Create stable source metadata for an explicitly seeded fixture."""

        normalized_dataset = str(dataset).strip()
        normalized_key = str(record_key).strip().upper()
        digest = hashlib.sha256(f"{normalized_dataset}:{normalized_key}:{retrieved_at}".encode()).hexdigest()[:16]
        return SourceCitation(
            citation_id=f"memory-{digest}",
            provider="memory",
            dataset=normalized_dataset,
            title=f"Deterministic fixture: {normalized_dataset}",
            url=f"memory://finance/{normalized_dataset}/{normalized_key}",
            retrieved_at=retrieved_at,
            as_of=as_of,
            parameters={"record_key": normalized_key},
            notes=("Explicit test fixture; not live market data.",),
        )

    def _get(self, records: Mapping[object, object], key: object, label: str):
        try:
            return copy.deepcopy(records[key])
        except KeyError as exc:
            raise FinanceDataNotFoundError(
                f"The in-memory finance provider has no {label}.", provider=self.name
            ) from exc


def _key(value: object) -> str:
    normalized = str(value or "").strip().upper()
    if not normalized:
        raise FinanceDataValidationError("Finance data lookup key cannot be empty.", provider="memory")
    return normalized


def _asset_type(value: AssetType | str) -> AssetType:
    try:
        return value if isinstance(value, AssetType) else AssetType(str(value).strip().lower())
    except ValueError as exc:
        raise FinanceDataValidationError("Unsupported finance asset type.", provider="memory") from exc


def _statement_types(values: Sequence[StatementType]) -> tuple[StatementType, ...]:
    if isinstance(values, (str, StatementType)):
        raw_values: Sequence[StatementType | str] = (values,)
    else:
        raw_values = values
    normalized: list[StatementType] = []
    for value in raw_values:
        try:
            item = value if isinstance(value, StatementType) else StatementType(str(value).strip().lower())
        except ValueError as exc:
            raise FinanceDataValidationError("Unsupported financial statement type.", provider="memory") from exc
        if item not in normalized:
            normalized.append(item)
    if not normalized:
        raise FinanceDataValidationError("At least one financial statement type is required.", provider="memory")
    return tuple(normalized)
