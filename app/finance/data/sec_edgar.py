"""SEC EDGAR recent submissions client with normalized source metadata."""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

import requests

MAX_SUBMISSIONS_BYTES = 8 * 1024 * 1024
MAX_COMPANY_FACTS_BYTES = 24 * 1024 * 1024
SEC_FACT_CONCEPTS = {
    "Revenues": "USD",
    "SalesRevenueNet": "USD",
    "RevenueFromContractWithCustomerExcludingAssessedTax": "USD",
    "NetIncomeLoss": "USD",
    "OperatingIncomeLoss": "USD",
    "Assets": "USD",
    "Liabilities": "USD",
    "StockholdersEquity": "USD",
    "CashAndCashEquivalentsAtCarryingValue": "USD",
    "LongTermDebtNoncurrent": "USD",
    "LongTermDebtCurrent": "USD",
    "ShortTermBorrowings": "USD",
    "NetCashProvidedByUsedInOperatingActivities": "USD",
    "PaymentsToAcquirePropertyPlantAndEquipment": "USD",
    "EarningsPerShareDiluted": "USD/shares",
}
DEFAULT_SEC_FACT_CONCEPTS = (
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "Revenues",
    "NetIncomeLoss",
    "Assets",
    "Liabilities",
    "StockholdersEquity",
    "NetCashProvidedByUsedInOperatingActivities",
    "PaymentsToAcquirePropertyPlantAndEquipment",
    "EarningsPerShareDiluted",
)
SEC_MODEL_CONCEPTS = tuple(SEC_FACT_CONCEPTS)


