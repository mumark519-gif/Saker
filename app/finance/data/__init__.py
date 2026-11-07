"""Finance market and fundamentals data contracts."""

from app.finance.data.alpha_vantage import AlphaVantageFinanceDataProvider
from app.finance.data.factory import create_finance_data_provider
from app.finance.data.memory import InMemoryFinanceDataProvider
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
    FinanceDataError,
    FinanceDataNotFoundError,
    FinanceDataProvider,
    FinanceDataRateLimitError,
    FinanceDataUnavailableError,
    FinanceDataUpstreamError,
    FinanceDataValidationError,
)

__all__ = [
    "AdjustedPriceSeries",
    "AlphaVantageFinanceDataProvider",
    "AssetType",
    "CommoditySeries",
    "CompanyFinancials",
    "CompanyEarnings",
    "CompanyOverview",
    "ExchangeRate",
    "EarningsReport",
    "FinanceDataAuthenticationError",
    "FinanceDataError",
    "FinanceDataNotFoundError",
    "FinanceDataProvider",
    "FinanceDataRateLimitError",
    "FinanceDataUnavailableError",
    "FinanceDataUpstreamError",
    "FinanceDataValidationError",
    "InMemoryFinanceDataProvider",
    "MarketQuote",
    "NewsArticle",
    "NewsFeed",
    "SourceCitation",
    "StatementReport",
    "StatementType",
    "SymbolListing",
    "TimeSeriesPoint",
    "create_finance_data_provider",
]
