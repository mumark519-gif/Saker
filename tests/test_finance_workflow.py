from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest
from docx import Document
from openpyxl import load_workbook

from app.finance.artifacts import create_valuation_workbook
from app.finance.data import (
    AssetType,
    CompanyEarnings,
    CompanyFinancials,
    CompanyOverview,
    EarningsReport,
    FinanceDataAuthenticationError,
    FinanceDataRateLimitError,
    FinanceDataUpstreamError,
    InMemoryFinanceDataProvider,
    MarketQuote,
    NewsArticle,
    NewsFeed,
    StatementReport,
    StatementType,
    SymbolListing,
)
from app.finance.workflow import (
    FINANCE_WORKFLOW,
    _financial_performance,
    _news_event_analysis,
    _peer_operating_comparison,
    _risk_analysis,
    run_company_analysis,
)


def _citation(provider: InMemoryFinanceDataProvider, dataset: str, symbol: str):
    return provider.citation(dataset, symbol, as_of="2025-12-31")


def _overview(provider, symbol, name, *, market_cap, shares, revenue, ebitda, eps):
    return CompanyOverview(
        symbol=symbol,
        name=name,
        description=f"{name} description",
        cik=None,
        exchange="NASDAQ",
        currency="USD",
        country="USA",
        sector="Technology",
        industry="Semiconductors",
        address=None,
        fiscal_year_end="December",
        latest_quarter="2026-07-31",
        market_capitalization=market_cap,
        shares_outstanding=shares,
        metrics={
            "revenue_ttm": revenue,
            "ebitda": ebitda,
            "diluted_eps_ttm": eps,
            "ev_to_revenue": 5.0,
            "ev_to_ebitda": 15.0,
            "trailing_pe": 35.0,
            "beta": 1.7,
            "quarterly_revenue_growth_yoy": 0.20,
            "quarterly_earnings_growth_yoy": 0.25,
        },
        citations=(_citation(provider, "OVERVIEW", symbol),),
    )


def _provider(*, quote_currency: str | None = "USD", listing_currency: str | None = None,
              quote_symbol: str = "NVDA", quote_time: str | None = "2026-09-03"):
    empty = InMemoryFinanceDataProvider()
    income_citation = _citation(empty, "income_statement", "NVDA")
    balance_citation = _citation(empty, "balance_sheet", "NVDA")
    cash_citation = _citation(empty, "cash_flow", "NVDA")
    income = (
        StatementReport(
            StatementType.INCOME,
            "annual",
            "2025-12-31",
            "USD",
            {"total_revenue": 1_200.0, "net_income": 300.0},
        ),
        StatementReport(
            StatementType.INCOME,
            "annual",
            "2024-12-31",
            "USD",
            {"total_revenue": 1_000.0, "net_income": 220.0},
        ),
        StatementReport(
            StatementType.INCOME,
            "annual",
            "2023-12-31",
            "USD",
            {"total_revenue": 800.0, "net_income": 150.0},
        ),
    )
    balance = (
        StatementReport(
            StatementType.BALANCE_SHEET,
            "annual",
            "2025-12-31",
            "USD",
            {"total_debt": 100.0, "cash_and_short_term_investments": 300.0},
        ),
    )
    cash_flow = (
        StatementReport(
            StatementType.CASH_FLOW,
            "annual",
            "2025-12-31",
            "USD",
            {"operating_cashflow": 350.0, "capital_expenditures": 50.0},
        ),
    )
    financials = CompanyFinancials(
        symbol="NVDA",
        income_statement=income,
        balance_sheet=balance,
        cash_flow=cash_flow,
        citations=(income_citation, balance_citation, cash_citation),
    )
    quote_citation = _citation(empty, "GLOBAL_QUOTE", "NVDA")
    quote = MarketQuote(
        symbol=quote_symbol,
        asset_type=AssetType.STOCK,
        price=50.0,
        currency=quote_currency,
        open=49.0,
        high=51.0,
        low=48.0,
        previous_close=49.5,
        change=0.5,
        change_percent=0.01,
        volume=1_000,
        market_time=quote_time,
        price_type="realtime",
        citations=(quote_citation,),
    )
    nvda = _overview(
        empty,
        "NVDA",
        "NVIDIA Corporation",
        market_cap=5_000.0,
        shares=100,
        revenue=1_200.0,
        ebitda=400.0,
        eps=3.0,
    )
    amd = _overview(
        empty,
        "AMD",
        "Advanced Micro Devices",
        market_cap=2_000.0,
        shares=100,
        revenue=600.0,
        ebitda=150.0,
        eps=2.0,
    )
    earnings = CompanyEarnings(
        symbol="NVDA",
        annual_earnings=(
            EarningsReport("2025-12-31", "annual", None, 3.0, None, None, None),
        ),
        quarterly_earnings=(
            EarningsReport("2025-12-31", "quarterly", "2026-02-20", 0.90, 0.80, 0.10, 0.125),
            EarningsReport("2025-09-30", "quarterly", "2025-11-20", 0.75, 0.70, 0.05, 0.0714),
        ),
        citations=(_citation(empty, "EARNINGS", "NVDA"),),
    )
    news = NewsFeed(
        symbols=("NVDA", "AMD"),
        topics=(),
        articles=(
            NewsArticle(
                title="Semiconductor demand expands",
                url="https://news.example.com/semiconductors",
                published_at="2026-09-03T10:00:00Z",
                source="Example News",
                summary="Demand expanded in the latest period.",
                authors=("Reporter",),
                topics=("technology",),
                overall_sentiment_score=0.2,
                overall_sentiment_label="Somewhat Bullish",
                ticker_sentiment={"NVDA": 0.25, "AMD": 0.10},
            ),
        ),
        citations=(_citation(empty, "NEWS_SENTIMENT", "NVDA-AMD"),),
    )
    return InMemoryFinanceDataProvider(
        quotes={(AssetType.STOCK, "NVDA"): quote},
        listings={"NVDA": SymbolListing(
            symbol="NVDA", currency=listing_currency, region="United States",
            instrument_type="Equity", citations=(_citation(empty, "SYMBOL_SEARCH", "NVDA"),),
        )} if listing_currency else None,
        overviews={"NVDA": nvda, "AMD": amd},
        financials={"NVDA": financials},
        earnings={"NVDA": earnings},
        news={(('NVDA', 'AMD'), ()): news},
    )


def test_quote_currency_is_exact_listing_sourced_before_price_comparison(tmp_path: Path):
    result = run_company_analysis(
        {"primary_symbol": "NVDA", "comparison_symbols": ["AMD"],
         "artifacts": {"spreadsheet": False, "memo": False}},
        username="listing-user", run_id="listing-test",
        provider=_provider(quote_currency=None, listing_currency="USD"),
        artifact_directory=tmp_path,
        clock=lambda: datetime(2026, 9, 4, 12, tzinfo=timezone.utc),
    )
    assert result["company"]["quote"]["currency"] == "USD"
    assert result["company"]["quote"]["currency_source"] == "exact_symbol_search"
    assert result["analysis"]["valuation_summary"]["price_comparison_status"] == "available"
    assert result["coverage"]["status"] == "complete"
    assert result["coverage"]["missing"] == []
    assert any(source["dataset"] == "SYMBOL_SEARCH" for source in result["sources"])


def test_risk_register_cites_only_relevant_observed_evidence(tmp_path: Path):
    result = run_company_analysis(
        {"primary_symbol": "NVDA", "comparison_symbols": ["AMD"],
         "artifacts": {"spreadsheet": False, "memo": False}},
        username="risk-source-user", run_id="risk-source-test", provider=_provider(),
        artifact_directory=tmp_path,
        clock=lambda: datetime(2026, 9, 24, 12, tzinfo=timezone.utc),
    )
    sources = {item["citation_id"]: item for item in result["sources"]}
    risks = result["analysis"]["risks"]
    assert all(citation_id in sources for risk in risks for citation_id in risk["citation_ids"])
    beta = next(item for item in risks if item["title"] == "Elevated market sensitivity")
    assert len(beta["citation_ids"]) == 1
    assert sources[beta["citation_ids"][0]]["dataset"] == "OVERVIEW"
    assert sources[beta["citation_ids"][0]]["parameters"]["record_key"] == "NVDA"
    stale_quote = next(item for item in risks if item["title"] == "Market quote not current")
    assert len(stale_quote["citation_ids"]) == 1
    assert sources[stale_quote["citation_ids"][0]]["dataset"] == "GLOBAL_QUOTE"
    model = next(item for item in risks if item["title"] == "Assumption and source risk")
    assert model["citation_ids"] == []
    assert model["calculation_refs"] == ["assumptions", "analysis.dcf", "analysis.comparables"]