def company_facts(*, cik: str, user_agent: str | None, base_url: str,
                  concepts: tuple[str, ...] = DEFAULT_SEC_FACT_CONCEPTS,
                  limit_per_concept: int = 8, timeout: float = 15.0) -> dict[str, Any]:
    """Return selected, filing-linked SEC XBRL facts without inferring accounting periods."""
    digits = str(cik).strip()
    if not re.fullmatch(r"[0-9]{1,10}", digits) or int(digits) == 0:
        raise ValueError("CIK must contain 1 to 10 digits")
    identity = (user_agent or "").strip()
    if not identity or "@" not in identity:
        raise RuntimeError("SEC_EDGAR_USER_AGENT must identify the application and an administrative email")
    if base_url.rstrip("/") != "https://data.sec.gov":
        raise RuntimeError("SEC EDGAR base URL must be https://data.sec.gov")
    if not math.isfinite(timeout) or not 0 < timeout <= 60:
        raise ValueError("timeout must be finite and between 0 and 60 seconds")
    if not 1 <= limit_per_concept <= 20:
        raise ValueError("limit_per_concept must be between 1 and 20")
    selected = tuple(dict.fromkeys(concepts))
    if not selected or len(selected) > 20 or any(item not in SEC_FACT_CONCEPTS for item in selected):
        raise ValueError("Request 1 to 20 supported SEC XBRL concepts")
    padded_cik = digits.zfill(10)
    endpoint = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{padded_cik}.json"
    response = None
    try:
        response = requests.get(endpoint, headers={"User-Agent": identity, "Accept": "application/json"},
                                timeout=timeout, allow_redirects=False, stream=True)
        if response.status_code != 200:
            raise RuntimeError(f"SEC company facts returned HTTP {response.status_code}")
        body = bytearray()
        for chunk in response.iter_content(chunk_size=65536):
            if len(body) + len(chunk) > MAX_COMPANY_FACTS_BYTES:
                raise RuntimeError("SEC company facts exceed the response size limit")
            body.extend(chunk)
        payload = json.loads(body)
        response_hash = hashlib.sha256(body).hexdigest()
    except (requests.RequestException, ValueError) as exc:
        raise RuntimeError("SEC company facts request failed") from exc
    finally:
        if response is not None:
            response.close()
    if not isinstance(payload, dict) or not isinstance(payload.get("facts"), dict):
        raise RuntimeError("SEC returned an invalid company-facts structure")
    us_gaap = payload["facts"].get("us-gaap")
    if not isinstance(us_gaap, dict):
        raise RuntimeError("SEC returned no US-GAAP company facts for this CIK")
    result = []
    for concept in selected:
        definition = us_gaap.get(concept)
        unit = SEC_FACT_CONCEPTS[concept]
        units = definition.get("units", {}) if isinstance(definition, dict) else {}
        if not isinstance(units, dict):
            raise RuntimeError("SEC returned invalid company-facts units")
        observations = units.get(unit, [])
        if not isinstance(observations, list):
            raise RuntimeError("SEC returned invalid company-facts units")
        rows = []
        for item in observations:
            if not isinstance(item, dict) or item.get("form") not in {"10-K", "10-Q", "10-K/A", "10-Q/A"}:
                continue
            accession = item.get("accn")
            value = item.get("val")
            filed = item.get("filed")
            end = item.get("end")
            start = item.get("start")
            try:
                finite_value = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
            except OverflowError:
                finite_value = False
            if (not isinstance(accession, str) or not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", accession)
                    or not finite_value
                    or not _iso_date(filed) or not _iso_date(end) or (start is not None and not _iso_date(start))
                    or filed < end or (start is not None and start > end)):
                continue
            rows.append({
                "value": value, "unit": unit, "start": start, "end": end,
                "filed": filed, "form": item["form"], "accession": accession,
                "fiscal_year": item.get("fy"), "fiscal_period": item.get("fp"),
                "frame": item.get("frame"),
                "filing_url": f"https://www.sec.gov/Archives/edgar/data/{int(digits)}/{accession.replace('-', '')}/",
            })
        rows.sort(key=lambda row: (row["end"], row["filed"], row["accession"]), reverse=True)
        result.append({"concept": concept, "label": definition.get("label", concept) if isinstance(definition, dict) else concept,
                       "unit": unit, "observations": rows[:limit_per_concept]})
    return {
        "cik": padded_cik, "name": payload.get("entityName"), "facts": result,
        "source": {"title": "SEC EDGAR company facts", "publisher": "U.S. Securities and Exchange Commission",
                   "url": endpoint, "retrieved_at": datetime.now(timezone.utc).isoformat(),
                   "response_sha256": response_hash, "response_bytes": len(body)},
        "limitations": ["US-GAAP entity-wide facts only; company-specific tags and segment facts are excluded.",
                        "Observations may repeat or be restated in later filings; inspect the linked accession and period before comparing values.",
                        "A cash-flow or earnings fact is not by itself a complete audited financial statement or valuation input."],
    }


