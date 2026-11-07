"""Durable watchlist alert evaluation for Falcon Finance."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.finance.data import (
    AssetType,
    FinanceDataAuthenticationError,
    FinanceDataNotFoundError,
    FinanceDataProvider,
    FinanceDataRateLimitError,
    FinanceDataUnavailableError,
    FinanceDataValidationError,
    create_finance_data_provider,
)
from app.finance.instruments import MONTHLY_COMMODITIES, currency_pair, normalize_instrument
from app.models import FinanceAlert, FinanceAlertEvent

SUPPORTED_CONDITIONS = frozenset({"above", "below"})
MAX_OBSERVATION_AGE = {
    AssetType.STOCK: timedelta(days=7),
    AssetType.ETF: timedelta(days=7),
    AssetType.FX: timedelta(days=4),
    AssetType.CRYPTO: timedelta(days=1),
}


class StaleFinanceObservation(FinanceDataUnavailableError):
    """A sourced observation is too old or undated to trigger an alert."""

    def __init__(self, message: str, *, as_of: datetime | None = None) -> None:
        super().__init__(message)
        # Only parsed, canonical timestamps may enter the durable error event.
        self.as_of = as_of.astimezone(timezone.utc).isoformat() if as_of else None


def observe_alert_value(
    alert: FinanceAlert,
    provider: FinanceDataProvider,
) -> dict[str, Any]:
    """Fetch one normalized, source-linked value for an alert."""

    try:
        asset_type = AssetType(str(alert.asset_type).strip().lower())
    except ValueError as exc:
        raise FinanceDataValidationError("Alert asset type is invalid.") from exc

    symbol, quote_currency = normalize_instrument(alert.symbol, asset_type, alert.quote_currency)
    if asset_type in {AssetType.STOCK, AssetType.ETF}:
        record = provider.get_quote(symbol, asset_type=asset_type)
        return {
            "value": record.price,
            "currency": record.currency,
            "as_of": record.market_time,
            "price_type": record.price_type,
            "citations": [item.to_dict() for item in record.citations],
        }

    if asset_type == AssetType.FX:
        base, quote = currency_pair(symbol, asset_type, quote_currency)
        record = provider.get_fx_rate(base, quote)
        return {
            "value": record.rate,
            "currency": quote,
            "as_of": record.refreshed_at,
            "timezone": record.timezone,
            "price_type": "exchange_rate",
            "citations": [item.to_dict() for item in record.citations],
        }

    if asset_type == AssetType.CRYPTO:
        base, quote = currency_pair(symbol, asset_type, quote_currency)
        record = provider.get_crypto_rate(base, quote)
        return {
            "value": record.rate,
            "currency": quote,
            "as_of": record.refreshed_at,
            "timezone": record.timezone,
            "price_type": "exchange_rate",
            "citations": [item.to_dict() for item in record.citations],
        }

    if asset_type == AssetType.COMMODITY:
        interval = "monthly" if symbol in MONTHLY_COMMODITIES else "daily"
        record = provider.get_commodity_series(symbol, interval=interval, limit=1)
        if not record.points:
            raise FinanceDataNotFoundError(
                f"No commodity observations were returned for {symbol}.",
                provider=provider.name,
            )
        point = record.points[-1]
        return {
            "value": point.value,
            "currency": record.unit,
            "as_of": point.date,
            "price_type": f"{record.interval}_series",
            "citations": [item.to_dict() for item in record.citations],
            "warnings": list(record.warnings),
        }

    raise FinanceDataValidationError(f"Unsupported alert asset type: {asset_type.value}.")


def condition_matches(value: float, condition: str, threshold: float) -> bool:
    """Evaluate a threshold condition without hidden rounding."""

    value = _finite_number(value)
    threshold = _finite_number(threshold)
    normalized = str(condition).strip().lower()
    if normalized == "above":
        return value >= threshold
    if normalized == "below":
        return value <= threshold
    raise FinanceDataValidationError("Alert condition must be 'above' or 'below'.")


def require_fresh_observation(
    observation: dict[str, Any], asset_type: str, now: datetime,
) -> None:
    """Reject stale/missing future-dated market data before threshold matching."""

    try:
        kind = AssetType(asset_type)
    except ValueError as exc:
        raise FinanceDataValidationError("Alert asset type is invalid.") from exc
    raw_as_of = observation.get("as_of")
    if not isinstance(raw_as_of, str) or not raw_as_of.strip():
        raise StaleFinanceObservation("Market observation has no usable as-of time.")
    try:
        as_of = datetime.fromisoformat(raw_as_of.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise StaleFinanceObservation("Market observation has an invalid as-of time.") from exc
    if as_of.tzinfo is None:
        if len(raw_as_of.strip()) == 10:
            as_of = as_of.replace(tzinfo=timezone.utc)
        elif observation.get("timezone") == "UTC":
            as_of = as_of.replace(tzinfo=timezone.utc)
        else:
            raise StaleFinanceObservation("Market observation time zone is unknown.")
    observed_at = now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now.astimezone(timezone.utc)
    age = observed_at - as_of.astimezone(timezone.utc)
    # Date-only vendor quotes have no intraday precision; a one-day tolerance
    # for future dates covers exchange-local dates without accepting arbitrary data.
    future_tolerance = timedelta(days=1) if len(raw_as_of.strip()) == 10 else timedelta(minutes=5)
    if age < -future_tolerance:
        raise StaleFinanceObservation("Market observation is future-dated.", as_of=as_of)
    maximum_age = (
        timedelta(days=45) if observation.get("price_type") == "monthly_series"
        else timedelta(days=10) if kind == AssetType.COMMODITY
        else MAX_OBSERVATION_AGE[kind]
    )
    if age > maximum_age:
        raise StaleFinanceObservation("Market observation is too old for alert evaluation.", as_of=as_of)


def evaluate_alert(
    db: Session,
    alert: FinanceAlert,
    *,
    provider: FinanceDataProvider | None = None,
    provider_factory: Callable[[], FinanceDataProvider] | None = None,
    now: datetime | None = None,
    due_only: bool = False,
) -> dict[str, Any]:
    """Persist one observation only if the alert has not changed during I/O.

    The conditional update and its event share a transaction. Concurrent
    evaluators may read the same quote, but only one can publish that alert
    version. Pausing, editing, deleting or rearming during a fetch invalidates
    its result. No row lock or database transaction is held over provider I/O.
    """

    observed_at = _utc_naive(now or datetime.now(timezone.utc))
    alert_id, username = alert.id, alert.username
    current = _current_alert(db, alert_id, username)
    if current is None:
        return _skipped(None, "deleted")
    if not current.enabled or current.status not in {"active", "error"}:
        return _skipped(current, "inactive")
    if due_only and current.next_check_at and _utc_naive(current.next_check_at) > observed_at:
        return _skipped(current, "not_due")
    snapshot = {column.name: getattr(current, column.name) for column in FinanceAlert.__table__.columns}
    # Copy data before ending the read transaction; ORM attributes expire on
    # commit and otherwise implicitly reopen a transaction during the fetch.
    captured = SimpleNamespace(**snapshot)
    db.commit()

    observation = None
    error = None
    value = None
    matched = False
    try:
        data_provider = provider if provider is not None else (provider_factory or create_finance_data_provider)()
        observation = observe_alert_value(captured, data_provider)
        require_fresh_observation(observation, captured.asset_type, observed_at)
        value = _finite_number(observation["value"])
        matched = condition_matches(value, captured.condition, captured.threshold)
        # Do not let non-finite provider metadata produce unreadable event JSON.
        json.dumps(observation, allow_nan=False)
    except Exception as exc:
        error = _safe_error(exc)
        if isinstance(exc, StaleFinanceObservation) and exc.as_of:
            error["as_of"] = exc.as_of
        observation = None
        value = None
        matched = False

    updates = {
        "last_checked_at": observed_at,
        "next_check_at": observed_at + timedelta(minutes=max(1, int(captured.check_interval_minutes or 15))),
        # Strict monotonicity also protects concurrent checks using a fixed test
        # clock or two observations in the same database timestamp tick.
        "updated_at": max(observed_at, _utc_naive(captured.updated_at or observed_at) + timedelta(microseconds=1)),
        "status": "error" if error else ("triggered" if matched else "active"),
    }
    if not error:
        updates["last_value"] = value
        if matched:
            updates.update(enabled=0, triggered_at=observed_at)

    compare = db.query(FinanceAlert).filter(
        *(getattr(FinanceAlert, key) == expected for key, expected in snapshot.items())
    )
    if compare.update(updates, synchronize_session=False) != 1:
        db.rollback()
        return _skipped(_current_alert(db, alert_id, username), "changed")

    direction = "at or above" if captured.condition == "above" else "at or below"
    message = error["message"] if error else (
        f"{captured.symbol} observed at {value:g}; threshold is {direction} {float(captured.threshold):g}."
    )
    event = FinanceAlertEvent(
        alert_id=alert_id,
        username=username,
        event_type="error" if error else ("triggered" if matched else "checked"),
        observed_value=value,
        threshold=captured.threshold,
        message=message,
        source_json=error if error else observation,
        created_at=observed_at,
    )
    db.add(event)
    db.commit()
    result = {
        "matched": matched,
        "event": serialize_alert_event(event),
        "alert": serialize_alert(_current_alert(db, alert_id, username)),
    }
    if error:
        result.update(error=error["message"], error_code=error["code"])
    else:
        result["observation"] = observation
    return result


def evaluate_due_alerts(
    db: Session,
    *,
    username: str | None = None,
    provider: FinanceDataProvider | None = None,
    provider_factory: Callable[[], FinanceDataProvider] | None = None,
    now: datetime | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Evaluate due alerts for the scheduler or a single authenticated user."""

    observed_at = _utc_naive(now or datetime.now(timezone.utc))
    query = db.query(FinanceAlert).filter(
        FinanceAlert.enabled == 1,
        FinanceAlert.status.in_(("active", "error")),
        or_(FinanceAlert.next_check_at.is_(None), FinanceAlert.next_check_at <= observed_at),
    )
    if username is not None:
        query = query.filter(FinanceAlert.username == username)
    alerts = query.order_by(FinanceAlert.created_at.asc()).limit(max(1, min(limit, 1000))).all()
    # Instantiate lazily, inside the same error boundary as quote retrieval.
    # A scheduler with no due finance alerts must not need a finance provider.
    cached_provider = provider
    factory_error = None

    def get_provider():
        nonlocal cached_provider, factory_error
        if factory_error is not None:
            raise factory_error
        if cached_provider is None:
            try:
                cached_provider = (provider_factory or create_finance_data_provider)()
            except Exception as exc:
                factory_error = exc
                raise
        return cached_provider

    results: list[dict[str, Any]] = []
    for alert in alerts:
        result = evaluate_alert(db, alert, provider_factory=get_provider, now=observed_at, due_only=True)
        if not result.get("skipped"):
            results.append(result)
    return results


