import json

import pytest
from test_finance_api import _auth

from app.finance.data.sec_edgar import company_facts, recent_filings


class _Response:
    closed = False

    def close(self):
        self.closed = True

    def iter_content(self, chunk_size):
        yield json.dumps(self.json()).encode()

    def raise_for_status(self):
        return None

    def json(self):
        fields = {
            "accessionNumber": ["0000320193-25-000079"], "filingDate": ["2025-08-01"],
            "reportDate": ["2025-06-28"], "acceptanceDateTime": ["2025-08-01T18:01:42.000Z"],
            "act": ["34"], "form": ["10-Q"], "fileNumber": ["001-36743"], "filmNumber": ["251177275"],
            "items": [""], "size": [1200], "isXBRL": [1], "isInlineXBRL": [1],
            "primaryDocument": ["aapl-20250628.htm"], "primaryDocDescription": ["10-Q"],
        }
        return {"name": "Apple Inc.", "tickers": ["AAPL"], "exchanges": ["Nasdaq"],
                "filings": {"recent": fields}}


def test_sec_edgar_normalizes_recent_filing_and_source(monkeypatch):
    seen = {}
    def fake_get(url, **kwargs):
        seen.update(url=url, **kwargs)
        return _Response()
    monkeypatch.setattr("app.finance.data.sec_edgar.requests.get", fake_get)
    result = recent_filings(cik="320193", user_agent="Falcon AI admin@example.com",
                            base_url="https://data.sec.gov", forms=("10-Q",), limit=10)
    assert result["cik"] == "0000320193"
    assert result["filings"][0]["form"] == "10-Q"
    assert result["filings"][0]["document_url"].startswith("https://www.sec.gov/Archives/edgar/data/320193/")
    assert seen["headers"]["User-Agent"] == "Falcon AI admin@example.com"
    assert "CIK0000320193.json" in seen["url"]


def test_sec_filings_api_requires_auth_and_returns_adapter_result(client, monkeypatch):
    assert client.get("/api/v1/finance/sec/companies/320193/filings").status_code == 401
    _, headers = _auth(client)
    monkeypatch.setattr("app.api.finance.recent_filings", lambda **kwargs: {"cik": "0000320193", "filings": [], "source": {"url": "https://data.sec.gov"}})
    response = client.get("/api/v1/finance/sec/companies/320193/filings?forms=10-K&limit=5", headers=headers)
    assert response.status_code == 200
    assert response.json()["cik"] == "0000320193"


@pytest.mark.parametrize("cik", ["evil320193", "0", "12345678901", "٣٢٠١٩٣"])
def test_invalid_cik_never_requests_network(cik, monkeypatch):
    def unexpected_request(*args, **kwargs):
        pytest.fail("Invalid CIK reached the network")
    monkeypatch.setattr("app.finance.data.sec_edgar.requests.get", unexpected_request)
    with pytest.raises(ValueError):
        recent_filings(cik=cik, user_agent="Falcon admin@example.com", base_url="https://data.sec.gov")


@pytest.mark.parametrize("malformation", ["missing_optional", "misaligned", "amendment", "unsafe_document"])
def test_sec_filing_structure_validation(monkeypatch, malformation):
    payload = _Response().json()
    recent = payload["filings"]["recent"]
    if malformation == "missing_optional":
        del recent["filmNumber"]
    elif malformation == "misaligned":
        recent["form"] = []
    elif malformation == "amendment":
        recent["form"] = ["10-Q/A"]
    else:
        recent["primaryDocument"] = ["../other.htm"]
    response = _Response()
    response.json = lambda: payload
    monkeypatch.setattr("app.finance.data.sec_edgar.requests.get", lambda *args, **kwargs: response)
    kwargs = dict(cik="320193", user_agent="Falcon admin@example.com", base_url="https://data.sec.gov")
    if malformation in ("misaligned", "unsafe_document"):
        with pytest.raises(RuntimeError):
            recent_filings(**kwargs)
    else:
        result = recent_filings(**kwargs, forms=("10-Q/A",) if malformation == "amendment" else ())
        assert len(result["filings"]) == 1
        assert result["source"]["retrieved_at"]