def test_historical_performance_uses_annual_sourced_statements(tmp_path: Path):
    result = run_company_analysis(
        {"primary_symbol": "NVDA", "comparison_symbols": ["AMD"],
         "artifacts": {"spreadsheet": False, "memo": False}},
        username="performance-user", run_id="performance-test", provider=_provider(),
        artifact_directory=tmp_path,
        clock=lambda: datetime(2026, 9, 24, 12, tzinfo=timezone.utc),
    )
    performance = result["analysis"]["financial_performance"]
    latest = performance["annual_trends"][0]
    assert latest["revenue"] == 1200
    assert round(latest["revenue_growth_yoy"], 6) == 0.2
    assert latest["net_margin"] == 0.25
    assert performance["annual_cash_generation"]["free_cash_flow_proxy"] == 300
    assert performance["annual_cash_generation"]["free_cash_flow_margin"] == 0.25
    assert performance["annual_balance_metrics"]["current_ratio"] is None
    source_ids = {source["citation_id"] for source in result["sources"]}
    assert latest["source_ids"] and set(latest["source_ids"]) <= source_ids
    assert performance["annual_cash_generation"]["source_ids"]
    assert any(section["heading"] == "Historical financial performance" for section in result["memo"]["sections"])


def test_historical_performance_does_not_mix_currency_or_annual_periods():
    memory = InMemoryFinanceDataProvider()
    sources = [memory.citation(name, "NVDA").to_dict() for name in
               ("income_statement", "balance_sheet", "cash_flow")]
    financials = {
        "income_statement": [
            {"period_type": "annual", "fiscal_date_ending": "2025-12-31", "reported_currency": "USD",
             "values": {"total_revenue": 100, "gross_profit": 40, "net_income": 20}},
            {"period_type": "annual", "fiscal_date_ending": "2024-12-31", "reported_currency": "EUR",
             "values": {"total_revenue": 50}},
        ],
        "annual_balance_sheet": {"fiscal_date_ending": "2025-12-31", "reported_currency": "USD",
                                 "values": {"total_current_assets": 30, "total_current_liabilities": 0,
                                            "total_debt": 15, "total_shareholder_equity": -2}},
        "annual_cash_flow": {"fiscal_date_ending": "2024-12-31", "reported_currency": "USD",
                             "values": {"operating_cashflow": 40, "capital_expenditures": 10}},
    }
    performance = _financial_performance(financials, sources, "NVDA")
    assert performance["annual_trends"][0]["revenue_growth_yoy"] is None
    assert performance["annual_trends"][0]["gross_margin"] == 0.4
    assert performance["annual_balance_metrics"]["current_ratio"] is None
    assert performance["annual_balance_metrics"]["debt_to_equity"] is None
    assert performance["annual_cash_generation"]["free_cash_flow_proxy"] == 30
    assert performance["annual_cash_generation"]["free_cash_flow_margin"] is None


def test_peer_operating_screen_has_sourced_rate_differences_and_memo(tmp_path: Path):
    result = run_company_analysis(
        {"primary_symbol": "NVDA", "comparison_symbols": ["AMD"],
         "artifacts": {"spreadsheet": False, "memo": False}},
        username="peer-user", run_id="peer-screen", provider=_provider(), artifact_directory=tmp_path,
    )
    screen = result["analysis"]["peer_comparison"]
    assert screen["status"] == "available"
    assert screen["primary"]["symbol"] == "NVDA"
    assert screen["peers"][0]["symbol"] == "AMD"
    assert screen["peers"][0]["comparison_status"] == "periods_nearby"
    assert screen["peers"][0]["operating_deltas_percentage_points"]["quarterly_revenue_growth_yoy"] == 0
    source_ids = {source["citation_id"] for source in result["sources"]}
    assert screen["primary"]["source_ids"] and set(screen["primary"]["source_ids"]) <= source_ids
    assert screen["peers"][0]["source_ids"] and set(screen["peers"][0]["source_ids"]) <= source_ids
    assert any(section["heading"] == "Peer operating screen" for section in result["memo"]["sections"])


def test_peer_operating_screen_withholds_deltas_when_periods_differ():
    memory = InMemoryFinanceDataProvider()
    sources = [memory.citation("OVERVIEW", symbol).to_dict() for symbol in ("NVDA", "AMD")]
    primary = {"symbol": "NVDA", "latest_quarter": "2025-12-31", "currency": "USD",
               "metrics": {"quarterly_revenue_growth_yoy": 0.3}}
    peer = {"symbol": "AMD", "latest_quarter": "2024-12-31", "currency": "USD",
            "metrics": {"quarterly_revenue_growth_yoy": 0.1}}
    screen = _peer_operating_comparison(primary, [{"overview": peer}], sources)
    assert screen["peers"][0]["comparison_status"] == "periods_too_far_apart"
    assert screen["peers"][0]["operating_deltas_percentage_points"] == {}
    assert screen["peers"][0]["metrics"]["quarterly_revenue_growth_yoy"] == 0.1


def test_earnings_and_news_risks_use_their_own_provider_evidence():
    memory = InMemoryFinanceDataProvider()
    sources = [memory.citation(dataset, key).to_dict() for dataset, key in (
        ("OVERVIEW", "NVDA"), ("OVERVIEW", "AMD"),
        ("EARNINGS", "NVDA"), ("NEWS_SENTIMENT", "NVDA-AMD"),
    )]
    risks = _risk_analysis(
        {"symbol": "NVDA", "metrics": {}}, None, {}, {},
        {"average_recent_eps_surprise": -0.1},
        {"average_primary_sentiment": -0.2}, sources,
    )
    by_title = {risk["title"]: risk for risk in risks}
    assert by_title["Recent earnings misses"]["citation_ids"] == [sources[2]["citation_id"]]
    assert by_title["Negative recent news sentiment"]["citation_ids"] == [sources[3]["citation_id"]]
    assert by_title["Current-price context unavailable"]["citation_ids"] == []


def test_peer_or_overall_news_sentiment_cannot_become_primary_company_risk():
    feed = {"articles": [
        {"published_at": "2026-09-23T12:00:00Z", "overall_sentiment_score": -0.9, "ticker_sentiment": {"AMD": -0.8}},
        {"published_at": "2026-09-23T12:00:00Z", "overall_sentiment_score": -0.7, "ticker_sentiment": {"NVDA": 0.3, "AMD": -0.6}},
    ]}
    generated_at = datetime(2026, 9, 24, 12, tzinfo=timezone.utc)
    analysis = _news_event_analysis("NVDA", feed, generated_at=generated_at)
    assert analysis["scored_article_count"] == 1
    assert analysis["average_primary_sentiment"] == 0.3
    assert "only provider-supplied sentiment explicitly attributed" in analysis["methodology"]
    peer_only = _news_event_analysis("NVDA", {"articles": feed["articles"][:1]}, generated_at=generated_at)
    assert peer_only["average_primary_sentiment"] is None
    assert "no primary-symbol sentiment score" in peer_only["impact_summary"]


