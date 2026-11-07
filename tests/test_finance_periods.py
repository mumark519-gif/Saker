from dataclasses import replace

from test_finance_workflow import _provider

from app.finance.workflow import _financials_summary, _target_comparable_input, run_company_analysis


def test_quarterly_cash_flow_is_not_annualized_implicitly():
    summary = _financials_summary({"cash_flow": [{"period_type": "quarterly", "fiscal_date_ending": "2026-03-31",
                                                "values": {"operating_cash_flow": 80, "capital_expenditures": 20}}]})
    assert summary["derived"]["free_cash_flow"] is None
    assert summary["latest_cash_flow"]["period_type"] == "quarterly"
    assert summary["annual_cash_flow"] is None


def test_latest_reporting_period_is_separate_from_annual_model_inputs():
    old = {"period_type": "annual", "fiscal_date_ending": "2024-12-31", "values": {"total_revenue": 100}}
    annual = {"period_type": "annual", "fiscal_date_ending": "2025-12-31", "values": {"total_revenue": 200}}
    quarter = {"period_type": "quarterly", "fiscal_date_ending": "2026-03-31", "values": {"total_revenue": 60}}
    summary = _financials_summary({"income_statement": [old, quarter, annual]})
    assert summary["latest_income_statement"] == quarter
    assert summary["annual_income_statement"] == annual
    assert summary["derived"]["revenue"] == 200


def test_comparison_uses_ttm_instead_of_mixing_fiscal_year_denominators():
    inputs = _target_comparable_input(
        {"shares_outstanding": 10, "metrics": {"revenue_ttm": 600, "diluted_eps_ttm": 3}},
        {"derived": {"revenue": 400, "net_income": 20}}, {"net_debt": 5, "shares_outstanding": 10},
    )
    assert inputs["revenue"] == 600
    assert inputs["net_income"] == 30


def test_missing_ttm_does_not_silently_fall_back_to_annual_or_erase_zero():
    for metrics, expected in [({}, None), ({"revenue_ttm": 0}, 0)]:
        inputs = _target_comparable_input({"metrics": metrics}, {"derived": {"revenue": 400}}, {})
        assert inputs["revenue"] == expected


def test_quarter_only_workflow_reports_unavailable_dcf_but_keeps_sources():
    provider = _provider()
    record = provider._financials["NVDA"]
    provider._financials["NVDA"] = replace(record, cash_flow=tuple(replace(row, period_type="quarterly") for row in record.cash_flow))
    result = run_company_analysis({"primary_symbol": "NVDA", "comparison_symbols": ["AMD"],
                                   "artifacts": {"spreadsheet": False, "memo": False}},
                                  username="test", run_id="period-check", provider=provider)
    assert result["analysis"]["dcf"]["status"] == "unavailable"
    assert result["assumptions"]["base_free_cash_flow"] is None
    assert result["sources"]
    assert any("Quarterly cash flow" in warning for warning in result["warnings"])
