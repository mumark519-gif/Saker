"""End-to-end, auditable Falcon Finance company-analysis workflow."""

from __future__ import annotations

import hashlib
import logging
import math
import re
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.core.settings import settings
from app.finance.artifacts import create_finance_artifacts, discard_finance_artifacts
from app.finance.data import (
    FinanceDataAuthenticationError,
    FinanceDataError,
    FinanceDataProvider,
    FinanceDataRateLimitError,
    FinanceDataUpstreamError,
    FinanceDataValidationError,
    StatementType,
    create_finance_data_provider,
)
from app.finance.data.sec_edgar import SEC_MODEL_CONCEPTS, company_facts
from app.finance.data.sec_statements import partial_statements_from_facts
from app.finance.monitoring import StaleFinanceObservation, require_fresh_observation
from app.finance.valuation import calculate_trading_multiples, comparable_company_valuation, discounted_cash_flow
from app.services.artifact_storage import user_artifact_root

FINANCE_WORKFLOW = "finance.company_analysis"
_logger = logging.getLogger(__name__)
FINANCE_WORKFLOW_CONTRACT_VERSION = "1.0"
NEWS_SENTIMENT_WINDOW_DAYS = 30
FUNDAMENTALS_MAX_AGE_DAYS = 210
_SYMBOL = re.compile(r"^[A-Z0-9][A-Z0-9.\-_:]{0,31}$")
ProgressCallback = Callable[[str, str, int, Mapping[str, Any] | None], None]