def test_news_sentiment_excludes_stale_future_and_undated_articles():
    generated_at = datetime(2026, 9, 24, 12, tzinfo=timezone.utc)
    feed = {"articles": [
        {"published_at": "2026-09-24T11:00:00Z", "ticker_sentiment": {"NVDA": 0.2}},
        {"published_at": "2026-08-01T11:00:00Z", "ticker_sentiment": {"NVDA": -0.9}},
        {"published_at": "2026-09-25T11:00:00Z", "ticker_sentiment": {"NVDA": -0.9}},
        {"published_at": None, "ticker_sentiment": {"NVDA": -0.9}},
    ]}
    analysis = _news_event_analysis("NVDA", feed, generated_at=generated_at)
    assert analysis["sentiment_window_days"] == 30
    assert analysis["scored_article_count"] == 1
    assert analysis["excluded_primary_sentiment_count"] == 3
    assert analysis["average_primary_sentiment"] == 0.2
    all_invalid = _news_event_analysis("NVDA", {"articles": feed["articles"][1:]}, generated_at=generated_at)
    assert all_invalid["average_primary_sentiment"] is None
    assert "no primary-symbol sentiment score" in all_invalid["impact_summary"]


def test_stale_or_undated_quote_remains_evidence_but_not_upside(tmp_path: Path):
    for quote_time in ("2026-09-03", None, "2026-10-01"):
        result = run_company_analysis(
            {"primary_symbol": "NVDA", "comparison_symbols": ["AMD"],
             "artifacts": {"spreadsheet": False, "memo": False}},
            username="freshness-user", run_id=f"freshness-{quote_time}",
            provider=_provider(quote_time=quote_time), artifact_directory=tmp_path,
            clock=lambda: datetime(2026, 9, 24, 12, tzinfo=timezone.utc),
        )
        valuation = result["analysis"]["valuation_summary"]
        assert result["company"]["quote"]["price"] == 50
        assert valuation["market_price_as_of"] == quote_time
        assert valuation["price_comparison_status"] == "unavailable"
        assert valuation["dcf_upside_downside"] is None
        assert any(risk["title"] == "Market quote not current" for risk in result["analysis"]["risks"])
        assert result["generated_at"].startswith("2026-09-24T12:00:00")


def test_stale_missing_or_future_fundamentals_withhold_market_upside(tmp_path: Path):
    for reported_quarter in ("2025-12-31", None, "2026-10-01"):
        provider = _provider(quote_time="2026-09-24")
        provider._overviews["NVDA"] = replace(provider._overviews["NVDA"], latest_quarter=reported_quarter)
        result = run_company_analysis(
            {"primary_symbol": "NVDA", "comparison_symbols": ["AMD"],
             "artifacts": {"spreadsheet": False, "memo": False}},
            username="fundamentals-user", run_id=f"fundamentals-{reported_quarter}",
            provider=provider, artifact_directory=tmp_path,
            clock=lambda: datetime(2026, 9, 24, 12, tzinfo=timezone.utc),
        )
        valuation = result["analysis"]["valuation_summary"]
        assert valuation["market_price"] == 50
        assert valuation["fundamentals_as_of"] == reported_quarter
        assert valuation["fundamentals_status"] == "not_current"
        assert valuation["price_comparison_status"] == "unavailable"
        assert valuation["dcf_upside_downside"] is None
        assert result["analysis"]["dcf"]["status"] == "unavailable"
        assert result["analysis"]["comparables"]["status"] == "unavailable"
        assert result["assumptions"]["shares_outstanding"] is None
        assert "overview fundamentals" in valuation["price_comparison_reason"]
        context = next(section for section in result["memo"]["sections"]
                       if section["heading"] == "Mandate and company context")
        assert "Comparable set used: none; comparable valuation was unavailable." in context["content"]
        valuation_section = next(section for section in result["memo"]["sections"]
                                 if section["heading"] == "Valuation")
        assert result["analysis"]["comparables"]["reason"] in valuation_section["content"]
        risk = next(item for item in result["analysis"]["risks"] if item["title"] == "Company fundamentals not current")
        assert risk["citation_ids"]
        assert "analysis.valuation_summary.fundamentals_age_days" in risk["calculation_refs"]


def test_workbook_distinguishes_current_quote_from_stale_fundamentals(tmp_path: Path):
    provider = _provider(quote_time="2026-09-24")
    provider._overviews["NVDA"] = replace(provider._overviews["NVDA"], latest_quarter="2025-12-31")
    result = run_company_analysis(
        {"primary_symbol": "NVDA", "comparison_symbols": ["AMD"],
         "artifacts": {"spreadsheet": True, "memo": False},
         "assumptions": {"shares_outstanding": 100}},
        username="fundamentals-user", run_id="stale-fundamentals-workbook",
        provider=provider, artifact_directory=tmp_path,
        clock=lambda: datetime(2026, 9, 24, 12, tzinfo=timezone.utc),
    )
    workbook_path = tmp_path / next(item["name"] for item in result["artifacts"] if item["name"].endswith(".xlsx"))
    workbook = load_workbook(workbook_path, data_only=False)
    summary = workbook["Summary"]
    assert summary["A5"].value == "Market price"
    assert summary["B5"].value == 50
    assert "not current" not in str(summary["C4"].value)
    assert summary["B6"].value is not None
    assert summary["B8"].value is None
    assert "overview fundamentals" in summary["C8"].value
    assert result["analysis"]["comparables"]["status"] == "unavailable"
    assert result["assumptions"]["shares_outstanding_source"] == "User supplied"


@pytest.mark.parametrize("stale_statement,expected", [
    ("cash_flow", "Annual cash flow reporting period"),
    ("balance_sheet", "Balance sheet reporting period"),
])
def test_stale_reported_dcf_inputs_require_current_data_or_explicit_override(
    tmp_path: Path, stale_statement: str, expected: str,
):
    provider = _provider(quote_time="2026-09-24")
    original = provider._financials["NVDA"]
    stale_reports = tuple(replace(report, fiscal_date_ending="2023-12-31")
                          for report in getattr(original, stale_statement))
    provider._financials["NVDA"] = replace(original, **{stale_statement: stale_reports})
    request = {"primary_symbol": "NVDA", "artifacts": {"spreadsheet": False, "memo": False}}
    def clock():
        return datetime(2026, 9, 24, 12, tzinfo=timezone.utc)
    result = run_company_analysis(
        request, username="stale-input-user", run_id=f"stale-{stale_statement}",
        provider=provider, artifact_directory=tmp_path, clock=clock,
    )
    assert result["analysis"]["dcf"]["status"] == "unavailable"
    assert any(expected in issue for issue in result["assumptions"]["valuation_input_issues"])
    assert result["analysis"]["valuation_summary"]["dcf_upside_downside"] is None

    override_key = "base_free_cash_flow" if stale_statement == "cash_flow" else "net_debt"
    override_result = run_company_analysis(
        {**request, "assumptions": {override_key: 300.0 if stale_statement == "cash_flow" else -200.0}},
        username="stale-input-user", run_id=f"override-{stale_statement}",
        provider=provider, artifact_directory=tmp_path, clock=clock,
    )
    assert override_result["analysis"]["dcf"]["outputs"]["base_case"]["value_per_share"] is not None
    assert override_result["assumptions"][f"{override_key}_source"].startswith("User supplied")


def test_missing_listing_currency_still_withholds_price_comparison(tmp_path: Path):
    result = run_company_analysis(
        {"primary_symbol": "NVDA", "comparison_symbols": ["AMD"],
         "artifacts": {"spreadsheet": False, "memo": False}},
        username="listing-user", run_id="missing-listing-test",
        provider=_provider(quote_currency=None), artifact_directory=tmp_path,
    )
    assert result["analysis"]["valuation_summary"]["price_comparison_status"] == "unavailable"
    assert result["analysis"]["valuation_summary"]["dcf_upside_downside"] is None


def test_mismatched_quote_is_not_used_for_valuation(tmp_path: Path):
    result = run_company_analysis(
        {"primary_symbol": "NVDA", "comparison_symbols": ["AMD"],
         "artifacts": {"spreadsheet": False, "memo": False}},
        username="quote-identity-user", run_id="quote-identity-test",
        provider=_provider(quote_symbol="AMD"), artifact_directory=tmp_path,
    )
    assert result["company"]["quote"] is None
    assert result["analysis"]["valuation_summary"]["price_comparison_status"] == "unavailable"
    assert result["coverage"]["status"] == "limited"
    assert "current_market_comparison" in result["coverage"]["missing"]
    assert any("identity" in warning for warning in result["warnings"])