@pytest.mark.parametrize("failure", ["oversized", "invalid_json", "redirect", "read_error"])
def test_sec_transport_failures_close_response(monkeypatch, failure):
    import requests

    response = _Response()
    if failure == "oversized":
        monkeypatch.setattr("app.finance.data.sec_edgar.MAX_SUBMISSIONS_BYTES", 10)
    elif failure == "invalid_json":
        response.iter_content = lambda **kwargs: iter([b"invalid json"])
    elif failure == "redirect":
        response.status_code = 302
    else:
        def broken_stream(**kwargs):
            yield b"{"
            raise requests.ConnectionError("Disconnected")
        response.iter_content = broken_stream
    monkeypatch.setattr("app.finance.data.sec_edgar.requests.get", lambda *args, **kwargs: response)
    with pytest.raises(RuntimeError):
        recent_filings(cik="320193", user_agent="Falcon admin@example.com", base_url="https://data.sec.gov")
    assert response.closed


class _FactsResponse:
    status_code = 200

    def __init__(self, payload):
        self.payload = payload
        self.closed = False

    def iter_content(self, chunk_size):
        yield json.dumps(self.payload).encode("utf-8")

    def close(self):
        self.closed = True


def test_sec_company_facts_preserve_period_units_accession_and_source(monkeypatch):
    payload = {"entityName": "Example Inc.", "facts": {"us-gaap": {
        "NetIncomeLoss": {"label": "Net income", "units": {"USD": [
            {"val": 140, "start": "2025-01-01", "end": "2025-12-31", "filed": "2026-02-01",
             "form": "10-K", "accn": "0000320193-26-000001", "fy": 2025, "fp": "FY"},
            {"val": 120, "start": "2024-01-01", "end": "2024-12-31", "filed": "2025-02-01",
             "form": "10-K", "accn": "0000320193-25-000001"},
            {"val": 999, "end": "2025-12-31", "filed": "2026-02-01", "form": "8-K",
             "accn": "0000320193-26-000002"},
            {"val": 777, "start": "2025-01-01", "end": "2025-12-31", "filed": "2025-12-01",
             "form": "10-K", "accn": "0000320193-25-000003"},
        ]}}}}}
    response = _FactsResponse(payload)
    seen = {}
    def fake_get(url, **kwargs):
        seen.update(url=url, **kwargs)
        return response
    monkeypatch.setattr("app.finance.data.sec_edgar.requests.get", fake_get)
    result = company_facts(cik="320193", user_agent="Falcon admin@example.com",
                           base_url="https://data.sec.gov", concepts=("NetIncomeLoss",))
    rows = result["facts"][0]["observations"]
    assert [row["value"] for row in rows] == [140, 120]
    assert rows[0]["start"] == "2025-01-01" and rows[0]["unit"] == "USD"
    assert rows[0]["filing_url"].endswith("000032019326000001/")
    assert result["source"]["response_sha256"] and result["source"]["url"] == seen["url"]
    assert seen["allow_redirects"] is False and seen["stream"] is True
    assert response.closed


def test_sec_company_facts_api_requires_auth(client, monkeypatch):
    assert client.get("/api/v1/finance/sec/companies/320193/facts").status_code == 401
    _, headers = _auth(client)
    monkeypatch.setattr("app.api.finance.company_facts", lambda **kwargs: {"cik": "0000320193", "facts": []})
    response = client.get("/api/v1/finance/sec/companies/320193/facts", headers=headers)
    assert response.status_code == 200 and response.json()["cik"] == "0000320193"


def test_sec_company_facts_reject_invalid_requests_without_network(monkeypatch):
    monkeypatch.setattr("app.finance.data.sec_edgar.requests.get", lambda *args, **kwargs: pytest.fail("network called"))
    base = {"cik": "320193", "user_agent": "Falcon admin@example.com", "base_url": "https://data.sec.gov"}
    for change in ({"cik": "../320193"}, {"concepts": ("NotAConcept",)},
                   {"base_url": "https://attacker.invalid"}, {"limit_per_concept": 21}):
        with pytest.raises((ValueError, RuntimeError)):
            company_facts(**(base | change))


@pytest.mark.parametrize("failure", ["oversized", "redirect", "malformed"])
def test_sec_company_facts_transport_is_bounded_and_closes_response(monkeypatch, failure):
    response = _FactsResponse({"facts": {"us-gaap": {}}})
    if failure == "oversized":
        monkeypatch.setattr("app.finance.data.sec_edgar.MAX_COMPANY_FACTS_BYTES", 10)
    elif failure == "redirect":
        response.status_code = 302
    else:
        response.payload = ["invalid"]
    monkeypatch.setattr("app.finance.data.sec_edgar.requests.get", lambda *args, **kwargs: response)
    with pytest.raises(RuntimeError):
        company_facts(cik="320193", user_agent="Falcon admin@example.com", base_url="https://data.sec.gov")
    assert response.closed
