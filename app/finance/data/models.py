"""Normalized, JSON-safe contracts for Falcon finance data providers."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any, Mapping


class AssetType(str, Enum):
    STOCK = "stock"
    ETF = "etf"
    FX = "fx"
    CRYPTO = "crypto"
    COMMODITY = "commodity"


class StatementType(str, Enum):
    INCOME = "income_statement"
    BALANCE_SHEET = "balance_sheet"
    CASH_FLOW = "cash_flow"


class FinanceRecord:
    """Mixin that converts nested dataclasses and enums to JSON-safe values."""

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(asdict(self))


def _json_safe(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


@dataclass(frozen=True)
class SourceCitation(FinanceRecord):
    """Auditable metadata for a single upstream dataset request."""

    citation_id: str
    provider: str
    dataset: str
    title: str
    url: str
    retrieved_at: str
    as_of: str | None
    parameters: Mapping[str, str]
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class MarketQuote(FinanceRecord):
    symbol: str
    asset_type: AssetType
    price: float
    currency: str | None
    open: float | None
    high: float | None
    low: float | None
    previous_close: float | None
    change: float | None
    change_percent: float | None
    volume: int | None
    market_time: str | None
    price_type: str
    citations: tuple[SourceCitation, ...]


@dataclass(frozen=True)
class SymbolListing(FinanceRecord):
    symbol: str
    currency: str
    region: str | None
    instrument_type: str | None
    citations: tuple[SourceCitation, ...]


@dataclass(frozen=True)
class CompanyOverview(FinanceRecord):
    symbol: str
    name: str
    description: str | None
    cik: str | None
    exchange: str | None
    currency: str | None
    country: str | None
    sector: str | None
    industry: str | None
    address: str | None
    fiscal_year_end: str | None
    latest_quarter: str | None
    market_capitalization: int | None
    shares_outstanding: int | None
    metrics: Mapping[str, float | int | str | None]
    citations: tuple[SourceCitation, ...]


@dataclass(frozen=True)
class StatementReport(FinanceRecord):
    statement_type: StatementType
    period_type: str
    fiscal_date_ending: str
    reported_currency: str | None
    values: Mapping[str, float | int | str | None]


@dataclass(frozen=True)
class CompanyFinancials(FinanceRecord):
    symbol: str
    income_statement: tuple[StatementReport, ...]
    balance_sheet: tuple[StatementReport, ...]
    cash_flow: tuple[StatementReport, ...]
    citations: tuple[SourceCitation, ...]


@dataclass(frozen=True)
class EarningsReport(FinanceRecord):
    fiscal_date_ending: str
    period_type: str
    reported_date: str | None
    reported_eps: float | None
    estimated_eps: float | None
    surprise: float | None
    surprise_percentage: float | None


@dataclass(frozen=True)
class CompanyEarnings(FinanceRecord):
    symbol: str
    annual_earnings: tuple[EarningsReport, ...]
    quarterly_earnings: tuple[EarningsReport, ...]
    citations: tuple[SourceCitation, ...]


@dataclass(frozen=True)
class NewsArticle(FinanceRecord):
    title: str
    url: str
    published_at: str | None
    source: str | None
    summary: str | None
    authors: tuple[str, ...]
    topics: tuple[str, ...]
    overall_sentiment_score: float | None
    overall_sentiment_label: str | None
    ticker_sentiment: Mapping[str, float | None]


@dataclass(frozen=True)
class NewsFeed(FinanceRecord):
    symbols: tuple[str, ...]
    topics: tuple[str, ...]
    articles: tuple[NewsArticle, ...]
    citations: tuple[SourceCitation, ...]


@dataclass(frozen=True)
class ExchangeRate(FinanceRecord):
    base_currency: str
    quote_currency: str
    asset_type: AssetType
    rate: float
    bid: float | None
    ask: float | None
    refreshed_at: str | None
    timezone: str | None
    citations: tuple[SourceCitation, ...]


@dataclass(frozen=True)
class TimeSeriesPoint(FinanceRecord):
    date: str
    value: float


@dataclass(frozen=True)
class AdjustedPriceSeries(FinanceRecord):
    symbol: str
    interval: str
    points: tuple[TimeSeriesPoint, ...]
    citations: tuple[SourceCitation, ...]


@dataclass(frozen=True)
class CommoditySeries(FinanceRecord):
    symbol: str
    name: str
    interval: str
    unit: str | None
    points: tuple[TimeSeriesPoint, ...]
    warnings: tuple[str, ...]
    citations: tuple[SourceCitation, ...]