def test_analyst_fcff_components_produce_auditable_unverified_cash_flow(tmp_path: Path):
    components = {
        "ebit": 1_000.0, "tax_rate": 0.25,
        "depreciation_and_amortization": 120.0,
        "capital_expenditures": 200.0,
        "change_in_net_working_capital": 30.0,
        "currency": "USD", "period_end": "2026-01-31",
        "source_reference": "Analyst worksheet based on FY filing",
    }
    result = run_company_analysis(
        {"primary_symbol": "NVDA", "comparison_symbols": ["AMD"],
         "assumptions": {"fcff_components": components},
         "artifacts": {"spreadsheet": False, "memo": False}},
        username="fcff-user", run_id="fcff-components", provider=_provider(),
        artifact_directory=tmp_path,
        clock=lambda: datetime(2026, 9, 24, 12, tzinfo=timezone.utc),
    )
    assumptions = result["assumptions"]
    assert assumptions["base_free_cash_flow"] == 640.0
    assert assumptions["base_free_cash_flow_basis"] == "analyst_supplied_fcff_components_unverified"
    assert assumptions["fcff_calculation"]["after_tax_ebit"] == 750.0
    assert assumptions["fcff_calculation"]["result"] == 640.0
    assert assumptions["fcff_calculation"]["source_reference"] == components["source_reference"]
    assert result["analysis"]["dcf"]["inputs"]["cash_flow_basis"] == assumptions["base_free_cash_flow_basis"]
    assert any("analyst-supplied" in warning.lower() for warning in result["analysis"]["dcf"]["warnings"])
    valuation_section = next(section for section in result["memo"]["sections"] if section["heading"] == "Valuation")
    assert any("Analyst FCFF calculation" in line and "FY filing" in line for line in valuation_section["content"])
    assert not any("operating cash flow less capital expenditures as a cash-flow proxy" in warning for warning in result["warnings"])


@pytest.mark.parametrize("change", [
    {"currency": "EUR"}, {"period_end": "2027-01-31"}, {"tax_rate": 1.2},
    {"capital_expenditures": -1}, {"source_reference": ""},
])
def test_invalid_analyst_fcff_components_are_rejected(tmp_path: Path, change):
    components = {
        "ebit": 1_000.0, "tax_rate": 0.25,
        "depreciation_and_amortization": 120.0,
        "capital_expenditures": 200.0,
        "change_in_net_working_capital": 30.0,
        "currency": "USD", "period_end": "2026-01-31",
        "source_reference": "FY filing adjustment worksheet",
        **change,
    }
    with pytest.raises(ValueError):
        run_company_analysis(
            {"primary_symbol": "NVDA", "assumptions": {"fcff_components": components},
             "artifacts": {"spreadsheet": False, "memo": False}},
            username="fcff-user", run_id="invalid-fcff", provider=_provider(),
            artifact_directory=tmp_path,
            clock=lambda: datetime(2026, 9, 24, 12, tzinfo=timezone.utc),
        )


@pytest.mark.parametrize("error_type", [FinanceDataRateLimitError, FinanceDataAuthenticationError])
@pytest.mark.parametrize("failure_stage", ["quote", "statement"])
def test_provider_quota_or_auth_failure_does_not_create_partial_completed_analysis(tmp_path: Path, error_type, failure_stage):
    provider = _provider()

    def fail_provider(*_args, **_kwargs):
        raise error_type("Provider access unavailable.", provider="memory")

    if failure_stage == "quote":
        provider.get_quote = fail_provider
    else:
        provider.get_financial_statements = fail_provider
    with pytest.raises(error_type):
        run_company_analysis(
            {"primary_symbol": "NVDA", "comparison_symbols": ["AMD"],
             "artifacts": {"spreadsheet": False, "memo": False}},
            username="provider-failure-user", run_id="provider-failure",
            provider=provider, artifact_directory=tmp_path,
        )


def test_mismatched_primary_overview_fails_before_valuation(tmp_path: Path):
    provider = _provider()
    original = provider.get_company_overview
    provider.get_company_overview = lambda symbol: replace(original(symbol), symbol="AMD") if symbol == "NVDA" else original(symbol)
    with pytest.raises(FinanceDataUpstreamError, match="primary ticker"):
        run_company_analysis(
            {"primary_symbol": "NVDA", "comparison_symbols": ["AMD"],
             "artifacts": {"spreadsheet": False, "memo": False}},
            username="identity-user", run_id="wrong-primary", provider=provider,
            artifact_directory=tmp_path,
        )


def test_mismatched_peer_overview_is_excluded_from_comps(tmp_path: Path):
    provider = _provider()
    original = provider.get_company_overview
    provider.get_company_overview = lambda symbol: replace(original(symbol), symbol="NVDA") if symbol == "AMD" else original(symbol)
    result = run_company_analysis(
        {"primary_symbol": "NVDA", "comparison_symbols": ["AMD"],
         "artifacts": {"spreadsheet": False, "memo": False}},
        username="identity-user", run_id="wrong-peer", provider=provider,
        artifact_directory=tmp_path,
    )
    assert result["comparison"] == []
    assert result["analysis"]["comparables"]["status"] == "unavailable"
    assert any("Comparable AMD was skipped" in warning and "identity" in warning for warning in result["warnings"])
    assert all(not (source["dataset"] == "OVERVIEW" and source["parameters"].get("record_key") == "AMD")
               for source in result["sources"])


@pytest.mark.parametrize("peer_period", ["2025-12-31", None, "2026-10-01"])
def test_outdated_or_undated_peer_remains_evidence_but_not_comps(tmp_path: Path, peer_period: str | None):
    provider = _provider(quote_time="2026-09-24")
    provider._overviews["AMD"] = replace(provider._overviews["AMD"], latest_quarter=peer_period)
    result = run_company_analysis(
        {"primary_symbol": "NVDA", "comparison_symbols": ["AMD"],
         "artifacts": {"spreadsheet": False, "memo": True}},
        username="peer-freshness-user", run_id=f"peer-{peer_period}",
        provider=provider, artifact_directory=tmp_path,
        clock=lambda: datetime(2026, 9, 24, 12, tzinfo=timezone.utc),
    )
    assert len(result["comparison"]) == 1
    peer = result["comparison"][0]
    assert peer["overview"]["latest_quarter"] == peer_period
    assert peer["valuation_eligible"] is False
    assert "excluded from comparable-company valuation" in peer["valuation_exclusion_reason"]
    assert result["analysis"]["comparables"]["status"] == "unavailable"
    assert result["analysis"]["valuation_summary"]["comps_upside_downside"] is None
    context = next(section for section in result["memo"]["sections"]
                   if section["heading"] == "Mandate and company context")
    assert "Comparable set used: no valuation-eligible peers." in context["content"]
    screen = next(section for section in result["memo"]["sections"]
                  if section["heading"] == "Peer operating screen")
    assert peer["valuation_exclusion_reason"] in screen["content"]
    memo_path = tmp_path / next(item["name"] for item in result["artifacts"] if item["name"].endswith(".docx"))
    memo_text = "\n".join(paragraph.text for paragraph in Document(memo_path).paragraphs)
    assert "Comparable set used: no valuation-eligible peers." in memo_text
    assert peer["valuation_exclusion_reason"] in memo_text
    assert any(source["dataset"] == "OVERVIEW" and source["parameters"].get("record_key") == "AMD"
               for source in result["sources"])


def test_current_peer_without_usable_multiples_is_not_claimed_as_a_comparable(tmp_path: Path):
    provider = _provider(quote_time="2026-09-24")
    original = provider._overviews["AMD"]
    provider._overviews["AMD"] = replace(
        original,
        market_capitalization=None,
        metrics={**original.metrics, "ev_to_revenue": None, "ev_to_ebitda": None, "diluted_eps_ttm": None},
    )
    result = run_company_analysis(
        {"primary_symbol": "NVDA", "comparison_symbols": ["AMD"],
         "artifacts": {"spreadsheet": False, "memo": True}},
        username="peer-multiples-user", run_id="peer-no-multiples", provider=provider,
        artifact_directory=tmp_path,
        clock=lambda: datetime(2026, 9, 24, 12, tzinfo=timezone.utc),
    )
    peer = result["comparison"][0]
    assert peer["valuation_eligible"] is False
    assert peer["usable_trading_multiples"] == []
    assert "no valid EV/revenue, EV/EBITDA, or P/E multiple" in peer["valuation_exclusion_reason"]
    assert result["analysis"]["comparables"]["status"] == "unavailable"
    context = next(section for section in result["memo"]["sections"]
                   if section["heading"] == "Mandate and company context")
    assert "Comparable set used: no valuation-eligible peers." in context["content"]
    memo_path = tmp_path / next(item["name"] for item in result["artifacts"] if item["name"].endswith(".docx"))
    memo_text = "\n".join(paragraph.text for paragraph in Document(memo_path).paragraphs)
    assert peer["valuation_exclusion_reason"] in memo_text


