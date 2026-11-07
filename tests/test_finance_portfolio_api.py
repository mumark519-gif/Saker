from test_finance_api import _auth


def test_portfolio_analysis_api_returns_auditable_risk_metrics(client):
    _, headers = _auth(client)
    response = client.post("/api/v1/finance/portfolio/analyze", headers=headers, json={
        "holdings": [
            {"name": "NVDA", "weight": 0.6, "returns": [0.02, -0.01, 0.03, -0.02]},
            {"name": "AMD", "weight": 0.4, "returns": [0.01, -0.02, 0.04, -0.01]},
        ],
        "periods_per_year": 252,
        "confidence_level": 0.95,
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["analysis_type"] == "portfolio_analysis"
    assert body["outputs"]["observation_count"] == 4
    assert body["calculation_trace"]
    assert body["formulas"]


def test_portfolio_analysis_api_requires_auth_and_aligned_history(client):
    assert client.post("/api/v1/finance/portfolio/analyze", json={"holdings": []}).status_code == 401
    _, headers = _auth(client)
    response = client.post("/api/v1/finance/portfolio/analyze", headers=headers, json={"holdings": [
        {"name": "A", "weight": 0.5, "returns": [0.01, 0.02]},
        {"name": "B", "weight": 0.5, "returns": [0.01]},
    ]})
    assert response.status_code == 422
