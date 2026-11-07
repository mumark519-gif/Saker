import hashlib
import json
import math
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError
from test_finance_api import _auth

from app.api.finance import _persist_calculation
from app.finance.business import analyze_unit_economics
from app.models import AuditLogRecord, FinanceCalculationRecord
from app.services.artifact_storage import user_artifact_root


def auth_as(client, prefix):
    suffix = uuid4().hex[:8]
    username = f"{prefix}-{suffix}"
    password = "testpassword"
    registered = client.post("/register", json={"username": username, "password": password,
                                                 "email": f"{suffix}@example.com"})
    assert registered.status_code in {200, 201}
    login = client.post("/login", data={"username": username, "password": password})
    assert login.status_code == 200
    return username, {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_save_calculation_recalculates_and_creates_user_artifact(client):
    username, headers = _auth(client)
    response = client.post("/api/v1/finance/calculations", headers=headers, json={
        "analysis_type": "unit_economics",
        "inputs": {"selling_price_per_unit": 100, "variable_cost_per_unit": 40,
                   "fixed_costs": 3000, "expected_units": 100, "customer_lifetime_units": 3},
    })
    assert response.status_code == 201, response.text
    artifact = response.json()
    assert artifact["name"].startswith("calculation-") and artifact["name"].endswith(".json")
    assert not (user_artifact_root(username) / artifact["name"]).exists()
    downloaded = client.get(artifact["download"], headers=headers)
    assert downloaded.status_code == 200
    record = json.loads(downloaded.content)
    assert record["analysis_type"] == "unit_economics"
    assert record["outputs"]["per_unit"]["contribution_per_unit"] == 60


def test_save_calculation_rejects_client_outputs_and_cross_user_download(client):
    _, first_headers = auth_as(client, "calc-first")
    response = client.post("/api/v1/finance/calculations", headers=first_headers, json={
        "analysis_type": "fixed_rate_bond",
        "inputs": {"face_value": 1000, "annual_coupon_rate": 0.06,
                   "years_to_maturity": 10, "annual_yield": 0.06, "payments_per_year": 2},
        "outputs": {"price": 1},
    })
    assert response.status_code == 422

    saved = client.post("/api/v1/finance/calculations", headers=first_headers, json={
        "analysis_type": "fixed_rate_bond",
        "inputs": {"face_value": 1000, "annual_coupon_rate": 0.06,
                   "years_to_maturity": 10, "annual_yield": 0.06, "payments_per_year": 2},
    }).json()
    _, second_headers = auth_as(client, "calc-second")
    assert client.get(saved["download"], headers=second_headers).status_code == 404


def test_automatic_business_calculation_is_owner_scoped_and_listed(client):
    _, owner_headers = auth_as(client, "forecast-owner")
    _, other_headers = auth_as(client, "forecast-other")
    response = client.post("/api/v1/finance/cash-flow/forecast", headers=owner_headers, json={
        "opening_cash": 1000,
        "periods": [{"period": "Month 1", "revenue": 200, "operating_expenses": 50}],
    })
    assert response.status_code == 200, response.text
    artifact = response.json()["artifact"]
    assert client.get(artifact["download"], headers=other_headers).status_code == 404
    listed = client.get("/api/v1/finance/calculations", headers=owner_headers).json()["calculations"]
    assert any(item["artifact_id"] == artifact["artifact_id"] for item in listed)
    assert client.get("/api/v1/finance/calculations", headers=other_headers).json()["calculations"] == []


def test_calculation_and_privacy_safe_audit_commit_together(client, db_session):
    username, headers = auth_as(client, "calc-audit")
    response = client.post("/api/v1/finance/business/unit-economics", headers=headers, json={
        "selling_price_per_unit": 100, "variable_cost_per_unit": 40,
        "fixed_costs": 3000, "expected_units": 100,
    })
    assert response.status_code == 200, response.text
    artifact_id = response.json()["artifact"]["artifact_id"]
    calculation_id = artifact_id.removeprefix("calculation-")
    db_session.expire_all()
    record = db_session.query(FinanceCalculationRecord).filter_by(id=calculation_id, username=username).one()
    audit = db_session.query(AuditLogRecord).filter_by(
        username=username, event="finance.calculation.created",
    ).one()
    canonical = json.dumps(record.record_json, sort_keys=True, separators=(",", ":"),
                           allow_nan=False, ensure_ascii=False).encode("utf-8")
    assert audit.details == {
        "calculation_id": calculation_id,
        "analysis_type": "unit_economics",
        "record_sha256": hashlib.sha256(canonical).hexdigest(),
        "record_size_bytes": len(canonical),
    }
    assert "selling_price_per_unit" not in json.dumps(audit.details)


def test_calculation_and_audit_both_roll_back_on_storage_failure(db_session, monkeypatch):
    result = analyze_unit_economics(
        selling_price_per_unit=100, variable_cost_per_unit=40,
        fixed_costs=3000, expected_units=100,
    )

    def failed_commit():
        raise SQLAlchemyError("storage unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(db_session, "commit", failed_commit)
        with pytest.raises(HTTPException) as raised:
            _persist_calculation(db_session, "rollback-owner", result, json.dumps(result))
    assert raised.value.status_code == 503
    assert db_session.query(FinanceCalculationRecord).filter_by(username="rollback-owner").count() == 0
    assert db_session.query(AuditLogRecord).filter_by(username="rollback-owner").count() == 0


def test_calculation_integrity_blocks_tampered_record_but_keeps_legacy_visible(client, db_session):
    username, headers = auth_as(client, "calc-integrity")
    response = client.post("/api/v1/finance/business/unit-economics", headers=headers, json={
        "selling_price_per_unit": 100, "variable_cost_per_unit": 40,
        "fixed_costs": 3000, "expected_units": 100,
    })
    assert response.status_code == 200, response.text
    artifact = response.json()["artifact"]
    assert client.get(artifact["download"], headers=headers).headers["x-calculation-integrity"] == "verified"
    calculation_id = artifact["artifact_id"].removeprefix("calculation-")
    row = db_session.query(FinanceCalculationRecord).filter_by(id=calculation_id, username=username).one()
    row.record_json = {**row.record_json, "outputs": {"invented": 1}}
    legacy = FinanceCalculationRecord(
        id=uuid4().hex, username=username, analysis_type="unit_economics",
        record_json=analyze_unit_economics(
            selling_price_per_unit=10, variable_cost_per_unit=4,
            fixed_costs=30, expected_units=10,
        ),
    )
    db_session.add(legacy)
    db_session.commit()

    assert client.get(artifact["download"], headers=headers).status_code == 409
    listed = client.get("/api/v1/finance/calculations", headers=headers).json()["calculations"]
    tampered = next(item for item in listed if item["artifact_id"] == artifact["artifact_id"])
    assert tampered["status"] == "integrity_failed"
    assert "record" not in tampered
    older = next(item for item in listed if item["artifact_id"] == f"calculation-{legacy.id}")
    assert older["status"] == "ready"
    assert older["integrity"] == "legacy_unverified"
    assert client.get(older["download"], headers=headers).headers["x-calculation-integrity"] == "legacy_unverified"

    row.record_json = {**row.record_json, "outputs": {"invalid": math.nan}}
    db_session.commit()
    malformed = client.get("/api/v1/finance/calculations", headers=headers)
    assert malformed.status_code == 200
    assert next(item for item in malformed.json()["calculations"] if item["artifact_id"] == artifact["artifact_id"])["status"] == "integrity_failed"


def test_saved_report_integrity_is_checked_before_download(client, db_session):
    username, headers = auth_as(client, "report-integrity")
    result = analyze_unit_economics(
        selling_price_per_unit=100, variable_cost_per_unit=40,
        fixed_costs=3000, expected_units=100,
    )
    row = _persist_calculation(db_session, username, result, json.dumps(result), "Original report")
    url = f"/api/v1/finance/calculations/{row.id}/report"
    assert client.get(url, headers=headers).headers["x-calculation-integrity"] == "verified"
    row.report_markdown = "Altered report"
    db_session.commit()
    assert client.get(url, headers=headers).status_code == 409


def test_save_calculation_requires_auth_and_supported_type(client):
    assert client.post("/api/v1/finance/calculations", json={}).status_code == 401
    _, headers = auth_as(client, "calc-validation")
    response = client.post("/api/v1/finance/calculations", headers=headers,
                           json={"analysis_type": "invented", "inputs": {}})
    assert response.status_code == 422


def test_calculation_library_is_user_scoped_and_reports_corrupt_records(client):
    username, headers = auth_as(client, "calc-library")
    payload = {
        "analysis_type": "unit_economics",
        "inputs": {"selling_price_per_unit": 100, "variable_cost_per_unit": 40,
                   "fixed_costs": 3000, "expected_units": 100},
    }
    first = client.post("/api/v1/finance/calculations", headers=headers, json=payload)
    second = client.post("/api/v1/finance/calculations", headers=headers, json=payload)
    assert first.status_code == 201 and second.status_code == 201
    (user_artifact_root(username) / "calculation-corrupt.json").write_text(
        "not valid json", encoding="utf-8"
    )

    response = client.get("/api/v1/finance/calculations", headers=headers)
    assert response.status_code == 200, response.text
    records = response.json()["calculations"]
    assert len(records) == 3
    assert sum(record["status"] == "ready" for record in records) == 2
    damaged = next(record for record in records if record["status"] == "unreadable")
    assert damaged["name"] == "calculation-corrupt.json"
    assert "record" not in damaged

    _, other_headers = auth_as(client, "calc-library-other")
    assert client.get("/api/v1/finance/calculations", headers=other_headers).json() == {
        "calculations": []
    }


@pytest.mark.parametrize(("endpoint", "payload"), [
    ("/api/v1/finance/real-estate/analyze", {
        "purchase_price": 300000, "monthly_rent": 3000, "vacancy_rate": 0.05,
        "annual_operating_expenses": 10000, "loan_amount": 200000,
        "annual_interest_rate": 0.06, "loan_term_years": 30,
    }),
    ("/api/v1/finance/fixed-income/bond/analyze", {
        "face_value": 1000, "annual_coupon_rate": 0.05, "years_to_maturity": 5,
        "annual_yield": 0.06, "payments_per_year": 2,
    }),
    ("/api/v1/finance/portfolio/analyze", {
        "holdings": [{"name": "A", "weight": 1, "returns": [0.01, -0.01, 0.02]}],
        "periods_per_year": 12, "risk_free_rate": 0.02,
    }),
    ("/api/v1/finance/cash-flow/forecast", {
        "opening_cash": 10000, "periods_per_year": 12,
        "periods": [{"period": "Month 1", "revenue": 5000, "operating_expenses": 3000}],
    }),
    ("/api/v1/finance/budget/analyze", {
        "categories": [{"name": "Revenue", "category_type": "revenue", "budget": 1000,
                        "actual": 1100, "favorable_when": "higher"}],
        "materiality_threshold": 0.1,
    }),
    ("/api/v1/finance/business/unit-economics", {
        "selling_price_per_unit": 100, "variable_cost_per_unit": 40,
        "fixed_costs": 3000, "expected_units": 100,
    }),
])
def test_every_calculator_result_can_be_recalculated_and_saved(client, endpoint, payload):
    _, headers = _auth(client)
    calculated = client.post(endpoint, headers=headers, json=payload)
    assert calculated.status_code == 200, calculated.text
    result = calculated.json()
    assert result["artifact"]["download"].startswith("/api/v1/finance/calculations/")
    automatic = client.get(result["artifact"]["download"], headers=headers)
    assert automatic.status_code == 200
    assert automatic.json()["outputs"] == result["outputs"]
    saved = client.post("/api/v1/finance/calculations", headers=headers, json={
        "analysis_type": result["analysis_type"], "inputs": result["inputs"],
    })
    assert saved.status_code == 201, saved.text
    stored = client.get(saved.json()["download"], headers=headers)
    assert stored.status_code == 200
    assert stored.json()["outputs"] == result["outputs"]


def test_portfolio_stress_scenario_survives_recalculated_artifact(client):
    _, headers = _auth(client)
    payload = {"holdings": [{"name": "A", "weight": 1, "returns": [0.01, -0.02]}],
               "scenarios": [{"name": "Crash", "shocks": {"A": -0.25}}]}
    result = client.post("/api/v1/finance/portfolio/analyze", headers=headers, json=payload)
    assert result.status_code == 200, result.text
    saved = client.post("/api/v1/finance/calculations", headers=headers, json={
        "analysis_type": "portfolio_analysis", "inputs": result.json()["inputs"],
    })
    assert saved.status_code == 201, saved.text
    stored = client.get(saved.json()["download"], headers=headers)
    assert stored.json()["outputs"]["stress_scenarios"] == result.json()["outputs"]["stress_scenarios"]


def test_database_calculation_follows_account_export_and_deletion(client, db_session):
    username, headers = auth_as(client, "finance-lifecycle")
    saved = client.post("/api/v1/finance/calculations", headers=headers, json={
        "analysis_type": "unit_economics",
        "inputs": {"selling_price_per_unit": 100, "variable_cost_per_unit": 40,
                   "fixed_costs": 3000, "expected_units": 100},
    })
    assert saved.status_code == 201, saved.text
    artifact = saved.json()
    exported = client.get("/account/data-export", headers=headers)
    assert exported.status_code == 200, exported.text
    records = exported.json()["records"]["finance_calculation_records"]
    assert len(records) == 1
    assert records[0]["record_json"]["analysis_type"] == "unit_economics"
    deleted = client.request("DELETE", "/account", headers=headers, json={
        "current_password": "testpassword", "confirmation": username,
    })
    assert deleted.status_code == 200, deleted.text
    db_session.expire_all()
    assert db_session.query(FinanceCalculationRecord).filter_by(username=username).count() == 0
    assert client.get(artifact["download"], headers=headers).status_code == 401
