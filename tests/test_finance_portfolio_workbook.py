from io import BytesIO

from openpyxl import load_workbook
from test_finance_api import _auth
from test_finance_market_portfolio import _provider

from app.finance.portfolio import analyze_portfolio
from app.finance.portfolio_market import analyze_market_portfolio
from app.finance.portfolio_workbook import create_portfolio_workbook


def test_market_portfolio_workbook_links_prices_weights_returns_and_scenarios():
    result = analyze_market_portfolio(
        _provider(),
        holdings=[{"symbol": "AAA", "weight": 0.6}, {"symbol": "BBB", "weight": 0.4}],
        weeks=10,
        scenarios=[{"name": "Selloff", "shocks": {"AAA": -0.2, "BBB": -0.3}}],
    )
    workbook = load_workbook(BytesIO(create_portfolio_workbook(result)))
    assert workbook.sheetnames == ["Summary", "Holdings", "Returns", "Prices", "Scenarios", "Sources"]
    assert workbook["Prices"]["B6"].value == result["market_data"]["adjusted_closes"]["AAA"][0]
    assert "Prices!B7/Prices!B6" in workbook["Returns"]["B6"].value
    assert workbook["Returns"]["B3"].value == "=Holdings!C8"
    assert "SUMPRODUCT" in workbook["Returns"]["D6"].value
    assert workbook["Summary"]["B6"].value.startswith("=Returns!E")
    assert workbook["Summary"]["B21"].value == "=Scenarios!C8"
    assert workbook["Scenarios"]["C6"].value == -0.2
    assert workbook["Sources"]["B5"].value


def test_manual_portfolio_workbook_has_editable_returns_and_no_vendor_prices():
    result = analyze_portfolio(holdings=[
        {"name": "Asset A", "weight": 1, "returns": [0.01, -0.02, 0.03]},
    ], periods_per_year=12)
    workbook = load_workbook(BytesIO(create_portfolio_workbook(result)))
    assert workbook.sheetnames == ["Summary", "Holdings", "Returns"]
    assert workbook["Returns"]["B6"].value == 0.01
    assert workbook["Holdings"]["B8"].value == 1
    assert "IF(B5>1,STDEV.S" in workbook["Summary"]["B8"].value


def test_portfolio_workbook_download_is_owner_scoped_and_reopens_from_library(client):
    _, headers = _auth(client)
    payload = {"holdings": [{"name": "Asset A", "weight": 1, "returns": [0.01, -0.02, 0.03]}],
               "periods_per_year": 12}
    calculated = client.post("/api/v1/finance/portfolio/analyze", headers=headers, json=payload)
    assert calculated.status_code == 200, calculated.text
    saved = client.post("/api/v1/finance/calculations", headers=headers, json={
        "analysis_type": "portfolio_analysis", "inputs": calculated.json()["inputs"],
    })
    assert saved.status_code == 201, saved.text
    artifact = saved.json()["workbook_artifact"]
    downloaded = client.get(artifact["download"], headers=headers)
    assert downloaded.status_code == 200, downloaded.text[:200]
    assert downloaded.content.startswith(b"PK")
    library = client.get("/api/v1/finance/calculations", headers=headers).json()["calculations"]
    assert library[0]["workbook_artifact"]["download"] == artifact["download"]
    _, other_headers = _auth(client)
    assert client.get(artifact["download"], headers=other_headers).status_code == 404