def test_non_positive_peer_value_numerators_do_not_enter_comp_model(tmp_path: Path):
    provider = _provider(quote_time="2026-09-24")
    original = provider._overviews["AMD"]
    provider._overviews["AMD"] = replace(
        original,
        market_capitalization=0,
        metrics={**original.metrics, "ev_to_revenue": -5.0, "ev_to_ebitda": None},
    )
    result = run_company_analysis(
        {"primary_symbol": "NVDA", "comparison_symbols": ["AMD"],
         "artifacts": {"spreadsheet": False, "memo": False}},
        username="peer-value-user", run_id="peer-non-positive-value", provider=provider,
        artifact_directory=tmp_path,
        clock=lambda: datetime(2026, 9, 24, 12, tzinfo=timezone.utc),
    )
    peer = result["comparison"][0]
    assert peer["valuation_eligible"] is False
    assert peer["usable_trading_multiples"] == []
    assert peer["model_inputs"]["enterprise_value"] < 0
    assert result["analysis"]["comparables"]["status"] == "unavailable"
    assert "no valid EV/revenue, EV/EBITDA, or P/E multiple" in peer["valuation_exclusion_reason"]


def test_mismatched_earnings_and_statements_cannot_enter_primary_analysis(tmp_path: Path):
    provider = _provider()
    original_earnings = provider.get_company_earnings
    original_statements = provider.get_financial_statements
    provider.get_company_earnings = lambda symbol: replace(original_earnings(symbol), symbol="AMD")
    provider.get_financial_statements = lambda symbol, **kwargs: replace(
        original_statements(symbol, **kwargs), symbol="AMD",
    )
    result = run_company_analysis(
        {"primary_symbol": "NVDA", "comparison_symbols": ["AMD"],
         "artifacts": {"spreadsheet": False, "memo": False}},
        username="identity-user", run_id="wrong-financials", provider=provider,
        artifact_directory=tmp_path,
    )
    assert result["analysis"]["earnings"]["status"] == "fundamentals_only"
    assert result["analysis"]["financial_performance"]["status"] == "unavailable"
    assert result["analysis"]["dcf"]["status"] == "unavailable"
    assert sum("Financial-statement identity" in warning for warning in result["warnings"]) == 3
    assert any("Earnings identity" in warning for warning in result["warnings"])
    assert all(source["dataset"] not in {"INCOME_STATEMENT", "BALANCE_SHEET", "CASH_FLOW", "EARNINGS"}
               for source in result["sources"])


def test_superseded_run_discards_generated_artifacts(tmp_path: Path):
    def progress(step, message, percent, payload):
        if step == "complete":
            raise RuntimeError("run was superseded")

    with pytest.raises(RuntimeError, match="run was superseded"):
        run_company_analysis(
            {"primary_symbol": "NVDA", "artifacts": {"spreadsheet": True, "memo": True}},
            username="finance-user", run_id="abandoned-run", provider=_provider(),
            progress=progress, artifact_directory=tmp_path,
            clock=lambda: datetime(2026, 9, 24, 12, tzinfo=timezone.utc),
        )
    assert not list(tmp_path.iterdir())


def test_user_cash_flow_override_remains_explicitly_unverified(tmp_path: Path):
    result = run_company_analysis(
        {"primary_symbol": "NVDA", "assumptions": {"base_free_cash_flow": 400},
         "artifacts": {"spreadsheet": False, "memo": False}},
        username="finance-user", run_id="user-cash-flow", provider=_provider(),
        artifact_directory=tmp_path,
        clock=lambda: datetime(2026, 9, 24, 12, tzinfo=timezone.utc),
    )
    assert result["assumptions"]["base_free_cash_flow_basis"] == "user_supplied_unverified"
    assert result["analysis"]["dcf"]["inputs"]["cash_flow_basis"] == "user_supplied_unverified"
    assert result["analysis"]["valuation_summary"]["dcf_cash_flow_basis"] == "user_supplied_unverified"
    assert result["analysis"]["valuation_summary"]["dcf_evidence_status"] == "illustrative"
    risk = next(item for item in result["analysis"]["risks"] if item["title"] == "Illustrative DCF cash-flow basis")
    assert "user-supplied" in risk["evidence"]
    override_path = tmp_path / "override-valuation.xlsx"
    create_valuation_workbook(override_path, result)
    override_book = load_workbook(override_path)
    assert override_book["Summary"]["B10"].value == "User-supplied cash flow"
    assert "Not verified as unlevered; review after edits" == override_book["Summary"]["C10"].value


