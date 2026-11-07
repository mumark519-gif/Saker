from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.finance.data import (
    AssetType,
    FinanceDataAuthenticationError,
    InMemoryFinanceDataProvider,
    MarketQuote,
    SourceCitation,
)


def test_watchlist_names_and_instruments_are_validated(client):
    _, headers = _auth(client)
    assert client.post("/finance/watchlists", headers=headers, json={"name": "   "}).status_code == 422
    created = client.post("/finance/watchlists", headers=headers, json={"name": "  Valid  "})
    assert created.json()["name"] == "Valid"
    list_id = created.json()["id"]
    assert client.patch(f"/finance/watchlists/{list_id}", headers=headers, json={"name": " "}).status_code == 422
    for symbol, asset in [("EUR/USD/JPY", "fx"), ("NV DA", "stock"), ("OIL", "commodity")]:
        assert client.post(f"/finance/watchlists/{list_id}/items", headers=headers,
                           json={"symbol": symbol, "asset_type": asset}).status_code == 422
    for symbol, expected in [("eurusd", 201), ("EUR/USD", 409)]:
        assert client.post(f"/finance/watchlists/{list_id}/items", headers=headers,
                           json={"symbol": symbol, "asset_type": "fx"}).status_code == expected


@pytest.mark.parametrize("updates", [
    {"threshold": True}, {"threshold": -1}, {"threshold": "NaN"},
    {"symbol": "NV DA"}, {"quote_currency": "USD"},
    {"symbol": "EUR/USD/JPY", "asset_type": "fx"},
    {"symbol": "EUR/USD", "asset_type": "fx", "quote_currency": "JPY"},
])
def test_invalid_alert_requests_are_rejected(client, updates):
    _, headers = _auth(client)
    body = {"symbol": "NVDA", "condition": "above", "threshold": 170, **updates}
    assert client.post("/finance/alerts", headers=headers, json=body).status_code == 422


def test_manual_provider_error_is_recorded_without_secrets(client, monkeypatch):
    _, headers = _auth(client)
    def missing_provider():
        raise FinanceDataAuthenticationError("apikey=PRIVATE-KEY")
    monkeypatch.setattr("app.api.finance_watchlists.create_finance_data_provider", missing_provider)
    created = client.post("/finance/alerts", headers=headers,
                          json={"symbol": "NVDA", "condition": "above", "threshold": 170})
    alert_id = created.json()["id"]
    response = client.post(f"/finance/alerts/{alert_id}/evaluate", headers=headers)
    assert response.status_code == 503
    assert "PRIVATE-KEY" not in response.text
    detail = client.get(f"/finance/alerts/{alert_id}", headers=headers).json()
    assert detail["status"] == "error"
    assert len(detail["events"]) == 1
    assert "PRIVATE-KEY" not in str(detail)
    assert detail["last_checked_at"].endswith(("Z", "+00:00"))


def _auth(client):
    suffix = uuid4().hex[:8]
    username = f"finance-watch-{suffix}"
    response = client.post(
        "/register",
        json={
            "username": username,
            "password": "testpassword",
            "email": f"{suffix}@example.com",
        },
    )
    assert response.status_code in {200, 201}
    login = client.post(
        "/login", data={"username": username, "password": "testpassword"}
    )
    assert login.status_code == 200
    return username, {"Authorization": f"Bearer {login.json()['access_token']}"}


def _provider() -> InMemoryFinanceDataProvider:
    current_day = datetime.now(timezone.utc).date().isoformat()
    citation = SourceCitation(
        citation_id="quote-nvda",
        provider="memory",
        dataset="GLOBAL_QUOTE",
        title="Quote fixture",
        url="memory://quote/NVDA",
        retrieved_at="2026-09-04T00:00:00Z",
        as_of=current_day,
        parameters={"symbol": "NVDA"},
    )
    quote = MarketQuote(
        symbol="NVDA",
        asset_type=AssetType.STOCK,
        price=175.0,
        currency="USD",
        open=None,
        high=None,
        low=None,
        previous_close=None,
        change=None,
        change_percent=None,
        volume=None,
        market_time=current_day,
        price_type="fixture",
        citations=(citation,),
    )
    return InMemoryFinanceDataProvider(quotes={(AssetType.STOCK, "NVDA"): quote})