def _iso_date(value: Any) -> bool:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def recent_filings(*, cik: str, user_agent: str | None, base_url: str, forms: tuple[str, ...] = (),
                   limit: int = 40, timeout: float = 15.0) -> dict[str, Any]:
    digits = str(cik).strip()
    if not re.fullmatch(r"[0-9]{1,10}", digits) or int(digits) == 0:
        raise ValueError("CIK must contain 1 to 10 digits")
    identity = (user_agent or "").strip()
    if not identity or "@" not in identity:
        raise RuntimeError("SEC_EDGAR_USER_AGENT must identify the application and an administrative email")
    if not 1 <= limit <= 200:
        raise ValueError("limit must be between 1 and 200")
    if not math.isfinite(timeout) or not 0 < timeout <= 60:
        raise ValueError("timeout must be finite and between 0 and 60 seconds")
    normalized_forms = tuple(dict.fromkeys(item.strip().upper() for item in forms if item.strip()))
    if any(not re.fullmatch(r"[A-Z0-9-]{1,20}(?:/A)?", item) for item in normalized_forms):
        raise ValueError("SEC form filters are invalid")
    if base_url.rstrip('/') != "https://data.sec.gov":
        raise RuntimeError("SEC EDGAR base URL must be https://data.sec.gov")
    padded_cik = digits.zfill(10)
    endpoint = f"{base_url.rstrip('/')}/submissions/CIK{padded_cik}.json"
    response = None
    try:
        response = requests.get(endpoint, headers={"User-Agent": identity, "Accept-Encoding": "gzip, deflate",
                                                   "Accept": "application/json"}, timeout=timeout,
                                allow_redirects=False, stream=True)
        response.raise_for_status()
        if 300 <= getattr(response, "status_code", 200) < 400:
            raise RuntimeError("SEC EDGAR returned an unexpected redirect")
        body = bytearray()
        for chunk in response.iter_content(chunk_size=65536):
            if len(body) + len(chunk) > MAX_SUBMISSIONS_BYTES:
                raise RuntimeError("SEC EDGAR submissions exceed the response size limit")
            body.extend(chunk)
        payload = json.loads(body)
        response_hash = hashlib.sha256(body).hexdigest()
    except (requests.RequestException, ValueError) as exc:
        raise RuntimeError("SEC EDGAR submissions request failed") from exc
    finally:
        if response is not None:
            response.close()
    if not isinstance(payload, dict) or not isinstance(payload.get("filings"), dict):
        raise RuntimeError("SEC EDGAR returned an invalid submissions structure")
    recent = payload["filings"].get("recent")
    if not isinstance(recent, dict):
        raise RuntimeError("SEC EDGAR returned an invalid submissions structure")
    required = ("accessionNumber", "filingDate", "reportDate", "acceptanceDateTime", "act", "form",
                "fileNumber", "filmNumber", "items", "size", "isXBRL", "isInlineXBRL", "primaryDocument",
                "primaryDocDescription")
    essential = ("accessionNumber", "filingDate", "form", "primaryDocument")
    if any(not isinstance(recent.get(name), list) for name in essential):
        raise RuntimeError("SEC EDGAR returned missing required filing columns")
    count = len(recent["accessionNumber"])
    columns = {name: recent.get(name, [None] * count) for name in required}
    if not all(isinstance(value, list) for value in columns.values()):
        raise RuntimeError("SEC EDGAR returned an invalid submissions structure")
    if any(len(value) != count for value in columns.values()):
        raise RuntimeError("SEC EDGAR returned misaligned filing columns")
    filings = []
    for index in range(count):
        form = str(columns["form"][index]).upper()
        if normalized_forms and form not in normalized_forms:
            continue
        accession = str(columns["accessionNumber"][index])
        primary_document = str(columns["primaryDocument"][index])
        if not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", accession):
            raise RuntimeError("SEC EDGAR returned an invalid accession number")
        if not primary_document or any(char in primary_document for char in "/\\") or primary_document in (".", ".."):
            raise RuntimeError("SEC EDGAR returned an invalid primary document")
        accession_compact = accession.replace("-", "")
        document_url = f"https://www.sec.gov/Archives/edgar/data/{int(digits)}/{accession_compact}/{quote(primary_document, safe='')}"
        filings.append({name: columns[name][index] for name in required} | {"document_url": document_url})
        if len(filings) >= limit:
            break
    return {"cik": padded_cik, "name": payload.get("name"), "tickers": payload.get("tickers", []),
            "exchanges": payload.get("exchanges", []), "filings": filings,
            "source": {"title": "SEC EDGAR submissions", "publisher": "U.S. Securities and Exchange Commission",
                       "url": endpoint, "retrieved_from": "data.sec.gov", "cik": padded_cik,
                       "retrieved_at": datetime.now(timezone.utc).isoformat(),
                       "response_sha256": response_hash, "response_bytes": len(body)},
            "limitations": ["Returns the recent submissions block only; older filing-history files are not fetched.",
                            "Filing metadata is source evidence, not an interpretation of the filing contents."]}
