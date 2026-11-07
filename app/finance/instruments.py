"""Shared canonical instrument identifiers for monitoring and its API."""

from __future__ import annotations

import re

from app.finance.data import AssetType, FinanceDataValidationError

_SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9.^=_/\-]{0,31}")
MONTHLY_COMMODITIES = frozenset({
    "COPPER", "ALUMINUM", "WHEAT", "CORN", "COTTON", "SUGAR", "COFFEE", "ALL_COMMODITIES",
})
COMMODITIES = MONTHLY_COMMODITIES | {"WTI", "BRENT", "NATURAL_GAS", "GOLD", "SILVER"}


def normalize_alert_symbol(symbol: str) -> str:
    value = str(symbol or "").strip().upper()
    if not _SYMBOL.fullmatch(value):
        raise FinanceDataValidationError("Instrument symbol is invalid; do not include spaces.")
    return value


def currency_pair(symbol: str, asset_type: AssetType, quote_currency: str | None = None) -> tuple[str, str]:
    value = normalize_alert_symbol(symbol)
    requested_quote = quote_currency.strip().upper() if quote_currency is not None else None
    if requested_quote is not None and not re.fullmatch(r"[A-Z]{3}", requested_quote):
        raise FinanceDataValidationError("Quote currency must be a three-letter currency code.")
    if "/" in value:
        parts = value.split("/")
        if len(parts) != 2:
            raise FinanceDataValidationError("Use a single BASE/QUOTE currency pair.")
        base, quote = parts
    elif asset_type == AssetType.FX and re.fullmatch(r"[A-Z]{6}", value):
        base, quote = value[:3], value[3:]
    elif requested_quote:
        # Crypto concatenations are ambiguous; accept the explicit quote suffix
        # only when a separate base remains (BTC + USD, not USD itself).
        base = value[:-3] if asset_type == AssetType.CRYPTO and value.endswith(requested_quote) and len(value) > 4 else value
        quote = requested_quote
    else:
        raise FinanceDataValidationError("FX and crypto require BASE/QUOTE or an explicit quote currency.")
    base_pattern = r"[A-Z]{3}" if asset_type == AssetType.FX else r"[A-Z0-9]{2,20}"
    if not re.fullmatch(base_pattern, base) or not re.fullmatch(r"[A-Z]{3}", quote) or base == quote:
        raise FinanceDataValidationError("Invalid currency pair.")
    if requested_quote and quote != requested_quote:
        raise FinanceDataValidationError("Quote currency conflicts with the instrument pair.")
    return base, quote


def normalize_instrument(symbol: str, asset_type: AssetType | str, quote_currency: str | None = None) -> tuple[str, str | None]:
    asset = AssetType(asset_type)
    value = normalize_alert_symbol(symbol)
    if asset in {AssetType.FX, AssetType.CRYPTO}:
        base, quote = currency_pair(value, asset, quote_currency)
        return f"{base}/{quote}", quote
    if quote_currency is not None:
        raise FinanceDataValidationError("Quote currency is only supported for FX and crypto alerts.")
    if asset == AssetType.COMMODITY:
        value = {"XAU": "GOLD", "XAG": "SILVER"}.get(value, value)
        if value not in COMMODITIES:
            raise FinanceDataValidationError(f"Unsupported commodity. Supported values: {', '.join(sorted(COMMODITIES))}.")
    elif not re.fullmatch(r"[A-Z0-9^][A-Z0-9.^=\-]*(?:/[A-Z0-9]+)?", value):
        raise FinanceDataValidationError("Invalid stock or ETF ticker.")
    return value, None
