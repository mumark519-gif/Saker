import pytest
from test_finance_api import _auth


def test_real_estate_underwriting_api(client):
    _, headers = _auth(client)
    response = client.post("/api/v1/finance/real-estate/analyze", headers=headers, json={
        "purchase_price": 300000, "monthly_rent": 3000, "vacancy_rate": 0.05,
        "annual_operating_expenses": 10000, "annual_capex_reserve": 2000,
        "loan_amount": 240000, "annual_interest_rate": 0.06, "loan_term_years": 30,
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["analysis_type"] == "income_property_underwriting"
    assert body["outputs"]["net_operating_income"] == pytest.approx(24200)
    assert body["outputs"]["cap_rate"] == pytest.approx(24200 / 300000)
    assert body["calculation_trace"] and body["formulas"]


def test_real_estate_underwriting_validates_leverage_and_auth(client):
    assert client.post("/api/v1/finance/real-estate/analyze", json={}).status_code == 401
    _, headers = _auth(client)
    response = client.post("/api/v1/finance/real-estate/analyze", headers=headers, json={
        "purchase_price": 100000, "monthly_rent": 1000, "annual_operating_expenses": 1000,
        "loan_amount": 110000,
    })
    assert response.status_code == 422