def run_company_analysis(
    input_data: Mapping[str, Any],
    *,
    username: str,
    run_id: str,
    provider: FinanceDataProvider | None = None,
    progress: ProgressCallback | None = None,
    artifact_directory: Path | None = None,
    sec_facts_loader: Callable[..., dict[str, Any]] | None = None,
    clock: Callable[[], datetime] | None = None,
) -> dict[str, Any]:
    """Execute a company research, valuation, comparison, and memo workflow.

    The workflow does not invent live values. Every market or statement value
    comes from the configured provider, while assumptions are labeled as user
    supplied, derived, or explicit Falcon defaults in the persisted output.
    """

    primary_symbol = _normalize_symbol(input_data.get("primary_symbol"), "primary_symbol")
    comparison_symbols = _normalize_comparisons(input_data.get("comparison_symbols"), primary_symbol)
    goal = str(input_data.get("goal") or f"Analyze and value {primary_symbol}.").strip()
    if not goal:
        raise ValueError("A finance workflow goal is required.")
    raw_assumptions = input_data.get("assumptions") or {}
    if not isinstance(raw_assumptions, Mapping):
        raise ValueError("assumptions must be an object.")
    raw_artifacts = input_data.get("artifacts") or {}
    if not isinstance(raw_artifacts, Mapping):
        raise ValueError("artifacts must be an object.")
    generated_at = (clock or (lambda: datetime.now(timezone.utc)))()
    if generated_at.tzinfo is None:
        raise ValueError("Finance workflow clock must return a timezone-aware datetime.")
    generated_at = generated_at.astimezone(timezone.utc)

    data_provider = provider or create_finance_data_provider()
    if not data_provider.available():
        raise RuntimeError(
            f"The configured finance provider '{data_provider.name}' is unavailable. "
            "Configure its credentials before starting a live company-analysis run."
        )

    warnings: list[str] = []
    _emit(progress, "validate", "Validated the company-analysis request and data connection.", 5)

    _emit(progress, "primary_data", f"Loading market and fundamental data for {primary_symbol}.", 12)
    overview_record = data_provider.get_company_overview(primary_symbol)
    if overview_record.symbol.upper() != primary_symbol:
        raise FinanceDataUpstreamError("Company overview identity did not match the requested primary ticker.")
    overview = overview_record.to_dict()
    sources: list[dict[str, Any]] = [item.to_dict() for item in overview_record.citations]

    quote: dict[str, Any] | None = None
    try:
        quote_record = data_provider.get_quote(primary_symbol)
        if quote_record.symbol.upper() != primary_symbol:
            raise FinanceDataValidationError("Market quote identity did not match the requested ticker.")
        quote = quote_record.to_dict()
        sources.extend(item.to_dict() for item in quote_record.citations)
        if not quote.get("currency"):
            try:
                listing = data_provider.get_symbol_listing(primary_symbol)
                if listing.symbol != primary_symbol:
                    raise ValueError("Symbol-search listing identity did not match the requested ticker.")
                quote["currency"] = listing.currency
                quote["currency_source"] = "exact_symbol_search"
                sources.extend(item.to_dict() for item in listing.citations)
            except (FinanceDataAuthenticationError, FinanceDataRateLimitError):
                raise
            except (FinanceDataError, ValueError) as exc:
                warnings.append(f"Market quote currency could not be verified for {primary_symbol}: {exc}")
        if quote_record.price_type != "realtime":
            warnings.append(
                f"{primary_symbol} quote is labeled '{quote_record.price_type}', not real-time."
            )
    except (FinanceDataAuthenticationError, FinanceDataRateLimitError):
        raise
    except FinanceDataError as exc:
        warnings.append(f"Market quote unavailable for {primary_symbol}: {exc}")

    statements, statement_sources, statement_warnings = _load_statements(
        data_provider, primary_symbol
    )
    provider_statements = {name: list(reports) for name, reports in statements.items()}
    sources.extend(statement_sources)
    warnings.extend(statement_warnings)
    sec_facts: dict[str, Any] | None = None
    statement_cross_checks: list[dict[str, Any]] = []
    company_cik = str(overview.get("cik") or "").strip()
    should_load_sec = sec_facts_loader is not None or (settings.env != "testing" and bool(settings.sec_edgar_user_agent))
    if company_cik and should_load_sec:
        try:
            loader = sec_facts_loader or company_facts
            sec_facts = loader(cik=company_cik, user_agent=settings.sec_edgar_user_agent,
                               base_url=settings.sec_edgar_base_url, timeout=settings.finance_data_timeout,
                               concepts=SEC_MODEL_CONCEPTS, limit_per_concept=20)
            sec_source = sec_facts.get("source") or {}
            expected_url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{company_cik.zfill(10)}.json"
            if str(sec_facts.get("cik") or "").strip().zfill(10) != company_cik.zfill(10):
                raise RuntimeError("SEC XBRL company identity did not match the requested company")
            if (sec_source.get("url") != expected_url
                    or not re.fullmatch(r"[0-9a-f]{64}", str(sec_source.get("response_sha256") or ""))):
                raise RuntimeError("SEC XBRL response lacks verifiable source metadata")
            sec_statements, sec_warnings = partial_statements_from_facts(sec_facts, as_of=generated_at.date())
            warnings.extend(sec_warnings)
            statement_cross_checks = _statement_cross_checks(
                provider_statements, sec_statements, statement_sources, data_provider.name,
                "sec-facts-" + sec_source["response_sha256"][:16],
            )
            if any(check["status"] == "difference_over_5_pct" for check in statement_cross_checks):
                warnings.append("Primary-provider and SEC facts differ by more than 5% for at least one matching-period metric; inspect the filing contexts before relying on valuation inputs.")
            for statement_name, reports in sec_statements.items():
                existing_periods = {
                    (item.get("period_type"), item.get("fiscal_date_ending")): index
                    for index, item in enumerate(statements[statement_name])
                }
                added_types: set[str] = set()
                replaced_types: set[str] = set()
                for report in reports:
                    period_type = report["period_type"]
                    key = (period_type, report["fiscal_date_ending"])
                    existing_index = existing_periods.get(key)
                    if existing_index is None:
                        existing_periods[key] = len(statements[statement_name])
                        statements[statement_name].append(report)
                        added_types.add(period_type)
                    elif (statement_name in {"cash_flow", "balance_sheet"}
                          and not _report_has_valuation_inputs(statement_name, statements[statement_name][existing_index])
                          and _report_has_valuation_inputs(statement_name, report)):
                        # Choose one whole accession-backed report; never splice
                        # individual SEC fields into the provider's filing.
                        statements[statement_name][existing_index] = report
                        replaced_types.add(period_type)
                for period_type in ("annual", "quarterly"):
                    if period_type in added_types:
                        warnings.append(
                            f"{statement_name.replace('_', ' ').title()} {period_type} reporting periods absent from the primary provider use SEC-derived partial US-GAAP facts. "
                            "Verify filing context, missing tags and accounting adjustments before relying on this model."
                        )
                    if period_type in replaced_types:
                        warnings.append(
                            f"{statement_name.replace('_', ' ').title()} {period_type} provider report lacked complete valuation inputs for its fiscal period; "
                            "a whole SEC-derived partial report from one filing was used instead. Verify the filing before relying on the model."
                        )
            eligible_periods = [
                report["fiscal_date_ending"]
                for reports in sec_statements.values() for report in reports
            ]
            sources.append({
                "citation_id": "sec-facts-" + sec_source["response_sha256"][:16],
                "provider": "sec_edgar", "dataset": "companyfacts", "title": sec_source.get("title"),
                "url": sec_source["url"], "retrieved_at": sec_source.get("retrieved_at"),
                "as_of": max(eligible_periods) if eligible_periods else None,
                "response_sha256": sec_source["response_sha256"],
                "parameters": {"cik": sec_facts.get("cik")},
                "notes": [f"Response SHA-256: {sec_source['response_sha256']}", *(sec_facts.get("limitations") or [])],
            })
        except (RuntimeError, ValueError) as exc:
            sec_facts = None
            warnings.append(f"SEC XBRL cross-check unavailable: {exc}")
    financials_summary = _financials_summary(statements)
    financial_performance = _financial_performance(financials_summary, sources, primary_symbol)
    if (financials_summary.get("annual_cash_flow") or {}).get("source_provider") == "sec_edgar":
        warnings.append("DCF cash-flow proxy uses SEC-derived partial cash-flow facts; it is not a verified unlevered free-cash-flow measure.")
    earnings_data: dict[str, Any] | None = None
    try:
        earnings_record = data_provider.get_company_earnings(primary_symbol)
        if earnings_record.symbol.upper() != primary_symbol:
            raise FinanceDataUpstreamError("Earnings identity did not match the requested primary ticker.")
        earnings_data = earnings_record.to_dict()
        sources.extend(item.to_dict() for item in earnings_record.citations)
    except (FinanceDataAuthenticationError, FinanceDataRateLimitError):
        raise
    except FinanceDataError as exc:
        warnings.append(f"Detailed earnings history unavailable for {primary_symbol}: {exc}")
    _emit(
        progress,
        "primary_data",
        f"Loaded {primary_symbol} company data and available financial statements.",
        30,
        {"symbol": primary_symbol, "source_count": len(sources)},
    )

    _emit(progress, "comparables", "Loading comparable-company fundamentals.", 38)
    comparison: list[dict[str, Any]] = []
    comparable_inputs: list[dict[str, Any]] = []
    for index, symbol in enumerate(comparison_symbols):
        try:
            peer_record = data_provider.get_company_overview(symbol)
            if peer_record.symbol.upper() != symbol:
                raise FinanceDataUpstreamError("Comparable overview identity did not match the requested ticker.")
            peer = peer_record.to_dict()
            peer_sources = [item.to_dict() for item in peer_record.citations]
            sources.extend(peer_sources)
            model_input, model_warnings = _comparable_input(peer)
            warnings.extend(f"{symbol}: {message}" for message in model_warnings)
            model_input["name"] = symbol
            trading_multiples = calculate_trading_multiples(model_input)["outputs"]["multiples"]
            usable_multiples = [name for name, value in trading_multiples.items() if value is not None]
            reported_period = peer.get("latest_quarter")
            peer_age = _reported_age_days(reported_period, generated_at)
            current_period = peer_age is not None and 0 <= peer_age <= FUNDAMENTALS_MAX_AGE_DAYS
            valuation_eligible = current_period and bool(usable_multiples)
            exclusion_reason = None
            if valuation_eligible:
                comparable_inputs.append(model_input)
            else:
                if not current_period:
                    exclusion_reason = (
                        f"{symbol} was excluded from comparable-company valuation because overview reporting period "
                        f"{reported_period or 'unavailable'} is missing, future-dated, or older than "
                        f"{FUNDAMENTALS_MAX_AGE_DAYS} days. Its sourced metrics remain visible for inspection."
                    )
                else:
                    exclusion_reason = (
                        f"{symbol} was excluded from comparable-company valuation because no valid "
                        "EV/revenue, EV/EBITDA, or P/E multiple can be calculated from its sourced inputs. "
                        "Its sourced metrics remain visible for inspection."
                    )
                warnings.append(exclusion_reason)
            comparison.append(
                {
                    "symbol": symbol,
                    "name": peer.get("name"),
                    "overview": peer,
                    "model_inputs": model_input,
                    "usable_trading_multiples": usable_multiples,
                    "valuation_eligible": valuation_eligible,
                    "valuation_exclusion_reason": exclusion_reason,
                    "source": peer_sources[0] if peer_sources else None,
                }
            )
        except (FinanceDataAuthenticationError, FinanceDataRateLimitError):
            raise
        except FinanceDataError as exc:
            warnings.append(f"Comparable {symbol} was skipped because its data could not be loaded: {exc}")
        _emit(
            progress,
            "comparables",
            f"Processed comparable {index + 1} of {len(comparison_symbols)}.",
            38 + round(14 * (index + 1) / max(1, len(comparison_symbols))),
            {"symbol": symbol},
        )

    news_data: dict[str, Any] | None = None
    try:
        news_record = data_provider.get_news(
            [primary_symbol, *comparison_symbols], limit=25
        )
        news_data = news_record.to_dict()
        sources.extend(item.to_dict() for item in news_record.citations)
        sources.extend(_news_article_sources(news_data, retrieved_at=datetime.now(timezone.utc).isoformat()))
    except (FinanceDataAuthenticationError, FinanceDataRateLimitError):
        raise
    except FinanceDataError as exc:
        warnings.append(f"News and event feed unavailable: {exc}")

    assumptions = _resolve_assumptions(
        raw_assumptions, overview, financials_summary, generated_at=generated_at,
    )
    if (assumptions["base_free_cash_flow_basis"] == "operating_cash_flow_less_capex_proxy"
            and assumptions["base_free_cash_flow"] is not None):
        warnings.append("DCF uses annual operating cash flow less capital expenditures as a cash-flow proxy, not verified unlevered free cash flow. Review financing, tax and accounting adjustments before relying on enterprise value.")
    warnings.extend(assumptions["valuation_input_issues"])
    _, target_warnings = _comparable_input(overview)
    warnings.extend(f"{primary_symbol}: {message}" for message in target_warnings)
    _emit(progress, "valuation", "Running DCF scenarios and comparable-company valuation.", 58)
    dcf: dict[str, Any]
    dcf_issues = list(assumptions["valuation_input_issues"])
    if assumptions["base_free_cash_flow"] is None:
        dcf_issues.append("Annual free cash flow was not available in the valuation currency and no usable override was supplied. Quarterly cash flow is not treated as an annual amount.")
    if dcf_issues:
        dcf = {
            "status": "unavailable",
            "reason": " ".join(_unique(dcf_issues)),
        }
        warnings.append(dcf["reason"])
    else:
        bull_discount = max(
            assumptions["terminal_growth_rate"] + 0.01,
            assumptions["discount_rate"] - 0.01,
        )
        bull_terminal = min(
            assumptions["terminal_growth_rate"] + 0.005,
            bull_discount - 0.005,
        )
        dcf = discounted_cash_flow(
            base_free_cash_flow=assumptions["base_free_cash_flow"],
            cash_flow_basis=assumptions["base_free_cash_flow_basis"],
            growth_rates=assumptions["forecast_growth_rates"],
            discount_rate=assumptions["discount_rate"],
            terminal_growth_rate=assumptions["terminal_growth_rate"],
            net_debt=assumptions["net_debt"],
            shares_outstanding=assumptions["shares_outstanding"],
            scenarios={
                "bull": {
                    "growth_rate_adjustment": 0.02,
                    "discount_rate": bull_discount,
                    "terminal_growth_rate": bull_terminal,
                },
                "bear": {
                    "growth_rate_adjustment": -0.02,
                    "discount_rate_adjustment": 0.01,
                    "terminal_growth_rate_adjustment": -0.005,
                },
            },
        )
        warnings.extend(str(item) for item in dcf.get("warnings", []))

    target_inputs = _target_comparable_input(overview, financials_summary, assumptions)
    primary_overview_age = _reported_age_days(overview.get("latest_quarter"), generated_at)
    primary_overview_current = (
        primary_overview_age is not None and 0 <= primary_overview_age <= FUNDAMENTALS_MAX_AGE_DAYS
    )
    if (primary_overview_current and comparable_inputs and assumptions["currency"]
            and assumptions["net_debt"] is not None):
        comparables = comparable_company_valuation(
            target_financials=target_inputs,
            comparable_companies=comparable_inputs,
        )
        warnings.extend(str(item) for item in comparables.get("warnings", []))
    else:
        if not primary_overview_current:
            reason = (
                f"Comparable-company valuation requires current target overview fundamentals; "
                f"the reported quarter is {overview.get('latest_quarter') or 'unavailable'} "
                f"and must be within {FUNDAMENTALS_MAX_AGE_DAYS} days of the run."
            )
        elif comparable_inputs:
            reason = "Comparable-company equity valuation requires a known target currency and complete net debt in that currency. Sourced peer fundamentals remain available."
        else:
            reason = "No current eligible comparable companies were supplied or returned by the data provider."
        comparables = {
            "status": "unavailable",
            "reason": reason,
        }
        warnings.append(comparables["reason"])

    valuation_summary = _valuation_summary(
        quote, dcf, comparables, assumptions["currency"],
        fundamentals_as_of=overview.get("latest_quarter"), generated_at=generated_at,
        dcf_cash_flow_basis=assumptions["base_free_cash_flow_basis"],
    )
    model_cash_flow = financials_summary.get("annual_cash_flow") or {}
    conflicting_cash_flow = [check for check in statement_cross_checks
                             if check["status"] == "difference_over_5_pct"
                             and check["statement_type"] == "cash_flow"
                             and check["period_type"] == "annual"
                             and check["period_end"] == model_cash_flow.get("fiscal_date_ending")
                             and check["metric"] in {"operating_cashflow", "capital_expenditures"}]
    if (assumptions["base_free_cash_flow_basis"] == "operating_cash_flow_less_capex_proxy"
            and model_cash_flow.get("source_provider") != "sec_edgar" and conflicting_cash_flow):
        valuation_summary["dcf_upside_downside"] = None
        valuation_summary["dcf_source_conflict_reason"] = (
            "DCF upside/downside was withheld because a same-period SEC filing differs by more than 5% "
            "from the primary-provider cash-flow input. Review the linked accession and accounting context."
        )
        warnings.append(valuation_summary["dcf_source_conflict_reason"])
    if valuation_summary["price_comparison_reason"]:
        warnings.append(valuation_summary["price_comparison_reason"])
    earnings = _earnings_analysis(overview, financials_summary, earnings_data)
    news_events = _news_event_analysis(primary_symbol, news_data, generated_at=generated_at)
    peer_comparison = _peer_operating_comparison(overview, comparison, sources)
    risks = _risk_analysis(
        overview,
        quote,
        dcf,
        valuation_summary,
        earnings,
        news_events,
        sources,
    )
    for check in statement_cross_checks:
        if check["status"] == "difference_over_5_pct":
            size = (f"{check['difference_percent']:.1%}"
                    if check["difference_percent"] is not None else "a nonzero amount versus SEC zero")
            risks.append({
                "severity": "data gap", "title": "Provider and SEC statement difference",
                "evidence": f"{check['statement_type']} {check['period_type']} {check['period_end']} {check['metric']} differs by {size} between the primary provider and SEC accession {check['sec_accession']}.",
                "citation_ids": [*check["provider_source_ids"], check["sec_source_id"]],
                "calculation_refs": ["analysis.statement_cross_checks"],
            })
    _emit(progress, "risk", "Completed earnings signals, valuation comparison, and risk checks.", 76)

    sources = _deduplicate_sources(sources)
    company = {
        "symbol": primary_symbol,
        "overview": overview,
        "quote": quote,
        "financials_summary": financials_summary,
        "sec_facts": sec_facts,
    }
    analysis = {
        "financial_performance": financial_performance,
        "statement_cross_checks": statement_cross_checks,
        "peer_comparison": peer_comparison,
        "dcf": dcf,
        "comparables": comparables,
        "valuation_summary": valuation_summary,
        "earnings": earnings,
        "risks": risks,
        "news_events": news_events,
    }
    coverage_checks = {
        "current_market_comparison": valuation_summary["price_comparison_status"] == "available",
        "annual_income_statement": bool(financials_summary.get("annual_income_statement")),
        "annual_balance_sheet": bool(financials_summary.get("annual_balance_sheet")),
        "annual_cash_flow": bool(financials_summary.get("annual_cash_flow")),
        "dcf": _nested(dcf, "outputs", "base_case", "value_per_share") is not None,
        "comparable_valuation": _nested(comparables, "outputs", "consensus", "value_per_share") is not None,
        "earnings_history": earnings.get("status") == "reported_history",
        "news_events": news_events.get("status") == "available",
    }
    coverage = {
        "status": "complete" if all(coverage_checks.values()) else "limited",
        "checks": coverage_checks,
        "missing": [name for name, available in coverage_checks.items() if not available],
        "note": "Data coverage only; even complete coverage does not verify DCF cash-flow basis or make this investment advice.",
    }
    memo = _build_memo(goal, company, comparison, analysis, assumptions)
    as_of = (
        (quote or {}).get("market_time")
        or overview.get("latest_quarter")
        or datetime.now(timezone.utc).date().isoformat()
    )
    result: dict[str, Any] = {
        "status": "completed",
        "workflow": FINANCE_WORKFLOW,
        "contract_version": FINANCE_WORKFLOW_CONTRACT_VERSION,
        "run_id": run_id,
        "as_of": as_of,
        "generated_at": generated_at.isoformat(),
        "primary_symbol": primary_symbol,
        "comparison_symbols": comparison_symbols,
        "goal": goal,
        "company": company,
        "comparison": comparison,
        "assumptions": assumptions,
        "analysis": analysis,
        "coverage": coverage,
        "memo": memo,
        "artifacts": [],
        "sources": sources,
        "warnings": _unique(warnings),
    }

    wants_spreadsheet = bool(raw_artifacts.get("spreadsheet", True))
    wants_memo = bool(raw_artifacts.get("memo", True))
    if wants_spreadsheet or wants_memo:
        _emit(progress, "artifacts", "Creating editable valuation and memo artifacts.", 86)
        output_directory = artifact_directory or user_artifact_root(username)
        result["artifacts"] = create_finance_artifacts(
            output_directory=output_directory,
            username=username,
            run_id=run_id,
            result=result,
            spreadsheet=wants_spreadsheet,
            memo=wants_memo,
        )
    try:
        _emit(
            progress,
            "complete",
            "Company analysis, audit trail, and requested artifacts are ready.",
            100,
            {"artifact_count": len(result["artifacts"]), "source_count": len(sources)},
        )
    except Exception:
        if result["artifacts"]:
            try:
                discard_finance_artifacts(
                    output_directory=output_directory, username=username,
                    run_id=run_id, artifacts=result["artifacts"],
                )
            except Exception:
                _logger.exception("Could not discard outputs from an interrupted Finance run")
        raise
    return result