def test_manual_alert_rejects_stale_quote_and_keeps_rule_armed(client, monkeypatch):
    _, headers = _auth(client)
    fresh_quote = _provider().get_quote("NVDA")
    stale = InMemoryFinanceDataProvider(quotes={
        (AssetType.STOCK, "NVDA"): replace(fresh_quote, market_time="2020-01-01"),
    })
    monkeypatch.setattr("app.api.finance_watchlists.create_finance_data_provider", lambda: stale)
    created = client.post("/finance/alerts", headers=headers, json={
        "symbol": "NVDA", "asset_type": "stock", "condition": "above", "threshold": 170,
    })
    assert created.status_code == 201
    alert_id = created.json()["id"]
    checked = client.post(f"/finance/alerts/{alert_id}/evaluate", headers=headers)
    assert checked.status_code == 503
    assert checked.json()["detail"]["code"] == "finance_data_stale"
    detail = client.get(f"/finance/alerts/{alert_id}", headers=headers).json()
    assert detail["enabled"] is True and detail["status"] == "error"
    assert detail["last_value"] is None
    assert [event["type"] for event in detail["events"]] == ["error"]


def test_watchlist_and_alert_lifecycle_is_durable_and_user_scoped(client, monkeypatch):
    monkeypatch.setattr(
        "app.api.finance_watchlists.create_finance_data_provider", _provider
    )
    _, headers = _auth(client)

    created = client.post(
        "/api/v1/finance/watchlists",
        headers=headers,
        json={"name": "Core holdings", "description": "Primary ideas"},
    )
    assert created.status_code == 201
    watchlist_id = created.json()["id"]

    item = client.post(
        f"/api/v1/finance/watchlists/{watchlist_id}/items",
        headers=headers,
        json={"symbol": "nvda", "asset_type": "stock", "notes": "AI leader"},
    )
    assert item.status_code == 201
    assert item.json()["symbol"] == "NVDA"
    duplicate = client.post(
        f"/api/v1/finance/watchlists/{watchlist_id}/items",
        headers=headers,
        json={"symbol": "NVDA", "asset_type": "stock"},
    )
    assert duplicate.status_code == 409

    created_alert = client.post(
        "/api/v1/finance/alerts",
        headers=headers,
        json={
            "watchlist_id": watchlist_id,
            "symbol": "NVDA",
            "asset_type": "stock",
            "condition": "above",
            "threshold": 170,
            "check_interval_minutes": 5,
        },
    )
    assert created_alert.status_code == 201
    alert_id = created_alert.json()["id"]

    detail = client.get(
        f"/api/v1/finance/watchlists/{watchlist_id}", headers=headers
    )
    assert detail.status_code == 200
    assert detail.json()["item_count"] == 1
    assert detail.json()["alert_count"] == 1

    evaluated = client.post(
        f"/api/v1/finance/alerts/{alert_id}/evaluate", headers=headers
    )
    assert evaluated.status_code == 200
    assert evaluated.json()["matched"] is True
    assert evaluated.json()["alert"]["status"] == "triggered"
    assert evaluated.json()["observation"]["citations"][0]["citation_id"] == "quote-nvda"

    alert_detail = client.get(
        f"/api/v1/finance/alerts/{alert_id}", headers=headers
    )
    assert alert_detail.status_code == 200
    assert alert_detail.json()["events"][0]["type"] == "triggered"

    _, other_headers = _auth(client)
    assert (
        client.get(
            f"/api/v1/finance/watchlists/{watchlist_id}", headers=other_headers
        ).status_code
        == 404
    )
    assert (
        client.get(f"/api/v1/finance/alerts/{alert_id}", headers=other_headers).status_code
        == 404
    )

    deleted = client.delete(
        f"/api/v1/finance/watchlists/{watchlist_id}", headers=headers
    )
    assert deleted.status_code == 200
    detached = client.get(f"/api/v1/finance/alerts/{alert_id}", headers=headers)
    assert detached.status_code == 200
    assert detached.json()["watchlist_id"] is None


def test_watchlist_and_alert_endpoints_require_authentication(client):
    assert client.get("/api/v1/finance/watchlists").status_code == 401
    assert client.get("/api/v1/finance/alerts").status_code == 401