def _current_alert(db: Session, alert_id: str, username: str) -> FinanceAlert | None:
    return db.query(FinanceAlert).filter_by(id=alert_id, username=username).populate_existing().first()


def _skipped(alert: FinanceAlert | None, reason: str) -> dict[str, Any]:
    return {
        "matched": False,
        "skipped": True,
        "reason": reason,
        "event": None,
        "alert": serialize_alert(alert) if alert is not None else None,
    }


def _finite_number(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise FinanceDataValidationError("Alert values and thresholds must be finite numbers.") from exc
    if isinstance(value, bool) or not math.isfinite(number):
        raise FinanceDataValidationError("Alert values and thresholds must be finite numbers.")
    return number


def _finite_or_none(value: Any) -> float | None:
    try:
        return _finite_number(value)
    except FinanceDataValidationError:
        return None


def _utc_naive(value: datetime) -> datetime:
    # Database columns are timezone-naive and hold UTC, on SQLite and Postgres.
    return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value


def _safe_error(error: Exception) -> dict[str, str]:
    # Error strings, provider names and URLs can contain credentials. Persist
    # only messages owned here, including for third-party domain exceptions.
    for kind, code, message in (
        (StaleFinanceObservation, "finance_data_stale", "Market observation is stale or undated; the alert was not triggered and will be retried."),
        (FinanceDataAuthenticationError, "finance_data_authentication_failed", "Market data authentication failed. Check the configured provider credentials."),
        (FinanceDataRateLimitError, "finance_data_rate_limited", "The market data provider rate limit was reached. This alert will be retried."),
        (FinanceDataNotFoundError, "finance_data_not_found", "No market observation is available for this instrument. This alert will be retried."),
        (FinanceDataValidationError, "invalid_finance_data_request", "The alert or market observation is invalid. Check the instrument, threshold and data provider configuration."),
        (FinanceDataUnavailableError, "finance_data_unavailable", "Market data is temporarily unavailable. This alert will be retried."),
    ):
        if isinstance(error, kind):
            return {"code": code, "message": message}
    return {"code": "finance_alert_evaluation_failed", "message": "Alert evaluation failed. This alert will be retried."}


def serialize_alert(alert: FinanceAlert) -> dict[str, Any]:
    return {
        "id": alert.id,
        "watchlist_id": alert.watchlist_id,
        "symbol": alert.symbol,
        "asset_type": alert.asset_type,
        "condition": alert.condition,
        "threshold": _finite_or_none(alert.threshold),
        "quote_currency": alert.quote_currency,
        "label": alert.label,
        "enabled": bool(alert.enabled),
        "status": alert.status,
        "check_interval_minutes": alert.check_interval_minutes,
        "last_value": _finite_or_none(alert.last_value),
        "last_checked_at": utc_timestamp(alert.last_checked_at),
        "next_check_at": utc_timestamp(alert.next_check_at),
        "triggered_at": utc_timestamp(alert.triggered_at),
        "created_at": utc_timestamp(alert.created_at),
        "updated_at": utc_timestamp(alert.updated_at),
    }


def serialize_alert_event(event: FinanceAlertEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "alert_id": event.alert_id,
        "type": event.event_type,
        "observed_value": _finite_or_none(event.observed_value),
        "threshold": _finite_or_none(event.threshold),
        "message": event.message,
        "source": event.source_json,
        "created_at": utc_timestamp(event.created_at),
    }


def utc_timestamp(value: datetime | None) -> datetime | None:
    """SQLite and Postgres persist naive UTC; API consumers need an offset."""
    return _utc_naive(value).replace(tzinfo=timezone.utc) if value is not None else None
