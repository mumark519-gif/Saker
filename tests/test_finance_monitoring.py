from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy.orm import Session

from app.finance.data import (
    AssetType,
    CommoditySeries,
    ExchangeRate,
    FinanceDataAuthenticationError,
    FinanceDataValidationError,
    InMemoryFinanceDataProvider,
    MarketQuote,
    SourceCitation,
    TimeSeriesPoint,
)
from app.finance.instruments import normalize_instrument
from app.finance.monitoring import (
    StaleFinanceObservation,
    condition_matches,
    evaluate_alert,
    evaluate_due_alerts,
    observe_alert_value,
    require_fresh_observation,
)
from app.models import FinanceAlert, FinanceAlertEvent
from scripts.scheduler import run_scheduler_cycle


def _citation(dataset: str, key: str) -> SourceCitation:
    return SourceCitation(
        citation_id=f"{dataset}-{key}",
        provider="memory",
        dataset=dataset,
        title=f"{dataset} fixture",
        url=f"memory://{dataset}/{key}",
        retrieved_at="2026-09-04T00:00:00Z",
        as_of="2026-09-03",
        parameters={"key": key},
    )


def _provider() -> InMemoryFinanceDataProvider:
    return InMemoryFinanceDataProvider(
        quotes={
            (AssetType.STOCK, "NVDA"): MarketQuote(
                symbol="NVDA",
                asset_type=AssetType.STOCK,
                price=175.0,
                currency="USD",
                open=170.0,
                high=176.0,
                low=169.0,
                previous_close=171.0,
                change=4.0,
                change_percent=0.0234,
                volume=1000,
                market_time="2026-09-03",
                price_type="fixture",
                citations=(_citation("GLOBAL_QUOTE", "NVDA"),),
            ),
        },
        fx_rates={
            ("EUR", "USD"): ExchangeRate(
                base_currency="EUR",
                quote_currency="USD",
                asset_type=AssetType.FX,
                rate=1.11,
                bid=1.109,
                ask=1.111,
                refreshed_at="2026-09-03T20:00:00Z",
                timezone="UTC",
                citations=(_citation("CURRENCY_EXCHANGE_RATE", "EURUSD"),),
            ),
        },
        crypto_rates={
            ("BTC", "USD"): ExchangeRate(
                base_currency="BTC",
                quote_currency="USD",
                asset_type=AssetType.CRYPTO,
                rate=110000.0,
                bid=None,
                ask=None,
                refreshed_at="2026-09-03T20:00:00Z",
                timezone="UTC",
                citations=(_citation("CURRENCY_EXCHANGE_RATE", "BTCUSD"),),
            ),
        },
        commodity_series={
            ("WTI", "daily"): CommoditySeries(
                symbol="WTI",
                name="West Texas Intermediate",
                interval="daily",
                unit="USD per barrel",
                points=(TimeSeriesPoint("2026-09-03", 70.5),),
                warnings=(),
                citations=(_citation("WTI", "daily"),),
            ),
        },
    )


def _alert(
    *,
    alert_id: str,
    symbol: str,
    asset_type: str,
    condition: str = "above",
    threshold: float = 100.0,
    quote_currency: str | None = None,
) -> FinanceAlert:
    now = datetime(2026, 9, 4, tzinfo=timezone.utc)
    return FinanceAlert(
        id=alert_id,
        username="finance-monitor-user",
        symbol=symbol,
        asset_type=asset_type,
        condition=condition,
        threshold=threshold,
        quote_currency=quote_currency,
        label="fixture",
        enabled=1,
        status="active",
        check_interval_minutes=15,
        next_check_at=now,
        created_at=now,
        updated_at=now,
    )


def test_observe_alert_supports_all_finance_asset_types():
    provider = _provider()

    assert observe_alert_value(
        _alert(alert_id="stock", symbol="NVDA", asset_type="stock"), provider
    )["value"] == 175.0
    assert observe_alert_value(
        _alert(alert_id="fx", symbol="EUR/USD", asset_type="fx"), provider
    )["value"] == 1.11
    assert observe_alert_value(
        _alert(alert_id="crypto", symbol="BTC", asset_type="crypto", quote_currency="USD"),
        provider,
    )["value"] == 110000.0
    assert observe_alert_value(
        _alert(alert_id="commodity", symbol="WTI", asset_type="commodity"), provider
    )["value"] == 70.5


def test_condition_matching_includes_exact_threshold():
    assert condition_matches(100.0, "above", 100.0)
    assert condition_matches(100.0, "below", 100.0)
    assert not condition_matches(99.99, "above", 100.0)
    assert not condition_matches(100.01, "below", 100.0)