def test_company_workflow_executes_full_audited_flow_and_artifacts(tmp_path: Path):
    progress = []
    result = run_company_analysis(
        {
            "workflow": FINANCE_WORKFLOW,
            "primary_symbol": "nvda",
            "comparison_symbols": ["amd"],
            "goal": "Analyze NVIDIA, compare AMD, identify risks, and prepare a memo.",
            "assumptions": {
                "discount_rate": 0.10,
                "terminal_growth_rate": 0.03,
                "forecast_growth_rates": [0.12, 0.10, 0.08, 0.07, 0.06],
            },
            "artifacts": {"spreadsheet": True, "memo": True},
        },
        username="finance-user",
        run_id="run-123",
        provider=_provider(),
        progress=lambda step, message, percent, payload: progress.append(
            (step, message, percent, payload)
        ),
        artifact_directory=tmp_path,
        clock=lambda: datetime(2026, 9, 24, 12, tzinfo=timezone.utc),
    )

    assert result["status"] == "completed"
    assert result["workflow"] == FINANCE_WORKFLOW
    assert result["coverage"]["status"] == "limited"
    assert result["coverage"]["missing"] == ["current_market_comparison"]
    assert result["primary_symbol"] == "NVDA"
    assert result["comparison_symbols"] == ["AMD"]
    assert result["assumptions"]["base_free_cash_flow"] == 300.0
    assert result["assumptions"]["base_free_cash_flow_basis"] == "operating_cash_flow_less_capex_proxy"
    assert result["analysis"]["dcf"]["inputs"]["cash_flow_basis"] == "operating_cash_flow_less_capex_proxy"
    assert result["analysis"]["valuation_summary"]["dcf_evidence_status"] == "illustrative"
    assert any(risk["title"] == "Illustrative DCF cash-flow basis" for risk in result["analysis"]["risks"])
    valuation_memo = next(section for section in result["memo"]["sections"] if section["heading"] == "Valuation")
    assert any("not verified unlevered free cash flow" in line for line in valuation_memo["content"])
    assert result["assumptions"]["net_debt"] == -200.0
    assert result["analysis"]["dcf"]["calculation_trace"]
    assert result["analysis"]["comparables"]["outputs"]["comparables"]
    assert result["analysis"]["valuation_summary"]["market_price"] == 50.0
    assert result["analysis"]["risks"]
    assert result["analysis"]["earnings"]["status"] == "reported_history"
    assert result["analysis"]["news_events"]["status"] == "available"
    assert result["analysis"]["news_events"]["average_primary_sentiment"] == 0.25
    assert len(result["sources"]) >= 8
    assert len(result["artifacts"]) == 2
    assert all(len(str(item["sha256"])) == 64 for item in result["artifacts"])
    assert all(item["download"].startswith("/api/v1/finance/runs/run-123/artifacts/") for item in result["artifacts"])
    assert progress[0][0] == "validate"
    assert progress[-1][0] == "complete"
    assert progress[-1][2] == 100

    artifact_paths = [tmp_path / item["name"] for item in result["artifacts"]]
    assert all(path.is_file() and path.stat().st_size > 0 for path in artifact_paths)
    workbook_path = next(path for path in artifact_paths if path.suffix == ".xlsx")
    memo_path = next(path for path in artifact_paths if path.suffix == ".docx")
    workbook = load_workbook(workbook_path, data_only=False)
    assert set(workbook.sheetnames) == {
        "Summary",
        "Inputs",
        "DCF Model",
        "Sensitivity",
        "Comparable Companies",
        "Financials",
        "Audit Trail",
        "Sources",
    }
    assert workbook["DCF Model"]["C3"].value == "=IF(AND(ISNUMBER('Inputs'!B3),ISNUMBER('Inputs'!B8)),'Inputs'!B3*(1+B3),NA())"
    assert workbook["Inputs"]["E3"].value == '=IF(ISNUMBER(B3),"","Missing numeric input")'
    assert workbook["Inputs"]["E7"].value == '=IF(NOT(ISNUMBER(B7)),"Missing numeric input",IF(B7<=0,"Must be positive",""))'
    assert workbook["Summary"]["B6"].value.startswith("='DCF Model'!E")
    assert workbook["Summary"]["B10"].value == "Operating cash flow less capex"
    assert "Not verified unlevered FCF; review after edits" == workbook["Summary"]["C10"].value
    assert workbook["Summary"]["B8"].value is None  # Stale quote must not gain an upside calculation.
    assert "not current" in workbook["Summary"]["C4"].value
    assert "stale" in workbook["Summary"]["C8"].value.lower()
    assert workbook["Summary"]["A12"].value == "Market price (not current)"
    assert workbook["Summary"]["B13"].value == "=B6"
    assert workbook["Sensitivity"]["B3"].value.startswith("=IF(OR(NOT(ISNUMBER($A3)),NOT(ISNUMBER(B$2))")
    assert workbook["Sensitivity"]["A3"].value.startswith("=IF(ISNUMBER('Inputs'!$B$4),'Inputs'!$B$4+")
    assert workbook["Sensitivity"]["B2"].value.startswith("=IF(ISNUMBER('Inputs'!$B$5),'Inputs'!$B$5+")
    assert workbook["Summary"]["B8"].number_format == "0.0%"
    assert "$" not in workbook["Summary"]["B9"].number_format
    assert workbook["Comparable Companies"]["H2"].value == "Currency"
    assert workbook["Comparable Companies"]["H3"].value == "USD"
    comps = workbook["Comparable Companies"]
    assert comps["J2"].value == "EV/revenue"
    assert comps["M2"].value == "Input status"
    assert comps["J3"].value == '=IF(AND(ISNUMBER(D3),D3>0,ISNUMBER(E3),E3>0),D3/E3,"")'
    assert comps["K3"].value == '=IF(AND(ISNUMBER(D3),D3>0,ISNUMBER(F3),F3>0),D3/F3,"")'
    assert comps["L3"].value == '=IF(AND(ISNUMBER(C3),C3>0,ISNUMBER(G3),G3>0),C3/G3,"")'
    assert comps["J5"].value == '=IF(COUNT(J3:J3)>0,MEDIAN(J3:J3),"")'
    assert comps["J6"].value == result["analysis"]["comparables"]["inputs"]["target_financials"]["revenue"]
    assert comps["J7"].value == "=IF(AND(ISNUMBER(J5),ISNUMBER(J6),J6>0,ISNUMBER('Inputs'!B6)),J5*J6-'Inputs'!B6,\"\")"
    assert comps["J8"].value == '=IF(COUNT(J7:L7)>0,MEDIAN(J7:L7),NA())'
    assert comps["J9"].value == "=IF(AND(ISNUMBER(J8),ISNUMBER('Inputs'!B7),'Inputs'!B7>0),J8/'Inputs'!B7,NA())"
    assert comps.auto_filter.ref == "A2:M3"
    assert workbook["Summary"]["B7"].value == "='Comparable Companies'!J9"
    assert workbook["Audit Trail"].max_row > 3
    valid_price_result = {**result, "analysis": {**result["analysis"], "valuation_summary": {**result["analysis"]["valuation_summary"], "dcf_upside_downside": 0.2}}}
    valid_price_path = tmp_path / "valid-price-valuation.xlsx"
    create_valuation_workbook(valid_price_path, valid_price_result)
    valid_price_workbook = load_workbook(valid_price_path, data_only=False)
    assert valid_price_workbook["Summary"]["B8"].value == '=IF(AND(ISNUMBER(B5),B5>0,ISNUMBER(B6)),B6/B5-1,NA())'
    document = Document(memo_path)
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    assert "NVIDIA Corporation" in text
    assert "Comparable set used: AMD." in text
    assert "Important limitations" in text
    assert "Model calculation references" in text
    assert "analysis.dcf" in text
    beta_risk = next(item for item in result["analysis"]["risks"] if item["title"] == "Elevated market sensitivity")
    assert beta_risk["citation_ids"][0] in text
    assert any(beta_risk["citation_ids"][0] in cell.text for table in document.tables for row in table.rows for cell in row.cells)


def test_company_workflow_rejects_invalid_symbols_without_fetching(tmp_path: Path):
    try:
        run_company_analysis(
            {"primary_symbol": "bad symbol!"},
            username="finance-user",
            run_id="bad",
            provider=_provider(),
            artifact_directory=tmp_path,
        )
    except ValueError as exc:
        assert "primary_symbol" in str(exc)
    else:
        raise AssertionError("Invalid finance symbol was accepted")


def test_company_workflow_includes_sec_facts_as_separate_auditable_evidence(tmp_path: Path):
    provider = _provider()
    provider._overviews["NVDA"] = replace(provider._overviews["NVDA"], cik="1045810")
    calls = []

    def load_sec(**kwargs):
        calls.append(kwargs)
        return {
            "cik": "0001045810", "name": "NVIDIA Corporation",
            "facts": [{"concept": "NetIncomeLoss", "label": "Net income", "observations": [
                {"value": 300, "unit": "USD", "start": "2025-01-01", "end": "2025-12-31",
                 "form": "10-K", "filed": "2026-02-01", "accession": "0001045810-26-000001"},
            ]}],
            "source": {"url": "https://data.sec.gov/api/xbrl/companyfacts/CIK0001045810.json",
                       "title": "SEC EDGAR company facts", "retrieved_at": "2026-09-23T00:00:00+00:00",
                       "response_sha256": "a" * 64},
            "limitations": ["Filing facts require period reconciliation."],
        }

    result = run_company_analysis(
        {"primary_symbol": "NVDA", "artifacts": {"spreadsheet": False, "memo": False}},
        username="finance-user", run_id="sec-evidence", provider=provider,
        sec_facts_loader=load_sec, artifact_directory=tmp_path,
    )
    assert calls and calls[0]["cik"] == "1045810"
    assert result["company"]["sec_facts"]["facts"][0]["observations"][0]["accession"]
    assert any(source.get("response_sha256") == "a" * 64 for source in result["sources"])
    assert any(section["heading"] == "SEC filing cross-check" for section in result["memo"]["sections"])
    assert result["analysis"]["dcf"]["outputs"]["base_case"]


def test_sec_outage_does_not_replace_or_abort_company_valuation(tmp_path: Path):
    provider = _provider()
    provider._overviews["NVDA"] = replace(provider._overviews["NVDA"], cik="1045810")

    def unavailable(**kwargs):
        raise RuntimeError("SEC unavailable")

    result = run_company_analysis(
        {"primary_symbol": "NVDA", "artifacts": {"spreadsheet": False, "memo": False}},
        username="finance-user", run_id="sec-outage", provider=provider,
        sec_facts_loader=unavailable, artifact_directory=tmp_path,
    )
    assert result["status"] == "completed"
    assert result["company"]["sec_facts"] is None
    assert any("SEC XBRL cross-check unavailable" in warning for warning in result["warnings"])
    assert result["analysis"]["dcf"]["outputs"]["base_case"]