def _load_statements(
    provider: FinanceDataProvider, symbol: str
) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]], list[str]]:
    statements = {item.value: [] for item in StatementType}
    sources: list[dict[str, Any]] = []
    warnings: list[str] = []
    field_by_type = {
        StatementType.INCOME: "income_statement",
        StatementType.BALANCE_SHEET: "balance_sheet",
        StatementType.CASH_FLOW: "cash_flow",
    }
    for statement_type, field in field_by_type.items():
        try:
            record = provider.get_financial_statements(
                symbol, statement_types=(statement_type,)
            )
            if record.symbol.upper() != symbol:
                raise FinanceDataUpstreamError("Financial-statement identity did not match the requested ticker.")
            statements[statement_type.value] = [
                item.to_dict() for item in getattr(record, field)
            ]
            sources.extend(item.to_dict() for item in record.citations)
        except (FinanceDataAuthenticationError, FinanceDataRateLimitError):
            raise
        except FinanceDataError as exc:
            warnings.append(
                f"{provider.name} {statement_type.value.replace('_', ' ').title()} unavailable for {symbol}: {exc}"
            )
    return statements, sources, warnings


_CROSS_CHECK_FIELDS = {
    "income_statement": ("total_revenue", "net_income", "operating_income"),
    "balance_sheet": ("total_assets", "total_liabilities", "stockholders_equity"),
    "cash_flow": ("operating_cashflow", "capital_expenditures"),
}


def _statement_cross_checks(
    provider_reports: Mapping[str, list[dict[str, Any]]],
    sec_reports: Mapping[str, list[dict[str, Any]]],
    provider_sources: Sequence[Mapping[str, Any]],
    provider_name: str,
    sec_source_id: str,
) -> list[dict[str, Any]]:
    """Screen comparable filed periods; 5% is a review trigger, not reconciliation proof."""
    checks: list[dict[str, Any]] = []
    for statement, fields in _CROSS_CHECK_FIELDS.items():
        by_period = {
            (row.get("period_type"), row.get("fiscal_date_ending")): row
            for row in provider_reports.get(statement, [])
        }
        source_ids = [str(source["citation_id"]) for source in provider_sources
                      if str(source.get("dataset") or "").lower() == statement and source.get("citation_id")]
        for sec in sec_reports.get(statement, [])[:5]:
            key = (sec.get("period_type"), sec.get("fiscal_date_ending"))
            primary = by_period.get(key)
            if not primary or _currency(primary.get("reported_currency")) != _currency(sec.get("reported_currency")):
                continue
            for field in fields:
                primary_value = _optional_number((primary.get("values") or {}).get(field))
                sec_value = _optional_number((sec.get("values") or {}).get(field))
                if primary_value is None or sec_value is None:
                    continue
                comparison_basis = "spending_magnitude" if field == "capital_expenditures" else "reported_value"
                comparable_primary = abs(primary_value) if comparison_basis == "spending_magnitude" else primary_value
                comparable_sec = abs(sec_value) if comparison_basis == "spending_magnitude" else sec_value
                difference = comparable_primary - comparable_sec
                difference_percent = abs(difference) / abs(comparable_sec) if comparable_sec else None
                status = "difference_over_5_pct" if (
                    (difference_percent is not None and difference_percent > 0.05)
                    or (comparable_sec == 0 and difference != 0)
                ) else "within_5_pct_screen"
                checks.append({
                    "statement_type": statement, "period_type": key[0], "period_end": key[1],
                    "metric": field, "currency": sec.get("reported_currency"),
                    "provider": provider_name, "provider_value": primary_value,
                    "provider_source_ids": source_ids, "sec_value": sec_value,
                    "comparison_basis": comparison_basis,
                    "sec_accession": sec.get("source_accession"), "sec_filing_url": sec.get("source_url"),
                    "sec_source_id": sec_source_id, "difference": difference,
                    "difference_percent": difference_percent, "status": status,
                })
    return checks[:40]