@pytest.mark.parametrize(("asset_type", "as_of", "price_type", "timezone_name", "fresh"), [
    ("stock", "2026-09-03", "end_of_day", None, True),
    ("stock", "2026-08-01", "end_of_day", None, False),
    ("etf", "2026-09-03", "end_of_day", None, True),
    ("fx", "2026-09-03T20:00:00Z", "exchange_rate", "UTC", True),
    ("fx", "2026-08-30T20:00:00Z", "exchange_rate", "UTC", False),
    ("crypto", "2026-09-03T20:00:00Z", "exchange_rate", "UTC", True),
    ("crypto", "2026-09-02T00:00:00Z", "exchange_rate", "UTC", False),
    ("commodity", "2026-08-01", "monthly_series", None, True),
    ("commodity", "2026-07-01", "monthly_series", None, False),
    ("commodity", "2026-09-03", "daily_series", None, True),
    ("commodity", "2026-08-01", "daily_series", None, False),
    ("stock", "not-a-date", "end_of_day", None, False),
    ("stock", None, "end_of_day", None, False),
    ("fx", "2026-09-03T20:00:00", "exchange_rate", "America/New_York", False),
    ("stock", "2026-10-01", "end_of_day", None, False),
])
def test_alert_freshness_policy(asset_type, as_of, price_type, timezone_name, fresh):
    observation = {"as_of": as_of, "price_type": price_type, "timezone": timezone_name}
    now = datetime(2026, 9, 4, 12, 0, tzinfo=timezone.utc)
    if fresh:
        require_fresh_observation(observation, asset_type, now)
    else:
        with pytest.raises(StaleFinanceObservation):
            require_fresh_observation(observation, asset_type, now)


def test_stale_market_data_never_triggers_alert(db_session):
    alert = _alert(alert_id="stale-alert", symbol="NVDA", asset_type="stock", threshold=174)
    db_session.add(alert)
    db_session.commit()
    result = evaluate_alert(
        db_session, alert, provider=_provider(),
        now=datetime(2026, 9, 24, 12, tzinfo=timezone.utc),
    )
    assert result["matched"] is False
    assert result["error_code"] == "finance_data_stale"
    assert result["alert"]["status"] == "error"
    assert result["alert"]["enabled"] is True
    assert result["event"]["type"] == "error"
    assert result["event"]["source"]["as_of"] == "2026-09-03T00:00:00+00:00"
    assert result["alert"]["next_check_at"] is not None


def test_scheduler_records_stale_alert_without_false_trigger(db_session, monkeypatch):
    alert = _alert(alert_id="scheduled-stale", symbol="NVDA", asset_type="stock", threshold=174)
    db_session.add(alert)
    db_session.commit()
    monkeypatch.setattr("app.finance.monitoring.create_finance_data_provider", _provider)
    results = run_scheduler_cycle(db_session, now=datetime(2026, 9, 24, 12, tzinfo=timezone.utc))
    assert len(results) == 1
    assert results[0]["error_code"] == "finance_data_stale"
    assert results[0]["alert"]["enabled"] is True
    assert db_session.query(FinanceAlertEvent).filter_by(alert_id=alert.id).count() == 1
    assert run_scheduler_cycle(db_session, now=datetime(2026, 9, 24, 12, tzinfo=timezone.utc)) == []


def test_evaluate_alert_persists_trigger_and_source(db_session):
    alert = _alert(
        alert_id="trigger-alert",
        symbol="NVDA",
        asset_type="stock",
        threshold=174.0,
    )
    db_session.add(alert)
    db_session.commit()

    result = evaluate_alert(
        db_session,
        alert,
        provider=_provider(),
        now=datetime(2026, 9, 4, 12, 0, tzinfo=timezone.utc),
    )

    assert result["matched"] is True
    assert result["alert"]["status"] == "triggered"
    assert result["alert"]["enabled"] is False
    assert result["event"]["source"]["citations"][0]["citation_id"] == "GLOBAL_QUOTE-NVDA"
    events = db_session.query(FinanceAlertEvent).filter_by(alert_id=alert.id).all()
    assert len(events) == 1
    assert events[0].event_type == "triggered"


def test_due_alert_evaluation_recovers_per_instrument(db_session):
    valid = _alert(
        alert_id="valid-alert",
        symbol="NVDA",
        asset_type="stock",
        condition="below",
        threshold=160.0,
    )
    missing = _alert(
        alert_id="missing-alert",
        symbol="MISSING",
        asset_type="stock",
        threshold=200.0,
    )
    db_session.add_all([valid, missing])
    db_session.commit()

    results = evaluate_due_alerts(
        db_session,
        username="finance-monitor-user",
        provider=_provider(),
        now=datetime(2026, 9, 4, 12, 0, tzinfo=timezone.utc),
    )

    assert len(results) == 2
    statuses = {
        row.id: row.status
        for row in db_session.query(FinanceAlert).filter(
            FinanceAlert.id.in_((valid.id, missing.id))
        )
    }
    assert statuses == {"valid-alert": "active", "missing-alert": "error"}
    assert {item["event"]["type"] for item in results} == {"checked", "error"}


