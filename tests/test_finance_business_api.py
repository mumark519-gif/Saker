from test_finance_api import _auth


def test_cash_flow_forecast_api(client):
    _, headers = _auth(client)
    response = client.post("/api/v1/finance/cash-flow/forecast", headers=headers, json={
        "opening_cash": 100000,
        "periods": [{"period": "Jan", "revenue": 50000, "cost_of_goods_sold": 15000,
                     "operating_expenses": 20000, "capital_expenditures": 5000}],
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["analysis_type"] == "cash_flow_forecast"
    assert body["outputs"]["summary"]["ending_cash"] == 110000
    assert body["calculation_trace"]


def test_budget_analysis_api(client):
    _, headers = _auth(client)
    response = client.post("/api/v1/finance/budget/analyze", headers=headers, json={"categories": [
        {"name": "Sales", "category_type": "revenue", "budget": 100, "actual": 120},
        {"name": "Payroll", "category_type": "expense", "budget": 50, "actual": 55},
    ]})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["analysis_type"] == "budget_variance"
    assert body["outputs"]["categories"][0]["status"] == "favorable"
    assert body["formulas"]


def test_unit_economics_api(client):
    _, headers = _auth(client)
    response = client.post("/api/v1/finance/business/unit-economics", headers=headers, json={
        "selling_price_per_unit": 100,
        "variable_cost_per_unit": 40,
        "fixed_costs": 3000,
        "expected_units": 100,
        "customer_acquisition_cost": 30,
        "customer_lifetime_units": 3,
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["analysis_type"] == "unit_economics"
    assert body["outputs"]["break_even"]["break_even_units_exact"] == 50
    assert body["outputs"]["customer_economics"]["ltv_to_cac"] == 6
    assert body["calculation_trace"]


def test_finance_business_apis_require_auth(client):
    assert client.post("/api/v1/finance/cash-flow/forecast", json={}).status_code == 401
    assert client.post("/api/v1/finance/budget/analyze", json={}).status_code == 401
    assert client.post("/api/v1/finance/business/unit-economics", json={}).status_code == 401
