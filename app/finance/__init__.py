"""Stable public entry points for Falcon's deterministic finance engines."""

from app.finance.audit import CALCULATION_CONTRACT_VERSION
from app.finance.business import analyze_budget, analyze_unit_economics, forecast_cash_flow
from app.finance.portfolio import analyze_portfolio
from app.finance.valuation import (
    calculate_trading_multiples,
    comparable_company_valuation,
    discounted_cash_flow,
)

__all__ = [
    "CALCULATION_CONTRACT_VERSION",
    "analyze_budget",
    "analyze_portfolio",
    "analyze_unit_economics",
    "calculate_trading_multiples",
    "comparable_company_valuation",
    "discounted_cash_flow",
    "forecast_cash_flow",
]
