"""Explicit Finance settings cross the canonical paid Work admission boundary."""
import pytest
from billing_support import paid_auth
from test_finance_api import _auth
from test_finance_workflow import _provider

from app.database import SessionLocal
from app.finance import data
from app.models import AgentTask, WorkJob, WorkStep
from app.services import work_core
from app.services.finance_work import verify_company_result


@pytest.mark.parametrize("outputs", [{"spreadsheet": False, "memo": False},
                                    {"spreadsheet": False, "memo": True},
                                    {"spreadsheet": True, "memo": True}])
def test_explicit_assumptions_and_outputs_survive_paid_work_execution(client, monkeypatch, outputs):
    monkeypatch.setattr(data, "create_finance_data_provider", _provider)
    _, headers = paid_auth(client)
    project = client.post("/projects", headers=headers, json={"name": "Explicit valuation"}).json()
    assumptions = {"discount_rate": 0.12, "terminal_growth_rate": 0.02,
                   "forecast_growth_rates": [0.06, 0.05, 0.04], "base_free_cash_flow": 1000,
                   "net_debt": 50, "shares_outstanding": 200}
    response = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Prepare the selected company valuation with my supplied assumptions.",
        "finance": {"primary_symbol": "nvda", "comparison_symbols": ["amd", "NVDA", "AMD"],
                    "assumptions": assumptions, "artifacts": outputs},
    })
    assert response.status_code == 201, response.text
    job_id = response.json()["id"]
    step = next(row for row in response.json()["steps"] if row["capability"] == "finance")
    request = step["input"]["finance_request"]
    assert request["primary_symbol"] == "NVDA" and request["comparison_symbols"] == ["AMD"]
    assert request["assumptions"] == assumptions
    with SessionLocal() as worker:
        assert worker.query(AgentTask).count() == 0
        assert work_core.process_next_work_run(worker).status == "completed"
    saved = client.get(f"/work/jobs/{job_id}", headers=headers).json()
    assert saved["proof_available"] is True
    assert [item["kind"] for item in saved["artifacts"]] == [kind for kind, enabled in outputs.items() if enabled]
    result = next(row for row in saved["steps"] if row["capability"] == "finance")["result"]
    assert result["analysis"]["dcf"]["inputs"]["discount_rate"] == 0.12
    assert result["analysis"]["dcf"]["inputs"]["base_free_cash_flow"] == 1000
    with SessionLocal() as db:
        recorded = db.query(WorkStep).filter_by(job_id=job_id, capability="finance").one()
        recorded.input_json = {**recorded.input_json, "finance_request": {
            **recorded.input_json["finance_request"], "assumptions": {**assumptions, "discount_rate": 0.2},
        }}
        db.commit()
    damaged = client.get(f"/work/jobs/{job_id}", headers=headers).json()
    assert damaged["status"] == "needs_attention" and damaged["proof_available"] is False


@pytest.mark.parametrize("finance", [
    {"primary_symbol": "../../private"},
    {"primary_symbol": "NVDA", "assumptions": {"shares_outstanding": 0}},
    {"primary_symbol": "NVDA", "assumptions": {"invented_rate": 0.1}},
    {"primary_symbol": "NVDA", "permission": "all"},
])
def test_invalid_finance_inputs_do_not_persist_or_call_provider(client, db_session, monkeypatch, finance):
    monkeypatch.setattr(data, "create_finance_data_provider", lambda: pytest.fail("Admission must not call the provider"))
    _, headers = paid_auth(client)
    project = client.post("/projects", headers=headers, json={"name": "Validation"}).json()
    response = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Selected valuation", "finance": finance,
    })
    assert response.status_code == 422, response.text
    assert db_session.query(WorkJob).count() == 0


def test_explicit_finance_cannot_bypass_work_entitlement_or_project_scope(client, db_session):
    _, headers = _auth(client)
    project = client.post("/projects", headers=headers, json={"name": "Free account"}).json()
    body = {"project_id": project["id"], "goal": "Selected valuation", "finance": {"primary_symbol": "NVDA"}}
    assert client.post("/work/jobs", headers=headers, json=body).status_code == 403
    assert client.post("/work/jobs", headers=headers, json={**body, "project_id": "foreign"}).status_code == 404
    assert db_session.query(WorkJob).count() == 0


def test_finance_settings_cannot_be_silently_ignored_by_coding_work(client, db_session):
    _, headers = paid_auth(client)
    project = client.post("/projects", headers=headers, json={"name": "Explicit mode"}).json()
    response = client.post("/work/jobs", headers=headers, json={
        "project_id": project["id"], "goal": "Build an analysis", "kind": "coding_v1",
        "finance": {"primary_symbol": "NVDA"},
    })
    assert response.status_code == 422
    assert db_session.query(WorkJob).count() == 0


def test_analyst_components_are_replayed_against_the_original_request():
    from app.finance.workflow import run_company_analysis

    request = {"primary_symbol": "NVDA", "comparison_symbols": [], "goal": "Selected FCFF valuation",
               "artifacts": {"spreadsheet": False, "memo": False}, "assumptions": {"fcff_components": {
                   "ebit": 1000, "tax_rate": 0.25, "depreciation_and_amortization": 120,
                   "capital_expenditures": 200, "change_in_net_working_capital": 30,
                   "currency": "USD", "period_end": "2026-01-31", "source_reference": "Analyst worksheet",
               }}}
    result = run_company_analysis(request, username="request-check", run_id="fcff-check", provider=_provider())
    assert verify_company_result(result, request=request)["verified"]
    assert result["assumptions"]["fcff_calculation"]["source_status"] == "analyst_supplied_unverified"
    request["assumptions"]["fcff_components"]["ebit"] = 2000
    assert not verify_company_result(result, request=request)["verified"]


def test_dcf_replay_cannot_verify_a_model_that_uses_different_resolved_assumptions():
    from app.finance.workflow import run_company_analysis

    result = run_company_analysis({"primary_symbol": "NVDA", "artifacts": {"spreadsheet": False, "memo": False}},
        username="request-check", run_id="assumptions-check", provider=_provider())
    assert verify_company_result(result)["verified"]
    result["assumptions"]["discount_rate"] = 0.2
    assert not verify_company_result(result)["verified"]
