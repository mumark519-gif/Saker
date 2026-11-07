"""Configuration-backed finance data provider factory."""

from __future__ import annotations

from app.core.settings import settings
from app.finance.data.alpha_vantage import AlphaVantageFinanceDataProvider
from app.finance.data.memory import InMemoryFinanceDataProvider
from app.finance.data.provider import FinanceDataProvider, FinanceDataValidationError


def create_finance_data_provider(name: str | None = None) -> FinanceDataProvider:
    selected = (name or settings.finance_data_provider).strip().lower().replace("-", "_")
    if selected in {"alpha_vantage", "alphavantage"}:
        return AlphaVantageFinanceDataProvider(
            api_key=settings.alpha_vantage_api_key,
            base_url=settings.alpha_vantage_base_url,
            timeout=settings.finance_data_timeout,
            quote_entitlement=settings.alpha_vantage_quote_entitlement,
        )
    if selected in {"memory", "in_memory", "test"}:
        return InMemoryFinanceDataProvider()
    raise FinanceDataValidationError(
        f"Unsupported finance data provider: {selected or '<empty>'}."
    )
