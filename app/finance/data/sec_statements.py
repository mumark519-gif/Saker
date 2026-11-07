"""Conservative, accession-matched partial statements from SEC company facts.

Never combine values from different filings into one report or convert a
year-to-date 10-Q cash-flow value into an isolated quarter by subtraction.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any, Mapping

CONCEPT_FIELDS: dict[str, tuple[str, str]] = {
    "RevenueFromContractWithCustomerExcludingAssessedTax": ("income_statement", "total_revenue"),
    "Revenues": ("income_statement", "total_revenue"),
    "SalesRevenueNet": ("income_statement", "total_revenue"),
    "NetIncomeLoss": ("income_statement", "net_income"),
    "OperatingIncomeLoss": ("income_statement", "operating_income"),
    "EarningsPerShareDiluted": ("income_statement", "diluted_eps"),
    "Assets": ("balance_sheet", "total_assets"),
    "Liabilities": ("balance_sheet", "total_liabilities"),
    "StockholdersEquity": ("balance_sheet", "stockholders_equity"),
    "CashAndCashEquivalentsAtCarryingValue": ("balance_sheet", "cash_and_cash_equivalents_at_carrying_value"),
    "LongTermDebtNoncurrent": ("balance_sheet", "long_term_debt"),
    "LongTermDebtCurrent": ("balance_sheet", "current_debt"),
    "ShortTermBorrowings": ("balance_sheet", "current_debt"),
    "NetCashProvidedByUsedInOperatingActivities": ("cash_flow", "operating_cashflow"),
    "PaymentsToAcquirePropertyPlantAndEquipment": ("cash_flow", "capital_expenditures"),
}


def partial_statements_from_facts(
    facts: Mapping[str, Any], *, as_of: date | None = None,
) -> tuple[dict[str, list[dict[str, Any]]], list[str]]:
    """Build incomplete but auditable reports from exact SEC filing contexts."""
    groups: dict[tuple[str, str, str, str, str, str], dict[str, Any]] = {}
    warnings: list[str] = []
    excluded_future = 0
    excluded_inconsistent = 0
    for concept in facts.get("facts") or []:
        tag = concept.get("concept")
        mapping = CONCEPT_FIELDS.get(tag)
        if not mapping:
            continue
        statement, field = mapping
        for observation in concept.get("observations") or []:
            accession = observation.get("accession")
            end = observation.get("end")
            start = observation.get("start")
            form = observation.get("form")
            filed = observation.get("filed")
            if not all(isinstance(value, str) for value in (accession, end, form, filed)):
                continue
            try:
                end_date = date.fromisoformat(end)
                filed_date = date.fromisoformat(filed)
            except ValueError:
                continue
            if filed_date < end_date:
                excluded_inconsistent += 1
                continue
            if as_of is not None and (end_date > as_of or filed_date > as_of):
                excluded_future += 1
                continue
            if statement == "balance_sheet":
                if start is not None:
                    continue
                period_type = "annual" if form.startswith("10-K") else "quarterly" if form.startswith("10-Q") else None
                group_start = ""
            else:
                if not isinstance(start, str):
                    continue
                try:
                    duration = (date.fromisoformat(end) - date.fromisoformat(start)).days
                except ValueError:
                    continue
                if 335 <= duration <= 395 and form.startswith("10-K"):
                    period_type = "annual"
                elif 61 <= duration <= 121 and form.startswith("10-Q"):
                    period_type = "quarterly"
                else:
                    # 10-Q year-to-date values are not quarter values.
                    continue
                group_start = start
            if period_type is None:
                continue
            key = (statement, period_type, group_start, end, accession, filed)
            group = groups.setdefault(key, {
                "statement_type": statement, "period_type": period_type,
                "fiscal_date_ending": end, "reported_currency": "USD", "values": {},
                "source_provider": "sec_edgar", "source_accession": accession,
                "source_url": observation.get("filing_url"), "source_filed_at": observation.get("filed"),
                "source_concepts": {}, "normalization": "sec_xbrl_partial",
                "_conflicts": set(),
            })
            if field in group["_conflicts"]:
                continue
            value = observation.get("value")
            previous = group["values"].get(field)
            if previous is not None and previous != value:
                group["values"].pop(field, None)
                group["source_concepts"].pop(field, None)
                group["_conflicts"].add(field)
                warnings.append(f"SEC {statement} {end} accession {accession} has conflicting tags for {field}; that metric was excluded.")
                continue
            group["values"][field] = value
            group["source_concepts"][field] = tag

    output: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for group in groups.values():
        if not group["values"]:
            continue
        group.pop("_conflicts")
        output[group["statement_type"]].append(group)
    for statement in ("income_statement", "balance_sheet", "cash_flow"):
        ordered = sorted(output[statement], key=lambda row: (row["fiscal_date_ending"], row["source_filed_at"] or ""), reverse=True)
        deduplicated = []
        seen = set()
        for report in ordered:
            key = (report["period_type"], report["fiscal_date_ending"])
            if key in seen:
                continue
            seen.add(key)
            deduplicated.append(report)
        output[statement] = deduplicated[:13]
    if excluded_future:
        warnings.append(f"Excluded {excluded_future} SEC fact observations with periods or filing dates after the analysis date.")
    if excluded_inconsistent:
        warnings.append(f"Excluded {excluded_inconsistent} SEC fact observations filed before their reported period ended.")
    return dict(output), warnings
