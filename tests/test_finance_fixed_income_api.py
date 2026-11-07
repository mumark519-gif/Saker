import pytest
from test_finance_api import _auth


def test_fixed_rate_bond_api_prices_par_bond_and_reports_risk(client):
    _, headers = _auth(client)
    response = client.post("/api/v1/finance/fixed-income/bond/analyze", headers=headers, json={
        "face_value": 1000, "annual_coupon_rate": 0.06, "years_to_maturity": 10,
        "annual_yield": 0.06, "payments_per_year": 2,
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["analysis_type"] == "fixed_rate_bond"
    assert body["outputs"]["price"] == pytest.approx(1000)
    assert body["outputs"]["classification"] == "par"
    assert body["outputs"]["modified_duration_years"] > 0
    assert len(body["outputs"]["cash_flows"]) == 20
    assert body["calculation_trace"] and body["formulas"]


def test_fixed_rate_bond_api_validates_frequency_and_auth(client):
    assert client.post("/api/v1/finance/fixed-income/bond/analyze", json={}).status_code == 401
    _, headers = _auth(client)
    response = client.post("/api/v1/finance/fixed-income/bond/analyze", headers=headers, json={
        "face_value": 1000, "annual_coupon_rate": 0.05, "years_to_maturity": 3,
        "annual_yield": 0.06, "payments_per_year": 3,
    })
    assert response.status_code == 422