def _financials_summary(statements: Mapping[str, list[dict[str, Any]]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for name in ("income_statement", "balance_sheet", "cash_flow"):
        reports = sorted(statements.get(name) or [], key=lambda item: str(item.get("fiscal_date_ending") or ""), reverse=True)
        annual = [item for item in reports if item.get("period_type") == "annual"][:5]
        quarterly = [item for item in reports if item.get("period_type") == "quarterly"][:8]
        result[name] = [*annual, *quarterly]
        result[f"latest_{name}"] = reports[0] if reports else None
        result[f"annual_{name}"] = annual[0] if annual else None
    result["derived"] = {
        "revenue": _latest_metric(result.get("annual_income_statement"), "total_revenue", "operating_revenue"),
        "net_income": _latest_metric(result.get("annual_income_statement"), "net_income"),
        "operating_cash_flow": _latest_metric(
            result.get("annual_cash_flow"), "operating_cashflow", "operating_cash_flow"
        ),
        "capital_expenditures": _latest_metric(
            result.get("annual_cash_flow"), "capital_expenditures", "capital_expenditure"
        ),
    }
    operating_cash = result["derived"]["operating_cash_flow"]
    capital_expenditures = result["derived"]["capital_expenditures"]
    result["derived"]["free_cash_flow"] = (
        operating_cash - abs(capital_expenditures)
        if operating_cash is not None and capital_expenditures is not None
        else None
    )
    result["derived"]["net_debt"] = _statement_net_debt(result.get("latest_balance_sheet"))
    result["derived"]["free_cash_flow_currency"] = _currency(
        (result.get("annual_cash_flow") or {}).get("reported_currency")
    )
    result["derived"]["net_debt_currency"] = _currency(
        (result.get("latest_balance_sheet") or {}).get("reported_currency")
    )
    return result


def _financial_performance(
    financials: Mapping[str, Any], sources: Sequence[Mapping[str, Any]], symbol: str,
) -> dict[str, Any]:
    """Calculate bounded ratios without mixing reporting currencies or periods."""
    def citations(report: Mapping[str, Any], dataset: str) -> list[str]:
        selected: list[str] = []
        is_sec = report.get("source_provider") == "sec_edgar"
        for source in sources:
            if is_sec:
                if source.get("dataset") != "companyfacts":
                    continue
            elif str(source.get("dataset") or "").lower() != dataset:
                continue
            parameters = source.get("parameters") or {}
            if not isinstance(parameters, Mapping):
                continue
            if not is_sec and str(parameters.get("record_key") or parameters.get("symbol") or "").upper() != symbol:
                continue
            citation_id = source.get("citation_id")
            if citation_id and citation_id not in selected:
                selected.append(str(citation_id))
        return selected

    def ratio(numerator: float | None, denominator: float | None) -> float | None:
        return numerator / denominator if numerator is not None and denominator is not None and denominator > 0 else None

    annual = list(financials.get("income_statement") or [])
    annual = [item for item in annual if item.get("period_type") == "annual"][:5]
    trends: list[dict[str, Any]] = []
    for index, report in enumerate(annual):
        revenue = _latest_metric(report, "total_revenue", "operating_revenue")
        gross_profit = _latest_metric(report, "gross_profit")
        operating_income = _latest_metric(report, "operating_income", "income_from_operations")
        net_income = _latest_metric(report, "net_income")
        growth: float | None = None
        if index + 1 < len(annual):
            prior = annual[index + 1]
            prior_revenue = _latest_metric(prior, "total_revenue", "operating_revenue")
            try:
                days = (date.fromisoformat(str(report.get("fiscal_date_ending"))) -
                        date.fromisoformat(str(prior.get("fiscal_date_ending")))).days
            except ValueError:
                days = 0
            if (330 <= days <= 400 and revenue is not None and prior_revenue is not None
                    and prior_revenue > 0 and _currency(report.get("reported_currency")) == _currency(prior.get("reported_currency"))
                    and _currency(report.get("reported_currency")) is not None):
                growth = revenue / prior_revenue - 1
        trends.append({
            "fiscal_date_ending": report.get("fiscal_date_ending"),
            "currency": _currency(report.get("reported_currency")),
            "revenue": revenue,
            "revenue_growth_yoy": growth,
            "gross_margin": ratio(gross_profit, revenue),
            "operating_margin": ratio(operating_income, revenue),
            "net_margin": ratio(net_income, revenue),
            "source_ids": citations(report, "income_statement"),
        })

    balance = financials.get("annual_balance_sheet") or {}
    balance_values = dict(balance.get("values") or {})
    current_assets = _first_number(balance_values, "total_current_assets")
    current_liabilities = _first_number(balance_values, "total_current_liabilities")
    debt = _first_number(balance_values, "short_long_term_debt_total", "total_debt")
    equity = _first_number(balance_values, "total_shareholder_equity", "total_stockholder_equity")
    leverage = {
        "fiscal_date_ending": balance.get("fiscal_date_ending"),
        "currency": _currency(balance.get("reported_currency")),
        "current_ratio": ratio(current_assets, current_liabilities),
        "debt_to_equity": ratio(debt, equity),
        "source_ids": citations(balance, "balance_sheet") if balance else [],
    }

    cash = financials.get("annual_cash_flow") or {}
    operating_cash = _latest_metric(cash, "operating_cashflow", "operating_cash_flow")
    capex = _latest_metric(cash, "capital_expenditures", "capital_expenditure")
    free_cash_flow = operating_cash - abs(capex) if operating_cash is not None and capex is not None else None
    latest_income = annual[0] if annual else {}
    same_period = (cash.get("fiscal_date_ending") == latest_income.get("fiscal_date_ending")
                   and _currency(cash.get("reported_currency")) == _currency(latest_income.get("reported_currency"))
                   and _currency(cash.get("reported_currency")) is not None)
    cash_generation = {
        "fiscal_date_ending": cash.get("fiscal_date_ending"),
        "currency": _currency(cash.get("reported_currency")),
        "operating_cash_flow": operating_cash,
        "capital_expenditures": capex,
        "free_cash_flow_proxy": free_cash_flow,
        "free_cash_flow_margin": ratio(free_cash_flow, trends[0]["revenue"]) if same_period and trends else None,
        "source_ids": citations(cash, "cash_flow") if cash else [],
    }
    return {
        "status": "available" if trends or balance or cash else "unavailable",
        "annual_trends": trends,
        "annual_balance_metrics": leverage,
        "annual_cash_generation": cash_generation,
        "formulas": {
            "revenue_growth_yoy": "current annual revenue / preceding annual revenue - 1; requires 330-400 days and matching currency",
            "margins": "annual profit measure / annual revenue; requires positive revenue",
            "current_ratio": "current assets / current liabilities; requires positive liabilities",
            "debt_to_equity": "reported total debt / reported shareholder equity; requires positive equity",
            "free_cash_flow_proxy": "annual operating cash flow - absolute capital expenditures",
            "free_cash_flow_margin": "free cash flow proxy / revenue; requires matching annual date and currency",
        },
        "limitation": "Reported statement ratios are descriptive, not audited by Falcon. Missing values are not imputed; the cash-flow proxy is not verified unlevered free cash flow.",
    }


def _peer_operating_comparison(
    overview: Mapping[str, Any], comparison: Sequence[Mapping[str, Any]], sources: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Compare sourced overview ratios without asserting competitive advantage."""
    metric_names = (
        "quarterly_revenue_growth_yoy", "operating_margin_ttm", "profit_margin",
        "return_on_equity_ttm", "trailing_pe", "ev_to_revenue", "ev_to_ebitda", "beta",
    )
    operating_rates = metric_names[:4]

    def row(company: Mapping[str, Any]) -> dict[str, Any]:
        symbol = str(company.get("symbol") or "").upper()
        metrics = dict(company.get("metrics") or {})
        citation_ids = [str(source["citation_id"]) for source in sources
                        if str(source.get("dataset") or "").lower() == "overview"
                        and isinstance(source.get("parameters"), Mapping)
                        and str((source.get("parameters") or {}).get("symbol")
                                or (source.get("parameters") or {}).get("record_key") or "").upper() == symbol
                        and source.get("citation_id")]
        return {
            "symbol": symbol,
            "name": company.get("name"),
            "latest_reported_quarter": company.get("latest_quarter"),
            "reporting_currency": _currency(company.get("currency")),
            "metrics": {name: _optional_number(metrics.get(name)) for name in metric_names},
            "source_ids": list(dict.fromkeys(citation_ids)),
        }

    primary = row(overview)
    peers: list[dict[str, Any]] = []
    for item in comparison:
        peer = row(item.get("overview") or {})
        peer["period_gap_days"] = None
        peer["operating_deltas_percentage_points"] = {}
        peer["comparison_status"] = "period_unverified"
        try:
            primary_date = date.fromisoformat(str(primary["latest_reported_quarter"] or ""))
            peer_date = date.fromisoformat(str(peer["latest_reported_quarter"] or ""))
            gap_days = abs((primary_date - peer_date).days)
            peer["period_gap_days"] = gap_days
            if gap_days <= 120:
                peer["comparison_status"] = "periods_nearby"
                for metric in operating_rates:
                    primary_value = primary["metrics"][metric]
                    peer_value = peer["metrics"][metric]
                    if primary_value is not None and peer_value is not None:
                        peer["operating_deltas_percentage_points"][metric] = (primary_value - peer_value) * 100
            else:
                peer["comparison_status"] = "periods_too_far_apart"
        except ValueError:
            pass
        peers.append(peer)
    return {
        "status": "available" if peers else "unavailable",
        "primary": primary,
        "peers": peers,
        "methodology": "Primary-minus-peer operating rate differences are percentage points and require reported quarter ends within 120 days. Missing metrics are not imputed; multiples and beta are displayed, not used to assert competitive advantage.",
        "limitation": "Provider overview metrics may use different trailing windows, accounting policies, share definitions and quote times even when quarter ends are nearby. This is a screening comparison, not a normalized investment conclusion.",
    }


def _resolve_assumptions(
    supplied: Mapping[str, Any],
    overview: Mapping[str, Any],
    financials: Mapping[str, Any],
    *,
    generated_at: datetime,
) -> dict[str, Any]:
    derived = dict(financials.get("derived") or {})
    currency = _currency(overview.get("currency"))
    input_issues: list[str] = []
    if currency is None:
        input_issues.append("The company overview has no usable valuation currency; monetary inputs cannot be reconciled.")
    discount_rate, discount_source = _supplied_or_default(
        supplied, "discount_rate", 0.10, "Falcon transparent default"
    )
    terminal_growth, terminal_source = _supplied_or_default(
        supplied, "terminal_growth_rate", 0.03, "Falcon transparent default"
    )
    if discount_rate <= terminal_growth:
        raise ValueError("discount_rate must exceed terminal_growth_rate.")

    supplied_growth = supplied.get("forecast_growth_rates")
    if supplied_growth is not None:
        if not isinstance(supplied_growth, Sequence) or isinstance(supplied_growth, (str, bytes)):
            raise ValueError("forecast_growth_rates must be a list of rates.")
        growth_rates = [_finite_rate(value, "forecast_growth_rates") for value in supplied_growth]
        if not growth_rates or len(growth_rates) > 10:
            raise ValueError("forecast_growth_rates must contain 1 to 10 rates.")
        growth_source = "User supplied"
    else:
        growth_rates, growth_source = _derive_growth_rates(financials, terminal_growth)

    base_fcf = supplied.get("base_free_cash_flow")
    component_input = supplied.get("fcff_components")
    if base_fcf is not None and component_input is not None:
        raise ValueError("Supply either base_free_cash_flow or fcff_components, not both.")
    fcff_calculation = None
    if component_input is not None:
        base_fcf, fcff_calculation = _calculate_analyst_fcff(component_input, currency, generated_at)
        base_fcf_basis = "analyst_supplied_fcff_components_unverified"
        base_fcf_source = (
            "Analyst-supplied EBIT, tax rate, depreciation/amortization, capex and change in net working capital; "
            f"period ending {fcff_calculation['period_end']}; analyst source: {fcff_calculation['source_reference']}; "
            "not independently verified"
        )
    elif base_fcf is None:
        base_fcf_basis = "operating_cash_flow_less_capex_proxy"
        base_fcf = derived.get("free_cash_flow")
        annual_cash_flow = financials.get("annual_cash_flow") or {}
        period = annual_cash_flow.get("fiscal_date_ending")
        base_fcf_source = f"Annual operating cash flow less absolute capital expenditures; fiscal date {period or 'unavailable'}"
        if annual_cash_flow.get("source_provider") == "sec_edgar":
            base_fcf_source += f"; SEC partial XBRL accession {annual_cash_flow.get('source_accession')}"
        cash_flow_currency = derived.get("free_cash_flow_currency")
        if base_fcf is not None and (not currency or cash_flow_currency != currency):
            base_fcf = None
            input_issues.append(
                f"Annual cash-flow currency ({cash_flow_currency or 'unknown'}) does not match the valuation currency ({currency or 'unknown'}); no FX conversion was performed."
            )
        if base_fcf is not None:
            freshness_issue = _statement_freshness_issue(
                annual_cash_flow, generated_at=generated_at, label="Annual cash flow",
            )
            if freshness_issue:
                base_fcf = None
                input_issues.append(freshness_issue)
    else:
        base_fcf_basis = "user_supplied_unverified"
        base_fcf = _finite(base_fcf, "base_free_cash_flow")
        base_fcf_source = f"User supplied in valuation currency ({currency or 'unknown'})"
    if base_fcf is None:
        base_fcf_basis = "unavailable"

    net_debt = supplied.get("net_debt")
    if net_debt is None:
        net_debt = derived.get("net_debt")
        net_debt_currency = derived.get("net_debt_currency")
        latest_balance = financials.get("latest_balance_sheet") or {}
        net_debt_source = (
            "Derived from complete debt and cash fields in latest balance sheet; "
            f"fiscal date {latest_balance.get('fiscal_date_ending') or 'unavailable'}"
        )
        if latest_balance.get("source_provider") == "sec_edgar":
            net_debt_source += f"; SEC partial XBRL accession {latest_balance.get('source_accession')}"
        if net_debt is not None and (not currency or net_debt_currency != currency):
            net_debt = None
            net_debt_source = (
                f"Unavailable: balance-sheet currency ({net_debt_currency or 'unknown'}) does not match valuation currency ({currency or 'unknown'}); no FX conversion was performed"
            )
        if net_debt is not None:
            freshness_issue = _statement_freshness_issue(
                latest_balance, generated_at=generated_at, label="Balance sheet",
            )
            if freshness_issue:
                net_debt = None
                net_debt_source = f"Unavailable: {freshness_issue}"
    else:
        net_debt = _finite(net_debt, "net_debt")
        net_debt_source = f"User supplied in valuation currency ({currency or 'unknown'})"
    if net_debt is None:
        if not net_debt_source.startswith("Unavailable:"):
            net_debt_source = "Unavailable: complete balance-sheet debt and cash were not supplied; missing values are not assumed to be zero"
        input_issues.append(net_debt_source)

    shares = supplied.get("shares_outstanding")
    if shares is None:
        shares = overview.get("shares_outstanding")
        shares_source = "Company overview source"
        overview_age = _reported_age_days(overview.get("latest_quarter"), generated_at)
        if shares is not None and (overview_age is None or overview_age < 0 or overview_age > FUNDAMENTALS_MAX_AGE_DAYS):
            shares = None
            shares_source = "Unavailable: company overview reporting period is not current"
            input_issues.append(
                f"Provider-derived share count requires overview reporting period within {FUNDAMENTALS_MAX_AGE_DAYS} days; supply current shares explicitly to run a DCF scenario."
            )
    else:
        shares = _positive(shares, "shares_outstanding")
        shares_source = "User supplied"
    if shares is not None:
        shares = _positive(shares, "shares_outstanding")

    return {
        "currency": currency,
        "currency_source": "Company overview; user monetary overrides must use this currency",
        "valuation_input_issues": input_issues,
        "base_free_cash_flow": base_fcf,
        "base_free_cash_flow_source": base_fcf_source,
        "base_free_cash_flow_basis": base_fcf_basis,
        "fcff_calculation": fcff_calculation,
        "forecast_growth_rates": growth_rates,
        "forecast_growth_rates_source": growth_source,
        "discount_rate": discount_rate,
        "discount_rate_source": discount_source,
        "terminal_growth_rate": terminal_growth,
        "terminal_growth_rate_source": terminal_source,
        "net_debt": net_debt,
        "net_debt_source": net_debt_source,
        "shares_outstanding": shares,
        "shares_outstanding_source": shares_source,
        "rate_convention": "decimal fraction",
    }


def _calculate_analyst_fcff(
    raw: Any, valuation_currency: str | None, generated_at: datetime,
) -> tuple[float, dict[str, Any]]:
    if not isinstance(raw, Mapping):
        raise ValueError("fcff_components must be an object.")
    required = {"ebit", "tax_rate", "depreciation_and_amortization", "capital_expenditures",
                "change_in_net_working_capital", "currency", "period_end", "source_reference"}
    if set(raw) != required:
        raise ValueError("fcff_components must contain exactly the required calculation inputs and provenance.")
    values = {key: _finite(raw[key], f"fcff_components.{key}") for key in (
        "ebit", "tax_rate", "depreciation_and_amortization", "capital_expenditures",
        "change_in_net_working_capital",
    )}
    if not 0 <= values["tax_rate"] <= 1:
        raise ValueError("fcff_components.tax_rate must be between 0 and 1.")
    for key in ("depreciation_and_amortization", "capital_expenditures"):
        if values[key] < 0:
            raise ValueError(f"fcff_components.{key} must be non-negative spending/add-back.")
    component_currency = _currency(raw["currency"])
    if not valuation_currency or component_currency != valuation_currency:
        raise ValueError("fcff_components.currency must match the company valuation currency; no FX conversion is performed.")
    period_end = str(raw["period_end"])
    try:
        age = (generated_at.date() - date.fromisoformat(period_end)).days
    except ValueError as exc:
        raise ValueError("fcff_components.period_end must be a valid ISO date.") from exc
    if age < 0 or age > 550:
        raise ValueError("fcff_components.period_end must be an annual period within 550 days and not future-dated.")
    source_reference = str(raw["source_reference"] or "").strip()
    if not source_reference or len(source_reference) > 500:
        raise ValueError("fcff_components.source_reference must describe the analyst's source (1 to 500 characters).")
    after_tax_ebit = values["ebit"] * (1 - values["tax_rate"])
    fcff = (after_tax_ebit + values["depreciation_and_amortization"]
            - values["capital_expenditures"] - values["change_in_net_working_capital"])
    if not math.isfinite(fcff):
        raise ValueError("fcff_components produce an unsupported numeric result.")
    return fcff, {
        "formula": "EBIT * (1 - tax_rate) + depreciation_and_amortization - capital_expenditures - change_in_net_working_capital",
        "inputs": values,
        "after_tax_ebit": after_tax_ebit,
        "result": fcff,
        "currency": component_currency,
        "period_end": period_end,
        "source_reference": source_reference,
        "source_status": "analyst_supplied_unverified",
    }


def _statement_freshness_issue(
    report: Mapping[str, Any], *, generated_at: datetime, label: str,
) -> str | None:
    period = str(report.get("fiscal_date_ending") or "")
    period_type = str(report.get("period_type") or "")
    max_age = 550 if period_type == "annual" else 210 if period_type == "quarterly" else None
    try:
        age = (generated_at.date() - date.fromisoformat(period)).days
    except ValueError:
        age = None
    if max_age is None or age is None or age < 0 or age > max_age:
        return (
            f"{label} reporting period {period or 'unavailable'} is missing, future-dated, "
            "or outside the allowed annual (550-day) / quarterly (210-day) valuation-input window."
        )
    return None


def _reported_age_days(reported_period: Any, generated_at: datetime) -> int | None:
    try:
        return (generated_at.date() - date.fromisoformat(str(reported_period or ""))).days
    except ValueError:
        return None


def _derive_growth_rates(financials: Mapping[str, Any], terminal_growth: float) -> tuple[list[float], str]:
    observations: dict[date, tuple[float, str]] = {}
    for report in financials.get("income_statement", []) or []:
        if report.get("period_type") != "annual":
            continue
        try:
            fiscal_date = date.fromisoformat(str(report.get("fiscal_date_ending") or ""))
        except ValueError:
            continue
        revenue = _latest_metric(report, "total_revenue", "operating_revenue")
        currency = _currency(report.get("reported_currency"))
        if revenue is not None and revenue > 0 and currency:
            observations[fiscal_date] = (revenue, currency)
    dates = sorted(observations)
    if dates:
        # A currency change is not business growth. Do not join old nominal
        # amounts to the newest reporting currency without sourced FX rates.
        latest_currency = observations[dates[-1]][1]
        dates = [day for day in dates if observations[day][1] == latest_currency]
    if len(dates) >= 2 and (dates[-1] - dates[0]).days >= 300:
        years = (dates[-1] - dates[0]).days / 365.25
        historical_cagr = (observations[dates[-1]][0] / observations[dates[0]][0]) ** (1 / years) - 1
        starting_growth = min(0.40, max(-0.20, historical_cagr))
        target_growth = max(terminal_growth + 0.02, min(starting_growth, 0.08))
        rates = [
            starting_growth + (target_growth - starting_growth) * index / 4
            for index in range(5)
        ]
        return rates, (
            f"Derived from annual revenue CAGR in {latest_currency}, {dates[0].isoformat()} to {dates[-1].isoformat()} "
            f"({years:.3f} elapsed years, actual days / 365.25), and faded toward a steady-state rate"
        )
    return [0.08, 0.075, 0.07, 0.06, 0.05], "Falcon transparent default - insufficient dated, same-currency annual revenue history"


def _comparable_input(
    overview: Mapping[str, Any], *, require_currency: bool = True,
) -> tuple[dict[str, Any], list[str]]:
    currency = _currency(overview.get("currency"))
    if currency is None and require_currency:
        return {
            "enterprise_value": None,
            "market_cap": None,
            "revenue": None,
            "ebitda": None,
            "net_income": None,
            "currency": None,
        }, ["Trading multiples were omitted because the overview currency is unknown; sourced fundamentals remain available."]
    metrics = dict(overview.get("metrics") or {})
    market_cap = _optional_number(overview.get("market_capitalization"))
    revenue = _optional_number(metrics.get("revenue_ttm"))
    ebitda = _optional_number(metrics.get("ebitda"))
    shares = _optional_number(overview.get("shares_outstanding"))
    diluted_eps = _optional_number(metrics.get("diluted_eps_ttm"))
    if diluted_eps is None:
        diluted_eps = _optional_number(metrics.get("eps"))
    net_income = diluted_eps * shares if diluted_eps is not None and shares is not None else None
    warnings: list[str] = []
    if net_income is not None:
        warnings.append("TTM net income is estimated from diluted EPS times current shares; current shares can differ from the weighted-average diluted shares used for EPS.")
    enterprise_value = None
    ev_revenue = _optional_number(metrics.get("ev_to_revenue"))
    ev_ebitda = _optional_number(metrics.get("ev_to_ebitda"))
    if ev_revenue is not None and revenue is not None:
        enterprise_value = ev_revenue * revenue
    elif ev_ebitda is not None and ebitda is not None:
        enterprise_value = ev_ebitda * ebitda
    else:
        warnings.append("EV multiples are unavailable because no enterprise value can be derived from sourced EV multiples; market capitalization is not used as an enterprise-value substitute.")
    return {
        "enterprise_value": enterprise_value,
        "market_cap": market_cap,
        "revenue": revenue,
        "ebitda": ebitda,
        "net_income": net_income,
        "currency": currency,
    }, warnings


def _target_comparable_input(
    overview: Mapping[str, Any],
    financials: Mapping[str, Any],
    assumptions: Mapping[str, Any],
) -> dict[str, Any]:
    metrics = dict(overview.get("metrics") or {})
    # Match peer TTM metrics; do not silently mix a fiscal-year (or quarter)
    # target denominator with trailing-twelve-month peer multiples.
    # Extract amounts here; run_company_analysis separately gates target
    # valuation on its currency and complete same-currency net debt.
    target, _ = _comparable_input(overview, require_currency=False)
    return {
        "revenue": target["revenue"],
        "ebitda": _optional_number(metrics.get("ebitda")),
        "net_income": target["net_income"],
        "net_debt": assumptions.get("net_debt", 0.0),
        "shares_outstanding": assumptions.get("shares_outstanding"),
    }


def _valuation_summary(
    quote: Mapping[str, Any] | None,
    dcf: Mapping[str, Any],
    comparables: Mapping[str, Any],
    valuation_currency: str | None,
    *,
    fundamentals_as_of: str | None,
    generated_at: datetime,
    dcf_cash_flow_basis: str,
) -> dict[str, Any]:
    price = _optional_number((quote or {}).get("price"))
    market_currency = _currency((quote or {}).get("currency"))
    reasons: list[str] = []
    if price is None or price <= 0:
        reasons.append("A positive sourced market price is unavailable; valuation upside/downside was not calculated.")
    elif not market_currency or not valuation_currency:
        reasons.append("Market-price or valuation currency is unknown; upside/downside was not calculated and no currency was inferred.")
    elif market_currency != valuation_currency:
        reasons.append(
            f"Market price is in {market_currency}, while valuation is in {valuation_currency}; upside/downside was not calculated because no FX conversion was performed."
        )
    else:
        try:
            require_fresh_observation(
                {"as_of": (quote or {}).get("market_time"), "price_type": (quote or {}).get("price_type")},
                "stock", generated_at,
            )
        except StaleFinanceObservation:
            reasons.append(
                "Market quote is stale, undated, or future-dated; upside/downside was not calculated from this price."
            )
    fundamentals_status = "current"
    fundamentals_age_days = _reported_age_days(fundamentals_as_of, generated_at)
    if fundamentals_age_days is None or fundamentals_age_days < 0 or fundamentals_age_days > FUNDAMENTALS_MAX_AGE_DAYS:
        fundamentals_status = "not_current"
        reasons.append(
            f"Company overview fundamentals are undated, future-dated, or more than {FUNDAMENTALS_MAX_AGE_DAYS} days old; "
            "valuation upside/downside was withheld until current fundamentals can be checked."
        )
    dcf_value = _nested(dcf, "outputs", "base_case", "value_per_share")
    comps_value = _nested(comparables, "outputs", "consensus", "value_per_share")
    if dcf_value is None and comps_value is None:
        reasons.append("No DCF or comparable-company value per share was available for a market comparison.")
    comparison_reason = " ".join(reasons) or None
    return {
        "market_price": price,
        "dcf_value_per_share": dcf_value,
        "dcf_cash_flow_basis": dcf_cash_flow_basis,
        "dcf_evidence_status": "illustrative" if dcf_value is not None else "unavailable",
        "comps_value_per_share": comps_value,
        "dcf_upside_downside": (dcf_value / price - 1 if comparison_reason is None and dcf_value is not None else None),
        "comps_upside_downside": (comps_value / price - 1 if comparison_reason is None and comps_value is not None else None),
        "currency": valuation_currency,
        "market_currency": market_currency,
        "market_price_as_of": (quote or {}).get("market_time"),
        "fundamentals_as_of": fundamentals_as_of,
        "fundamentals_age_days": fundamentals_age_days,
        "fundamentals_status": fundamentals_status,
        "generated_at": generated_at.isoformat(),
        "price_comparison_status": "available" if comparison_reason is None else "unavailable",
        "price_comparison_reason": comparison_reason,
    }


def _earnings_analysis(
    overview: Mapping[str, Any],
    financials: Mapping[str, Any],
    earnings_data: Mapping[str, Any] | None,
) -> dict[str, Any]:
    metrics = dict(overview.get("metrics") or {})
    latest_income = financials.get("latest_income_statement") or {}
    quarterly = list((earnings_data or {}).get("quarterly_earnings") or [])
    annual = list((earnings_data or {}).get("annual_earnings") or [])
    recent_surprises = [
        _optional_number(item.get("surprise_percentage"))
        for item in quarterly[:4]
        if _optional_number(item.get("surprise_percentage")) is not None
    ]
    return {
        "latest_reported_period": latest_income.get("fiscal_date_ending"),
        "latest_reported_currency": _currency(latest_income.get("reported_currency")),
        "latest_revenue": _latest_metric(latest_income, "total_revenue", "operating_revenue"),
        "latest_net_income": _latest_metric(latest_income, "net_income"),
        "quarterly_revenue_growth_yoy": _optional_number(metrics.get("quarterly_revenue_growth_yoy")),
        "quarterly_earnings_growth_yoy": _optional_number(metrics.get("quarterly_earnings_growth_yoy")),
        "diluted_eps_ttm": _optional_number(metrics.get("diluted_eps_ttm")),
        "annual_reports": annual[:5],
        "quarterly_reports": quarterly[:8],
        "average_recent_eps_surprise": (
            sum(recent_surprises) / len(recent_surprises) if recent_surprises else None
        ),
        "status": "reported_history" if earnings_data else "fundamentals_only",
        "limitation": "This analysis does not include earnings-call transcripts or management guidance deltas.",
    }


def _news_event_analysis(
    primary_symbol: str, news_data: Mapping[str, Any] | None, *, generated_at: datetime
) -> dict[str, Any]:
    if not news_data:
        return {
            "status": "unavailable",
            "articles": [],
            "impact_summary": "No cited news feed was available, so Falcon did not infer event impact.",
            "average_primary_sentiment": None,
            "sentiment_window_days": NEWS_SENTIMENT_WINDOW_DAYS,
        }
    articles = list(news_data.get("articles") or [])
    scores: list[float] = []
    excluded_primary_scores = 0
    cutoff = generated_at - timedelta(days=NEWS_SENTIMENT_WINDOW_DAYS)
    for article in articles:
        ticker_scores = article.get("ticker_sentiment") or {}
        # A combined primary/peer feed may contain peer-only headlines. Overall
        # article sentiment is not evidence of sentiment for the primary symbol.
        score = _optional_number(ticker_scores.get(primary_symbol))
        if score is None:
            continue
        published_at = str(article.get("published_at") or "")
        try:
            published = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
        except ValueError:
            published = None
        if published is None or published.tzinfo is None or not cutoff <= published.astimezone(timezone.utc) <= generated_at:
            excluded_primary_scores += 1
            continue
        scores.append(score)
    average = sum(scores) / len(scores) if scores else None
    if average is None:
        impact = "Cited headlines were collected, but no primary-symbol sentiment score had a verifiable publication time within the past 30 days."
    elif average >= 0.15:
        impact = f"Provider sentiment across {len(scores)} scored articles is positive on average ({average:.3f})."
    elif average <= -0.15:
        impact = f"Provider sentiment across {len(scores)} scored articles is negative on average ({average:.3f})."
    else:
        impact = f"Provider sentiment across {len(scores)} scored articles is mixed or neutral on average ({average:.3f})."
    return {
        "status": "available",
        "articles": articles,
        "article_count": len(articles),
        "scored_article_count": len(scores),
        "excluded_primary_sentiment_count": excluded_primary_scores,
        "sentiment_window_days": NEWS_SENTIMENT_WINDOW_DAYS,
        "average_primary_sentiment": average,
        "impact_summary": impact,
        "methodology": "Uses only provider-supplied sentiment explicitly attributed to the primary symbol and published within 30 days of this run; overall, peer, stale, future-dated and undated sentiment are excluded. Headlines remain linked for human verification.",
    }


def _risk_analysis(
    overview: Mapping[str, Any],
    quote: Mapping[str, Any] | None,
    dcf: Mapping[str, Any],
    valuation_summary: Mapping[str, Any],
    earnings: Mapping[str, Any],
    news_events: Mapping[str, Any],
    sources: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    metrics = dict(overview.get("metrics") or {})
    primary_symbol = str(overview.get("symbol") or "").upper()
    risks: list[dict[str, Any]] = []

    def matching_sources(*datasets: str) -> list[str]:
        selected: list[str] = []
        for source in sources:
            if str(source.get("dataset") or "").lower() not in datasets:
                continue
            parameters = source.get("parameters") or {}
            if not isinstance(parameters, Mapping):
                continue
            source_symbol = str(parameters.get("symbol") or parameters.get("record_key") or "").upper()
            if source_symbol and source_symbol != primary_symbol and str(source.get("dataset") or "").lower() != "news_sentiment":
                continue
            citation_id = source.get("citation_id")
            if citation_id and citation_id not in selected:
                selected.append(str(citation_id))
        return selected

    def add(
        severity: str, title: str, evidence: str, *,
        datasets: tuple[str, ...] = (), calculation_refs: tuple[str, ...] = (),
    ) -> None:
        risks.append(
            {
                "severity": severity,
                "title": title,
                "evidence": evidence,
                "citation_ids": matching_sources(*datasets),
                "calculation_refs": list(calculation_refs),
            }
        )

    beta = _optional_number(metrics.get("beta"))
    if beta is not None and beta >= 1.5:
        add("high", "Elevated market sensitivity", f"Reported beta is {beta:.2f}.", datasets=("overview",))
    trailing_pe = _optional_number(metrics.get("trailing_pe") or metrics.get("pe_ratio"))
    if trailing_pe is not None and trailing_pe >= 40:
        add("medium", "High earnings multiple", f"Trailing P/E is {trailing_pe:.1f}x.", datasets=("overview",))
    revenue_growth = _optional_number(metrics.get("quarterly_revenue_growth_yoy"))
    if revenue_growth is not None and revenue_growth < 0:
        add("high", "Revenue contraction", f"Quarterly revenue growth YoY is {revenue_growth:.1%}.", datasets=("overview",))
    earnings_growth = _optional_number(metrics.get("quarterly_earnings_growth_yoy"))
    if earnings_growth is not None and earnings_growth < 0:
        add("high", "Earnings contraction", f"Quarterly earnings growth YoY is {earnings_growth:.1%}.", datasets=("overview",))
    terminal_share = _nested(dcf, "outputs", "base_case", "terminal_value_contribution")
    if valuation_summary.get("dcf_evidence_status") == "illustrative":
        basis = valuation_summary.get("dcf_cash_flow_basis")
        evidence = (
            "DCF uses annual operating cash flow less capital expenditures, not verified unlevered free cash flow."
            if basis == "operating_cash_flow_less_capex_proxy"
            else "DCF uses analyst-supplied EBIT, tax, D&A, capex and working-capital inputs to calculate FCFF; component sources and accounting treatment remain unverified."
            if basis == "analyst_supplied_fcff_components_unverified"
            else "DCF uses user-supplied free cash flow that Falcon has not independently verified as unlevered."
        )
        add("model", "Illustrative DCF cash-flow basis", evidence,
            calculation_refs=("assumptions.base_free_cash_flow_basis", "analysis.valuation_summary.dcf_value_per_share"))
    if terminal_share is not None and terminal_share >= 0.75:
        add("medium", "Terminal-value dependence", f"Terminal value contributes {terminal_share:.1%} of DCF enterprise value.",
            calculation_refs=("analysis.dcf.outputs.base_case.terminal_value_contribution",))
    dcf_upside = valuation_summary.get("dcf_upside_downside")
    comps_upside = valuation_summary.get("comps_upside_downside")
    if dcf_upside is not None and comps_upside is not None and dcf_upside * comps_upside < 0:
        add("medium", "Valuation-method disagreement", "DCF and comparable-company methods imply opposite price directions.",
            calculation_refs=("analysis.valuation_summary.dcf_upside_downside", "analysis.valuation_summary.comps_upside_downside"))
    earnings_surprise = _optional_number(earnings.get("average_recent_eps_surprise"))
    if earnings_surprise is not None and earnings_surprise < -0.05:
        add(
            "medium",
            "Recent earnings misses",
            f"Average reported EPS surprise across available recent quarters is {earnings_surprise:.1%}.",
            datasets=("earnings",), calculation_refs=("analysis.earnings.average_recent_eps_surprise",),
        )
    news_sentiment = _optional_number(news_events.get("average_primary_sentiment"))
    if news_sentiment is not None and news_sentiment <= -0.15:
        add(
            "medium",
            "Negative recent news sentiment",
            f"Provider-scored recent news sentiment averages {news_sentiment:.3f}.",
            datasets=("news_sentiment",), calculation_refs=("analysis.news_events.average_primary_sentiment",),
        )
    if not quote:
        add("data gap", "Current-price context unavailable", "The market quote request failed, so upside/downside could not be reconciled.")
    elif "Market quote is stale" in str(valuation_summary.get("price_comparison_reason") or ""):
        add("data gap", "Market quote not current", "The sourced market quote is stale, undated, or future-dated, so it was not used for price comparison.",
            datasets=("global_quote",), calculation_refs=("analysis.valuation_summary.price_comparison_reason",))
    if valuation_summary.get("fundamentals_status") == "not_current":
        add("data gap", "Company fundamentals not current",
            f"Overview reporting period {valuation_summary.get('fundamentals_as_of') or 'unavailable'} is outside Falcon's {FUNDAMENTALS_MAX_AGE_DAYS}-day valuation comparison window.",
            datasets=("overview",), calculation_refs=("analysis.valuation_summary.fundamentals_age_days",))
    add(
        "model",
        "Assumption and source risk",
        "DCF and trading-comps outputs are sensitive to forecasts, accounting comparability, data freshness, and provider coverage.",
        calculation_refs=("assumptions", "analysis.dcf", "analysis.comparables"),
    )
    return risks


def _build_memo(
    goal: str,
    company: Mapping[str, Any],
    comparison: Sequence[Mapping[str, Any]],
    analysis: Mapping[str, Any],
    assumptions: Mapping[str, Any],
) -> dict[str, Any]:
    overview = dict(company.get("overview") or {})
    symbol = str(company.get("symbol") or overview.get("symbol") or "Company")
    name = str(overview.get("name") or symbol)
    valuation = dict(analysis.get("valuation_summary") or {})
    if valuation.get("dcf_evidence_status") != "illustrative":
        dcf_basis_note = "DCF unavailable because required model inputs could not be verified."
    elif valuation.get("dcf_cash_flow_basis") == "operating_cash_flow_less_capex_proxy":
        dcf_basis_note = "DCF cash-flow basis: annual operating cash flow less capex is a proxy, not verified unlevered free cash flow; the model is illustrative."
    elif valuation.get("dcf_cash_flow_basis") == "analyst_supplied_fcff_components_unverified":
        dcf_basis_note = "DCF cash-flow basis: EBIT after assumed tax plus D&A less capex and change in net working capital; analyst inputs are unverified and the model is illustrative."
    else:
        dcf_basis_note = "DCF cash-flow basis: user-supplied, not independently verified as unlevered free cash flow; the model is illustrative."
    fcff_trace = assumptions.get("fcff_calculation") or {}
    fcff_memo_note = (
        f"Analyst FCFF calculation: {_money(fcff_trace.get('result'))} {fcff_trace.get('currency')} "
        f"for annual period ending {fcff_trace.get('period_end')}; source reference: "
        f"{fcff_trace.get('source_reference')}. Inputs and source are not independently verified."
        if fcff_trace else None
    )
    dcf_upside = valuation.get("dcf_upside_downside")
    if valuation.get("dcf_source_conflict_reason"):
        view = str(valuation["dcf_source_conflict_reason"])
    elif dcf_upside is None:
        view = "The DCF could not be reconciled to a current market price."
    elif dcf_upside >= 0.20:
        view = f"The stated DCF assumptions imply {dcf_upside:.1%} upside to the sourced market price."
    elif dcf_upside <= -0.20:
        view = f"The stated DCF assumptions imply {abs(dcf_upside):.1%} downside to the sourced market price."
    else:
        view = f"The stated DCF assumptions imply a value within {abs(dcf_upside):.1%} of the sourced market price."
    eligible_peers = [item for item in comparison if item.get("valuation_eligible") is True]
    excluded_peers = [item for item in comparison if item.get("valuation_eligible") is False]
    comparables = dict(analysis.get("comparables") or {})
    modeled_peers = list((comparables.get("inputs") or {}).get("comparable_companies") or [])
    peer_names = ", ".join(str(item.get("name")) for item in modeled_peers)
    if not peer_names:
        peer_names = "none; comparable valuation was unavailable" if eligible_peers else "no valuation-eligible peers"
    excluded_peer_lines = [
        str(item.get("valuation_exclusion_reason") or f"{item.get('symbol')} was excluded from valuation.")
        for item in excluded_peers
    ]
    earnings = dict(analysis.get("earnings") or {})
    performance = dict(analysis.get("financial_performance") or {})
    annual_trends = list(performance.get("annual_trends") or [])
    latest_trend = annual_trends[0] if annual_trends else {}
    balance_metrics = dict(performance.get("annual_balance_metrics") or {})
    cash_generation = dict(performance.get("annual_cash_generation") or {})
    peer_screen = dict(analysis.get("peer_comparison") or {})
    peer_screen_lines = []
    for peer in peer_screen.get("peers") or []:
        peer_metrics = dict(peer.get("metrics") or {})
        deltas = dict(peer.get("operating_deltas_percentage_points") or {})
        delta = deltas.get("quarterly_revenue_growth_yoy")
        delta_text = (
            f"Primary-minus-peer reported revenue-growth difference: {delta:+.1f} percentage points."
            if delta is not None else "Revenue-growth difference withheld because periods or metric coverage are not comparable."
        )
        peer_screen_lines.append(
            f"{peer.get('symbol')}: reported quarter {peer.get('latest_reported_quarter') or 'unknown'}; "
            f"quarterly revenue growth YoY {_percent(peer_metrics.get('quarterly_revenue_growth_yoy'))}; "
            f"operating margin TTM {_percent(peer_metrics.get('operating_margin_ttm'))}; "
            f"trailing P/E {_money(peer_metrics.get('trailing_pe'))}x. {delta_text} "
            f"Overview source IDs: {', '.join(peer.get('source_ids') or []) or 'not attached'}."
        )
    sections = [
        {
            "heading": "Mandate and company context",
            "content": [
                f"Objective: {goal}",
                f"{name} operates in {overview.get('industry') or 'an industry not classified by the source'} within {overview.get('sector') or 'an unclassified sector'}.",
                f"Comparable set used: {peer_names}.",
            ],
        },
        {
            "heading": "Historical financial performance",
            "content": [
                f"Latest annual statement period: {latest_trend.get('fiscal_date_ending') or 'unavailable'}; currency: {latest_trend.get('currency') or 'unknown'}; income-statement source IDs: {', '.join(latest_trend.get('source_ids') or []) or 'not attached'}.",
                f"Annual revenue: {_money(latest_trend.get('revenue'))}; year-over-year growth: {_percent(latest_trend.get('revenue_growth_yoy'))}; gross margin: {_percent(latest_trend.get('gross_margin'))}; operating margin: {_percent(latest_trend.get('operating_margin'))}; net margin: {_percent(latest_trend.get('net_margin'))}.",
                f"Balance-sheet current ratio: {_money(balance_metrics.get('current_ratio'))}; debt/equity: {_money(balance_metrics.get('debt_to_equity'))}; source IDs: {', '.join(balance_metrics.get('source_ids') or []) or 'not attached'}.",
                f"Annual free-cash-flow proxy: {_money(cash_generation.get('free_cash_flow_proxy'))} {cash_generation.get('currency') or '(currency unknown)'}; matching-period FCF margin: {_percent(cash_generation.get('free_cash_flow_margin'))}; source IDs: {', '.join(cash_generation.get('source_ids') or []) or 'not attached'}.",
                str(performance.get("limitation") or "Statement-level historical analysis was unavailable."),
            ],
        },
        {
            "heading": "Peer operating screen",
            "content": peer_screen_lines + excluded_peer_lines + [
                str(peer_screen.get("methodology") or "No validated peer overview was available."),
                str(peer_screen.get("limitation") or "Peer accounting and reporting-period comparability was not established."),
            ],
        },
        {
            "heading": "Valuation",
            "content": [
                view,
                f"DCF value per share: {_money(valuation.get('dcf_value_per_share'))} {valuation.get('currency') or '(currency unknown)'}; comps value per share: {_money(valuation.get('comps_value_per_share'))} {valuation.get('currency') or '(currency unknown)'}; market price: {_money(valuation.get('market_price'))} {valuation.get('market_currency') or '(currency unknown)'}.",
                dcf_basis_note,
                *([fcff_memo_note] if fcff_memo_note else []),
                valuation.get("price_comparison_reason") or "Valuation and market price use the same sourced currency.",
                str(comparables.get("reason")) if comparables.get("reason") else "Comparable valuation used the audited peer inputs shown in this run.",
                f"Discount rate {assumptions.get('discount_rate', 0):.2%}; terminal growth {assumptions.get('terminal_growth_rate', 0):.2%}; explicit forecast {len(assumptions.get('forecast_growth_rates') or [])} years.",
            ],
        },
        {
            "heading": "Earnings and operating signals",
            "content": [
                f"Latest sourced period: {earnings.get('latest_reported_period') or 'unavailable'}.",
                f"Latest revenue: {_money(earnings.get('latest_revenue'))}; latest net income: {_money(earnings.get('latest_net_income'))}; reporting currency: {earnings.get('latest_reported_currency') or 'unknown'}.",
                f"Quarterly revenue growth YoY: {_percent(earnings.get('quarterly_revenue_growth_yoy'))}; quarterly earnings growth YoY: {_percent(earnings.get('quarterly_earnings_growth_yoy'))}.",
            ],
        },
        {
            "heading": "Decision framework",
            "content": [
                "Treat valuation as a range, rerun the sensitivity grid with decision-maker assumptions, and investigate every high-severity risk before acting.",
                "Headlines and provider sentiment are evidence inputs, not a substitute for reading material filings, transcripts, and guidance.",
            ],
        },
    ]
    sec_facts = company.get("sec_facts") or {}
    if sec_facts:
        fact_lines = []
        material_checks = [item for item in analysis.get("statement_cross_checks") or []
                           if item.get("status") == "difference_over_5_pct"]
        discrepancy_lines = [
            f"Review {item['statement_type']} {item['period_type']} {item['period_end']} {item['metric']}: "
            f"primary provider {item['provider_value']} versus SEC {item['sec_value']} {item['currency']}; "
            f"SEC accession {item['sec_accession']}."
            for item in material_checks[:8]
        ]
        for concept in sec_facts.get("facts", [])[:7]:
            observations = concept.get("observations") or []
            if observations:
                latest = observations[0]
                fact_lines.append(
                    f"{concept.get('label') or concept.get('concept')}: {latest.get('value')} {latest.get('unit')} "
                    f"for period ending {latest.get('end')} ({latest.get('form')} filed {latest.get('filed')}, "
                    f"accession {latest.get('accession')})."
                )
        sections.append({
            "heading": "SEC filing cross-check",
            "content": fact_lines + discrepancy_lines + [
                "The 5% difference screen compares matching period and currency, not accounting policy or filing context. "
                "SEC partial reports can fill missing periods or replace incomplete provider reports as labeled in the financials; "
                "verify accession, period and unit before relying on the valuation."
            ],
        })
    return {
        "title": f"{name} ({symbol}) - Investment Research Memo",
        "summary": (
            f"Falcon analyzed {name}, {'built a traced DCF' if analysis.get('dcf', {}).get('outputs') else 'recorded why a DCF was unavailable'}, compared available peer fundamentals, "
            f"and produced an evidence-linked risk register. {view} This is analysis, not investment advice."
        ),
        "sections": sections,
    }


def _statement_net_debt(balance_sheet: Mapping[str, Any] | None) -> float | None:
    values = dict((balance_sheet or {}).get("values") or {})
    total_debt = _first_number(values, "short_long_term_debt_total", "total_debt")
    if total_debt is None:
        current_debt = _first_number(values, "current_debt", "short_term_debt")
        long_debt = _first_number(values, "long_term_debt", "long_term_debt_noncurrent")
        if current_debt is not None and long_debt is not None:
            total_debt = current_debt + long_debt
    cash = _first_number(
        values,
        "cash_and_short_term_investments",
        "cash_cash_equivalents_and_short_term_investments",
        "cash_and_cash_equivalents_at_carrying_value",
        "cash_and_equivalents",
    )
    if total_debt is None or cash is None or total_debt < 0 or cash < 0:
        return None
    return total_debt - cash


def _report_has_valuation_inputs(statement_name: str, report: Mapping[str, Any]) -> bool:
    if not _currency(report.get("reported_currency")):
        return False
    if statement_name == "cash_flow":
        return (
            _latest_metric(report, "operating_cashflow", "operating_cash_flow") is not None
            and _latest_metric(report, "capital_expenditures", "capital_expenditure") is not None
        )
    if statement_name == "balance_sheet":
        return _statement_net_debt(report) is not None
    return False


def _currency(value: Any) -> str | None:
    text = str(value or "").strip()
    # Minor-unit price labels must never collapse into major-unit currencies.
    # A GBp quote is not a GBP quote even though uppercasing would equate them.
    if text in {"GBp", "ZAc", "ILA"}:
        return text
    normalized = text.upper()
    return normalized if re.fullmatch(r"[A-Z]{3}", normalized) else None


def _latest_metric(report: Mapping[str, Any] | None, *keys: str) -> float | None:
    values = dict((report or {}).get("values") or {})
    return _first_number(values, *keys)


def _first_number(values: Mapping[str, Any], *keys: str) -> float | None:
    for key in keys:
        parsed = _optional_number(values.get(key))
        if parsed is not None:
            return parsed
    return None


def _supplied_or_default(
    values: Mapping[str, Any], key: str, default: float, default_source: str
) -> tuple[float, str]:
    if values.get(key) is None:
        return default, default_source
    return _finite_rate(values[key], key), "User supplied"


def _normalize_symbol(value: Any, field: str) -> str:
    symbol = str(value or "").strip().upper()
    if not _SYMBOL.fullmatch(symbol):
        raise ValueError(f"{field} is not a valid market symbol.")
    return symbol


def _normalize_comparisons(value: Any, primary: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise ValueError("comparison_symbols must be a list.")
    result: list[str] = []
    for raw in value:
        symbol = _normalize_symbol(raw, "comparison_symbols")
        if symbol != primary and symbol not in result:
            result.append(symbol)
    if len(result) > 8:
        raise ValueError("At most eight comparison symbols are supported per run.")
    return result


def _optional_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _finite(value: Any, field: str) -> float:
    number = _optional_number(value)
    if number is None:
        raise ValueError(f"{field} must be a finite number.")
    return number


def _positive(value: Any, field: str) -> float:
    number = _finite(value, field)
    if number <= 0:
        raise ValueError(f"{field} must be greater than zero.")
    return number


def _finite_rate(value: Any, field: str) -> float:
    number = _finite(value, field)
    if number <= -1 or number > 2:
        raise ValueError(f"{field} must be greater than -1 and no more than 2 as a decimal fraction.")
    return number


def _deduplicate_sources(sources: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for source in sources:
        key = str(source.get("citation_id") or source.get("url") or "")
        if not key or key in seen:
            continue
        seen.add(key)
        result.append(dict(source))
    return result


def _news_article_sources(news_data: Mapping[str, Any], *, retrieved_at: str) -> list[dict[str, Any]]:
    sources: list[dict[str, Any]] = []
    for article in news_data.get("articles", []) or []:
        url = str(article.get("url") or "")
        if not url:
            continue
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
        sources.append(
            {
                "citation_id": f"news-{digest}",
                "provider": article.get("source") or "original publisher",
                "dataset": "NEWS_ARTICLE",
                "title": article.get("title") or "Market news article",
                "url": url,
                "retrieved_at": retrieved_at,
                "as_of": article.get("published_at"),
                "parameters": {"symbols": list(news_data.get("symbols") or [])},
                "notes": ["Original article URL returned by the configured finance news provider.",
                          "Retrieval time records the news API observation, not an independent visit to the publisher page."],
            }
        )
    return sources


def _unique(values: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(str(value) for value in values if value))


def _nested(value: Mapping[str, Any], *keys: str) -> Any:
    current: Any = value
    for key in keys:
        if not isinstance(current, Mapping):
            return None
        current = current.get(key)
    return current


def _money(value: Any) -> str:
    number = _optional_number(value)
    return "not available" if number is None else f"{number:,.2f}"


def _percent(value: Any) -> str:
    number = _optional_number(value)
    return "not available" if number is None else f"{number:.1%}"


def _emit(
    callback: ProgressCallback | None,
    step: str,
    message: str,
    percent: int,
    payload: Mapping[str, Any] | None = None,
) -> None:
    if callback:
        callback(step, message, percent, payload)
