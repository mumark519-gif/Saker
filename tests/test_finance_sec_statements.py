from datetime import date

from app.finance.data.sec_statements import partial_statements_from_facts
from app.finance.workflow import _financials_summary, _statement_cross_checks


def _observation(value, *, accession="0001045810-26-000001", start="2025-01-01", end="2025-12-31",
                 form="10-K", filed="2026-02-01"):
    return {"value": value, "unit": "USD", "start": start, "end": end, "form": form,
            "filed": filed, "accession": accession,
            "filing_url": f"https://www.sec.gov/Archives/edgar/data/1045810/{accession.replace('-', '')}/"}


def _facts(**concepts):
    return {"facts": [{"concept": name, "observations": observations} for name, observations in concepts.items()]}


def test_sec_partial_statements_keep_period_unit_and_filing_provenance():
    instant = _observation(100, start=None)
    facts = _facts(
        RevenueFromContractWithCustomerExcludingAssessedTax=[_observation(1000)],
        NetIncomeLoss=[_observation(200)],
        NetCashProvidedByUsedInOperatingActivities=[_observation(300)],
        PaymentsToAcquirePropertyPlantAndEquipment=[_observation(50)],
        Assets=[{**instant, "value": 1200}],
        CashAndCashEquivalentsAtCarryingValue=[{**instant, "value": 100}],
        LongTermDebtNoncurrent=[{**instant, "value": 80}],
        LongTermDebtCurrent=[{**instant, "value": 20}],
    )
    statements, warnings = partial_statements_from_facts(facts)
    summary = _financials_summary(statements)
    assert not warnings
    assert summary["derived"]["free_cash_flow"] == 250
    assert summary["derived"]["net_debt"] == 0
    assert summary["annual_income_statement"]["values"]["total_revenue"] == 1000
    assert summary["annual_cash_flow"]["source_accession"] == "0001045810-26-000001"
    assert summary["annual_cash_flow"]["source_url"].startswith("https://www.sec.gov/Archives/")
    assert summary["annual_cash_flow"]["source_concepts"]["operating_cashflow"] == "NetCashProvidedByUsedInOperatingActivities"
    assert summary["annual_cash_flow"]["normalization"] == "sec_xbrl_partial"


def test_sec_facts_from_different_accessions_never_become_one_cash_flow():
    facts = _facts(
        NetCashProvidedByUsedInOperatingActivities=[_observation(300, accession="0001045810-26-000001")],
        PaymentsToAcquirePropertyPlantAndEquipment=[_observation(50, accession="0001045810-26-000002", filed="2026-03-01")],
    )
    statements, _ = partial_statements_from_facts(facts)
    summary = _financials_summary(statements)
    assert summary["derived"]["free_cash_flow"] is None
    assert len(statements["cash_flow"]) == 1
    assert statements["cash_flow"][0]["source_accession"] == "0001045810-26-000002"


def test_sec_year_to_date_10q_is_not_mislabeled_quarterly():
    facts = _facts(NetCashProvidedByUsedInOperatingActivities=[
        _observation(300, start="2025-01-01", end="2025-09-30", form="10-Q"),
        _observation(100, start="2025-07-01", end="2025-09-30", form="10-Q"),
    ])
    statements, _ = partial_statements_from_facts(facts)
    assert len(statements["cash_flow"]) == 1
    assert statements["cash_flow"][0]["period_type"] == "quarterly"
    assert statements["cash_flow"][0]["values"]["operating_cashflow"] == 100


def test_sec_conflicting_revenue_tags_are_excluded_not_arbitrarily_selected():
    statements, warnings = partial_statements_from_facts(_facts(
        Revenues=[_observation(1000)],
        RevenueFromContractWithCustomerExcludingAssessedTax=[_observation(900)],
        NetIncomeLoss=[_observation(100)],
    ))
    report = statements["income_statement"][0]
    assert "total_revenue" not in report["values"]
    assert report["values"]["net_income"] == 100
    assert any("conflicting tags" in message for message in warnings)


def test_sec_partial_statements_exclude_facts_not_filed_by_analysis_date():
    statements, warnings = partial_statements_from_facts(_facts(
        NetCashProvidedByUsedInOperatingActivities=[
            _observation(300, filed="2026-02-01"),
            _observation(999, accession="0001045810-26-000002", filed="2026-10-01"),
            _observation(888, accession="0001045810-26-000003", end="2026-12-31", filed="2026-08-01"),
            _observation(777, accession="0001045810-26-000004", filed="2025-12-01"),
        ],
    ), as_of=date(2026, 9, 28))
    assert len(statements["cash_flow"]) == 1
    assert statements["cash_flow"][0]["values"]["operating_cashflow"] == 300
    assert any("Excluded 1 SEC fact observations" in message for message in warnings)
    assert any("Excluded 2 SEC fact observations filed before" in message for message in warnings)


def test_sec_comparison_requires_matching_period_and_currency():
    provider = {"income_statement": [{"period_type": "annual", "fiscal_date_ending": "2025-12-31",
                                      "reported_currency": "EUR", "values": {"net_income": 300}}]}
    sec = {"income_statement": [{"period_type": "annual", "fiscal_date_ending": "2025-12-31",
                                 "reported_currency": "USD", "values": {"net_income": 250}}]}
    assert _statement_cross_checks(provider, sec, [], "test", "sec-facts-test") == []
    provider["income_statement"][0]["reported_currency"] = "USD"
    sec["income_statement"][0]["fiscal_date_ending"] = "2024-12-31"
    assert _statement_cross_checks(provider, sec, [], "test", "sec-facts-test") == []


def test_capex_cross_check_compares_spending_magnitude_without_hiding_raw_signs():
    provider = {"cash_flow": [{"period_type": "annual", "fiscal_date_ending": "2025-12-31",
                                "reported_currency": "USD", "values": {"capital_expenditures": -50}}]}
    sec = {"cash_flow": [{"period_type": "annual", "fiscal_date_ending": "2025-12-31",
                           "reported_currency": "USD", "values": {"capital_expenditures": 50}}]}
    check = _statement_cross_checks(provider, sec, [], "test", "sec-facts-test")[0]
    assert check["provider_value"] == -50
    assert check["sec_value"] == 50
    assert check["comparison_basis"] == "spending_magnitude"
    assert check["difference"] == 0
    assert check["status"] == "within_5_pct_screen"
