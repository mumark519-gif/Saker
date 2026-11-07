"""Provider interface and domain errors for finance market data."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence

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
    StatementType,
    SymbolListing,
)


class FinanceDataError(RuntimeError):
    """Base class for errors that callers may safely surface to users."""

    code = "finance_data_error"

    def __init__(self, message: str, *, provider: str | None = None) -> None:
        super().__init__(message)
        self.provider = provider


class FinanceDataValidationError(FinanceDataError, ValueError):
    code = "invalid_finance_data_request"


class FinanceDataUnavailableError(FinanceDataError):
    code = "finance_data_unavailable"


class FinanceDataAuthenticationError(FinanceDataUnavailableError):
    code = "finance_data_authentication_failed"


class FinanceDataRateLimitError(FinanceDataUnavailableError):
    code = "finance_data_rate_limited"

    def __init__(self, message: str, *, provider: str | None = None, retry_after_seconds: int | None = None) -> None:
        super().__init__(message, provider=provider)
        self.retry_after_seconds = retry_after_seconds


class FinanceDataNotFoundError(FinanceDataError):
    code = "finance_data_not_found"


class FinanceDataUpstreamError(FinanceDataUnavailableError):
    code = "finance_data_upstream_error"


class FinanceDataProvider(ABC):
    """Normalized finance data source used by Falcon workflows."""

    name: str

    @abstractmethod
    def available(self) -> bool:
        """Return whether the provider has the required local configuration."""

    @abstractmethod
    def get_quote(self, symbol: str, *, asset_type: AssetType = AssetType.STOCK) -> MarketQuote:
        """Return the latest supported stock or ETF quote."""

    @abstractmethod
    def get_symbol_listing(self, symbol: str) -> SymbolListing:
        """Return an exact symbol's independently sourced listing currency."""

    @abstractmethod
    def get_weekly_adjusted_prices(self, symbol: str) -> AdjustedPriceSeries:
        """Return historical weekly adjusted closes for a stock or ETF."""

    @abstractmethod
    def get_company_overview(self, symbol: str) -> CompanyOverview:
        """Return normalized company identity and market metrics."""

    @abstractmethod
    def get_financial_statements(
        self,
        symbol: str,
        *,
        statement_types: Sequence[StatementType] = tuple(StatementType),
    ) -> CompanyFinancials:
        """Return selected annual and quarterly company statements."""

    @abstractmethod
    def get_company_earnings(self, symbol: str) -> CompanyEarnings:
        """Return normalized annual and quarterly reported earnings."""

    @abstractmethod
    def get_news(
        self,
        symbols: Sequence[str],
        *,
        topics: Sequence[str] = (),
        limit: int = 50,
    ) -> NewsFeed:
        """Return source-linked market news for symbols and optional topics."""

    @abstractmethod
    def get_fx_rate(self, base_currency: str, quote_currency: str) -> ExchangeRate:
        """Return a physical-currency exchange rate."""

    @abstractmethod
    def get_crypto_rate(self, symbol: str, quote_currency: str = "USD") -> ExchangeRate:
        """Return a digital-currency exchange rate."""

    @abstractmethod
    def get_commodity_series(
        self,
        symbol: str,
        *,
        interval: str = "monthly",
        limit: int | None = None,
    ) -> CommoditySeries:
        """Return a normalized historical commodity series."""