def test_sec_partial_statements_fill_missing_provider_periods_with_traced_model(tmp_path: Path):
    provider = _provider()
    provider._overviews["NVDA"] = replace(provider._overviews["NVDA"], cik="1045810")
    provider._financials.pop("NVDA")
    accession = "0001045810-26-000001"
    url = "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000001/"

    def observation(value, start):
        return {"value": value, "unit": "USD", "start": start, "end": "2025-12-31",
                "filed": "2026-02-01", "form": "10-K", "accession": accession, "filing_url": url}

    def load_sec(**kwargs):
        concepts = {
            "RevenueFromContractWithCustomerExcludingAssessedTax": [observation(1200, "2025-01-01")],
            "NetIncomeLoss": [observation(300, "2025-01-01")],
            "NetCashProvidedByUsedInOperatingActivities": [
                observation(350, "2025-01-01"),
                {**observation(999, "2025-01-01"), "accession": "0001045810-26-000002", "filed": "2026-10-01"},
            ],
            "PaymentsToAcquirePropertyPlantAndEquipment": [observation(50, "2025-01-01")],
            "CashAndCashEquivalentsAtCarryingValue": [observation(100, None)],
            "LongTermDebtNoncurrent": [observation(80, None)],
            "LongTermDebtCurrent": [observation(20, None)],
        }
        return {"cik": "0001045810", "facts": [
            {"concept": concept, "observations": rows} for concept, rows in concepts.items()
        ], "source": {"url": "https://data.sec.gov/api/xbrl/companyfacts/CIK0001045810.json",
                      "title": "SEC EDGAR company facts", "retrieved_at": "2026-09-23T00:00:00+00:00",
                      "response_sha256": "b" * 64}, "limitations": []}

    result = run_company_analysis(
        {"primary_symbol": "NVDA", "artifacts": {"spreadsheet": True, "memo": True}},
        username="finance-user", run_id="sec-fallback", provider=provider,
        sec_facts_loader=load_sec, artifact_directory=tmp_path,
        clock=lambda: datetime(2026, 9, 28, 12, tzinfo=timezone.utc),
    )
    summary = result["company"]["financials_summary"]
    assert summary["derived"]["free_cash_flow"] == 300
    assert summary["derived"]["net_debt"] == 0
    assert summary["annual_cash_flow"]["source_accession"] == accession
    assert accession in result["assumptions"]["base_free_cash_flow_source"]
    assert accession in result["assumptions"]["net_debt_source"]
    assert result["analysis"]["dcf"]["outputs"]["base_case"]
    assert any("SEC-derived partial" in warning for warning in result["warnings"])
    assert any("Excluded 1 SEC fact observations" in warning for warning in result["warnings"])
    workbook_path = next(tmp_path / item["name"] for item in result["artifacts"] if item["name"].endswith(".xlsx"))
    workbook = load_workbook(workbook_path, data_only=False)
    source_rows = list(workbook["Financials"].values)
    assert any(row[7] == accession and row[8] == url for row in source_rows if len(row) >= 9)


def test_matching_period_sec_differences_are_traced_without_replacing_provider_inputs(tmp_path: Path):
    provider = _provider(quote_time="2026-09-28")
    provider._overviews["NVDA"] = replace(provider._overviews["NVDA"], cik="1045810")
    accession = "0001045810-26-000001"
    filing_url = "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000001/"

    def observation(value):
        return {"value": value, "unit": "USD", "start": "2025-01-01", "end": "2025-12-31",
                "filed": "2026-02-01", "form": "10-K", "accession": accession, "filing_url": filing_url}

    def load_sec(**kwargs):
        return {"cik": "0001045810", "facts": [
            {"concept": "RevenueFromContractWithCustomerExcludingAssessedTax", "observations": [observation(1200)]},
            {"concept": "NetIncomeLoss", "observations": [observation(250)]},
            {"concept": "NetCashProvidedByUsedInOperatingActivities", "observations": [observation(300)]},
        ], "source": {"url": "https://data.sec.gov/api/xbrl/companyfacts/CIK0001045810.json",
                      "title": "SEC EDGAR company facts", "retrieved_at": "2026-09-23T00:00:00+00:00",
                      "response_sha256": "d" * 64}, "limitations": []}

    result = run_company_analysis(
        {"primary_symbol": "NVDA", "comparison_symbols": ["AMD"],
         "artifacts": {"spreadsheet": False, "memo": False}},
        username="finance-user", run_id="sec-difference", provider=provider,
        sec_facts_loader=load_sec, artifact_directory=tmp_path,
        clock=lambda: datetime(2026, 9, 28, 12, tzinfo=timezone.utc),
    )
    checks = result["analysis"]["statement_cross_checks"]
    assert len(checks) == 3
    assert next(item for item in checks if item["metric"] == "total_revenue")["status"] == "within_5_pct_screen"
    net_income = next(item for item in checks if item["metric"] == "net_income")
    assert net_income["difference_percent"] == 0.2
    assert net_income["sec_accession"] == accession
    assert net_income["sec_filing_url"] == filing_url
    assert net_income["sec_source_id"] in {source["citation_id"] for source in result["sources"]}
    assert result["company"]["financials_summary"]["annual_income_statement"]["values"]["net_income"] == 300
    valuation = result["analysis"]["valuation_summary"]
    assert valuation["price_comparison_status"] == "available"
    assert valuation["dcf_value_per_share"] is not None
    assert valuation["dcf_upside_downside"] is None
    assert valuation["comps_upside_downside"] is not None
    assert "SEC filing differs" in valuation["dcf_source_conflict_reason"]
    assert any(item["title"] == "Provider and SEC statement difference" for item in result["analysis"]["risks"])
    assert any("differ by more than 5%" in warning for warning in result["warnings"])
    sec_section = next(section for section in result["memo"]["sections"] if section["heading"] == "SEC filing cross-check")
    assert any("primary provider 300" in line for line in sec_section["content"])
    assert valuation["dcf_source_conflict_reason"] in result["memo"]["summary"]


def test_newer_sec_period_supplements_older_provider_period_without_overwriting_it(tmp_path: Path):
    provider = _provider()
    provider._overviews["NVDA"] = replace(provider._overviews["NVDA"], cik="1045810")
    accession = "0001045810-26-000020"

    def observation(value, *, start=None, end="2026-06-30", filed="2026-08-15"):
        return {"value": value, "unit": "USD", "start": start, "end": end,
                "filed": filed, "form": "10-K", "accession": accession,
                "filing_url": "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000020/"}

    def load_sec(**kwargs):
        return {"cik": "0001045810", "facts": [
            {"concept": "NetCashProvidedByUsedInOperatingActivities", "observations": [
                observation(600, start="2025-07-01"),
                observation(999, start="2025-01-01", end="2025-12-31"),
            ]},
            {"concept": "PaymentsToAcquirePropertyPlantAndEquipment", "observations": [
                observation(100, start="2025-07-01"),
                observation(1, start="2025-01-01", end="2025-12-31"),
            ]},
            {"concept": "CashAndCashEquivalentsAtCarryingValue", "observations": [observation(200)]},
            {"concept": "LongTermDebtNoncurrent", "observations": [observation(120)]},
            {"concept": "LongTermDebtCurrent", "observations": [observation(0)]},
        ], "source": {"url": "https://data.sec.gov/api/xbrl/companyfacts/CIK0001045810.json",
                      "title": "SEC EDGAR company facts", "retrieved_at": "2026-09-23T00:00:00+00:00",
                      "response_sha256": "e" * 64}, "limitations": []}

    result = run_company_analysis(
        {"primary_symbol": "NVDA", "artifacts": {"spreadsheet": False, "memo": False}},
        username="finance-user", run_id="sec-newer-period", provider=provider,
        sec_facts_loader=load_sec, artifact_directory=tmp_path,
        clock=lambda: datetime(2026, 9, 28, 12, tzinfo=timezone.utc),
    )
    summary = result["company"]["financials_summary"]
    assert summary["annual_cash_flow"]["fiscal_date_ending"] == "2026-06-30"
    assert summary["annual_cash_flow"]["source_provider"] == "sec_edgar"
    assert summary["derived"]["free_cash_flow"] == 500
    assert summary["derived"]["net_debt"] == -80
    assert result["assumptions"]["base_free_cash_flow"] == 500
    assert result["analysis"]["dcf"]["outputs"]["base_case"]
    older = [row for row in summary["cash_flow"] if row["fiscal_date_ending"] == "2025-12-31"]
    assert len(older) == 1
    assert older[0]["values"]["operating_cashflow"] == 350
    assert "source_provider" not in older[0]
    assert any("reporting periods absent from the primary provider" in warning for warning in result["warnings"])
    assert next(source for source in result["sources"] if source.get("dataset") == "companyfacts")["as_of"] == "2026-06-30"