@pytest.mark.parametrize("symbol,asset,quote,expected", [
    (" eurusd ", "fx", "USD", ("EUR/USD", "USD")),
    ("EUR", "fx", "USD", ("EUR/USD", "USD")),
    ("btc/usd", "crypto", None, ("BTC/USD", "USD")),
    ("BTCUSD", "crypto", "USD", ("BTC/USD", "USD")),
    ("BTC", "crypto", "USD", ("BTC/USD", "USD")),
    ("xau", "commodity", None, ("GOLD", None)),
    ("brk/b", "stock", None, ("BRK/B", None)),
    ("VOO", "etf", None, ("VOO", None)),
])
def test_canonical_instruments(symbol, asset, quote, expected):
    assert normalize_instrument(symbol, asset, quote) == expected


@pytest.mark.parametrize("symbol,asset,quote", [
    ("NV DA", "stock", None), ("EUR/USD/JPY", "fx", None),
    ("EUR/USD", "fx", "JPY"), ("EUR", "fx", None),
    ("EUR/EUR", "fx", None), ("BTC", "crypto", None),
    ("BTC/USD", "crypto", "EUR"), ("OIL", "commodity", None),
    ("NVDA", "stock", "USD"), ("../NVDA", "stock", None),
])
def test_invalid_instruments(symbol, asset, quote):
    with pytest.raises(FinanceDataValidationError):
        normalize_instrument(symbol, asset, quote)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf"), True, None, "bad"])
def test_nonfinite_observations_never_match(bad):
    with pytest.raises(FinanceDataValidationError):
        condition_matches(bad, "above", 100)


def test_monthly_commodity_uses_available_frequency():
    provider = _provider()
    calls = []

    def commodity(symbol, *, interval, limit):
        calls.append((symbol, interval, limit))
        return CommoditySeries(symbol=symbol, name="Copper", interval=interval, unit="USD per tonne",
                               points=(TimeSeriesPoint("2026-08-01", 9500),), warnings=(), citations=())

    provider.get_commodity_series = commodity
    observation = observe_alert_value(_alert(alert_id="copper", symbol="COPPER", asset_type="commodity"), provider)
    assert calls == [("COPPER", "monthly", 1)]
    assert observation["price_type"] == "monthly_series"


def test_no_due_alerts_never_constructs_provider(db_session):
    def unexpected():
        pytest.fail("provider should not be initialized")
    assert evaluate_due_alerts(db_session, provider_factory=unexpected) == []


def test_provider_config_errors_are_durable_and_redacted(db_session):
    alert = _alert(alert_id="config", symbol="NVDA", asset_type="stock")
    db_session.add(alert)
    db_session.commit()
    def unavailable():
        raise FinanceDataAuthenticationError("https://provider.invalid?apikey=PRIVATE-KEY")
    result = evaluate_alert(db_session, alert, provider_factory=unavailable)
    assert result["alert"]["status"] == "error"
    assert result["alert"]["enabled"]
    assert result["event"]["type"] == "error"
    assert "PRIVATE-KEY" not in str(result)
    assert result["alert"]["next_check_at"].tzinfo is timezone.utc
    assert db_session.query(FinanceAlertEvent).count() == 1


@pytest.mark.parametrize("mutation", ["pause", "delete", "threshold", "competing_check"])
def test_changed_alert_wins_over_inflight_observation(db_session, mutation):
    alert = _alert(alert_id="concurrent", symbol="NVDA", asset_type="stock")
    db_session.add(alert)
    db_session.commit()
    provider = _provider()
    original = provider.get_quote

    def racing_quote(symbol, *, asset_type):
        with Session(db_session.bind) as other:
            concurrent = other.get(FinanceAlert, "concurrent")
            if mutation == "competing_check":
                assert evaluate_alert(other, concurrent, provider=_provider(),
                                      now=datetime(2026, 9, 4, 12, tzinfo=timezone.utc))["matched"]
            elif mutation == "delete":
                other.delete(concurrent)
                other.commit()
            else:
                if mutation == "pause":
                    concurrent.enabled, concurrent.status = 0, "paused"
                else:
                    concurrent.threshold = 1000
                other.commit()
        return original(symbol, asset_type=asset_type)

    provider.get_quote = racing_quote
    result = evaluate_alert(db_session, alert, provider=provider,
                            now=datetime(2026, 9, 4, 12, tzinfo=timezone.utc))
    assert result["skipped"] is True
    assert result["reason"] == "changed"
    assert db_session.query(FinanceAlertEvent).count() == (1 if mutation == "competing_check" else 0)
    if mutation == "pause":
        assert result["alert"]["status"] == "paused"
    elif mutation == "threshold":
        assert result["alert"]["threshold"] == 1000
    elif mutation == "delete":
        assert result["alert"] is None