def test_complete_sec_filing_replaces_incomplete_same_period_provider_report(tmp_path: Path):
    provider = _provider()
    provider._overviews["NVDA"] = replace(provider._overviews["NVDA"], cik="1045810")
    original = provider._financials["NVDA"]
    provider._financials["NVDA"] = replace(
        original,
        cash_flow=(replace(original.cash_flow[0], values={"operating_cashflow": 350.0}),),
        balance_sheet=(replace(original.balance_sheet[0], values={"total_debt": 100.0}),),
    )
    accession = "0001045810-26-000030"

    def observation(value, start=None):
        return {"value": value, "unit": "USD", "start": start, "end": "2025-12-31",
                "filed": "2026-02-01", "form": "10-K", "accession": accession,
                "filing_url": "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000030/"}

    def load_sec(**kwargs):
        return {"cik": "0001045810", "facts": [
            {"concept": "NetCashProvidedByUsedInOperatingActivities", "observations": [observation(350, "2025-01-01")]},
            {"concept": "PaymentsToAcquirePropertyPlantAndEquipment", "observations": [observation(50, "2025-01-01")]},
            {"concept": "CashAndCashEquivalentsAtCarryingValue", "observations": [observation(100)]},
            {"concept": "LongTermDebtNoncurrent", "observations": [observation(80)]},
            {"concept": "LongTermDebtCurrent", "observations": [observation(20)]},
        ], "source": {"url": "https://data.sec.gov/api/xbrl/companyfacts/CIK0001045810.json",
                      "title": "SEC EDGAR company facts", "retrieved_at": "2026-09-23T00:00:00+00:00",
                      "response_sha256": "f" * 64}, "limitations": []}

    result = run_company_analysis(
        {"primary_symbol": "NVDA", "artifacts": {"spreadsheet": False, "memo": False}},
        username="finance-user", run_id="sec-same-period", provider=provider,
        sec_facts_loader=load_sec, artifact_directory=tmp_path,
        clock=lambda: datetime(2026, 9, 28, 12, tzinfo=timezone.utc),
    )
    summary = result["company"]["financials_summary"]
    assert summary["annual_cash_flow"]["source_accession"] == accession
    assert summary["latest_balance_sheet"]["source_accession"] == accession
    assert summary["derived"]["free_cash_flow"] == 300
    assert summary["derived"]["net_debt"] == 0
    assert result["analysis"]["dcf"]["outputs"]["base_case"]
    assert any("provider report lacked complete valuation inputs" in warning for warning in result["warnings"])


def test_sec_fallback_refuses_uncited_or_untrusted_facts(tmp_path: Path):
    provider = _provider()
    provider._overviews["NVDA"] = replace(provider._overviews["NVDA"], cik="1045810")
    provider._financials.pop("NVDA")
    result = run_company_analysis(
        {"primary_symbol": "NVDA", "artifacts": {"spreadsheet": False, "memo": False}},
        username="finance-user", run_id="uncited-sec", provider=provider,
        sec_facts_loader=lambda **kwargs: {"cik": "0001045810", "facts": [{"concept": "NetCashProvidedByUsedInOperatingActivities",
                                                     "observations": [{"value": 999}]}],
                                          "source": {"url": "https://attacker.invalid/facts",
                                                     "response_sha256": "c" * 64}},
        artifact_directory=tmp_path,
    )
    assert result["company"]["sec_facts"] is None
    assert result["company"]["financials_summary"]["annual_cash_flow"] is None
    assert result["analysis"]["dcf"]["status"] == "unavailable"
    assert any("verifiable source metadata" in warning for warning in result["warnings"])


@pytest.mark.parametrize("returned_cik", [None, "0000000001"])
def test_sec_company_identity_must_match_primary_before_fallback(tmp_path: Path, returned_cik: str | None):
    provider = _provider()
    provider._overviews["NVDA"] = replace(provider._overviews["NVDA"], cik="1045810")
    provider._financials.pop("NVDA")

    def load_sec(**kwargs):
        accession = "0001045810-26-000040"
        observations = [
            {"value": value, "unit": "USD", "start": "2025-01-01", "end": "2025-12-31",
             "filed": "2026-02-01", "form": "10-K", "accession": accession,
             "filing_url": "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000040/"}
            for value in (350, 50)
        ]
        return {"cik": returned_cik, "facts": [
            {"concept": "NetCashProvidedByUsedInOperatingActivities", "observations": [observations[0]]},
            {"concept": "PaymentsToAcquirePropertyPlantAndEquipment", "observations": [observations[1]]},
        ], "source": {"url": "https://data.sec.gov/api/xbrl/companyfacts/CIK0001045810.json",
                      "title": "SEC EDGAR company facts", "retrieved_at": "2026-09-23T00:00:00+00:00",
                      "response_sha256": "a" * 64}, "limitations": []}

    result = run_company_analysis(
        {"primary_symbol": "NVDA", "artifacts": {"spreadsheet": False, "memo": False}},
        username="finance-user", run_id="sec-wrong-company", provider=provider,
        sec_facts_loader=load_sec, artifact_directory=tmp_path,
        clock=lambda: datetime(2026, 9, 28, 12, tzinfo=timezone.utc),
    )
    assert result["company"]["sec_facts"] is None
    assert result["company"]["financials_summary"]["annual_cash_flow"] is None
    assert result["analysis"]["dcf"]["status"] == "unavailable"
    assert not any(source.get("dataset") == "companyfacts" for source in result["sources"])
    assert any("SEC XBRL company identity did not match" in warning for warning in result["warnings"])


def test_future_filed_sec_cash_flow_cannot_create_a_dcf(tmp_path: Path):
    provider = _provider()
    provider._overviews["NVDA"] = replace(provider._overviews["NVDA"], cik="1045810")
    provider._financials.pop("NVDA")
    accession = "0001045810-26-000002"

    def load_sec(**kwargs):
        observations = [
            {"value": value, "unit": "USD", "start": "2025-01-01", "end": "2025-12-31",
             "filed": "2026-10-01", "form": "10-K", "accession": accession,
             "filing_url": "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000002/"}
            for value in (350, 50)
        ]
        return {"cik": "0001045810", "facts": [
            {"concept": "NetCashProvidedByUsedInOperatingActivities", "observations": [observations[0]]},
            {"concept": "PaymentsToAcquirePropertyPlantAndEquipment", "observations": [observations[1]]},
        ], "source": {"url": "https://data.sec.gov/api/xbrl/companyfacts/CIK0001045810.json",
                      "title": "SEC EDGAR company facts", "retrieved_at": "2026-09-23T00:00:00+00:00",
                      "response_sha256": "d" * 64}, "limitations": []}

    result = run_company_analysis(
        {"primary_symbol": "NVDA", "artifacts": {"spreadsheet": False, "memo": False}},
        username="finance-user", run_id="future-sec", provider=provider,
        sec_facts_loader=load_sec, artifact_directory=tmp_path,
        clock=lambda: datetime(2026, 9, 28, 12, tzinfo=timezone.utc),
    )
    assert result["company"]["financials_summary"]["annual_cash_flow"] is None
    assert result["analysis"]["dcf"]["status"] == "unavailable"
    assert result["analysis"]["valuation_summary"]["dcf_value_per_share"] is None
    assert any("Excluded 2 SEC fact observations" in warning for warning in result["warnings"])
    assert next(source for source in result["sources"] if source.get("dataset") == "companyfacts")["as_of"] is None
