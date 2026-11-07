"""Generate editable, auditable artifacts for Falcon Finance workflows."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.services.artifact_storage import artifact_metadata, delete_generated_artifact, store_generated_artifacts

_logger = logging.getLogger(__name__)

_SAFE_NAME = re.compile(r"[^A-Za-z0-9_.-]+")
_NAVY = "111827"
_BLUE = "2563EB"
_PALE_BLUE = "DBEAFE"
_PALE_GRAY = "F3F4F6"
_GREEN = "047857"
_RED = "B91C1C"
_WHITE = "FFFFFF"


def create_finance_artifacts(
    *,
    output_directory: Path,
    username: str,
    run_id: str,
    result: Mapping[str, Any],
    spreadsheet: bool = True,
    memo: bool = True,
) -> list[dict[str, object]]:
    """Create the requested finance outputs and return public metadata."""

    output_directory.mkdir(parents=True, exist_ok=True)
    symbol = _safe_filename(str(result.get("primary_symbol") or "company"))
    identifier = _safe_filename(str(run_id or "analysis"))[:24]
    workbook_path = output_directory / f"{symbol}-{identifier}-valuation.xlsx"
    memo_path = output_directory / f"{symbol}-{identifier}-investment-memo.docx"
    planned_paths = [path for wanted, path in ((spreadsheet, workbook_path), (memo, memo_path)) if wanted]
    if any(path.exists() for path in planned_paths):
        raise FileExistsError("A Finance run artifact already exists")
    artifacts: list[dict[str, object]] = []
    try:
        if spreadsheet:
            create_valuation_workbook(workbook_path, result)
            artifacts.append(_run_artifact_metadata(workbook_path, run_id))
        if memo:
            create_investment_memo(memo_path, result)
            artifacts.append(_run_artifact_metadata(memo_path, run_id))
        storage_keys = store_generated_artifacts(planned_paths, username)
        for artifact in artifacts:
            if artifact["name"] in storage_keys:
                artifact["storage_key"] = storage_keys[str(artifact["name"])]
    except Exception:
        for path in planned_paths:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                _logger.warning("Could not remove a partial Finance artifact after failure")
        raise
    if storage_keys:
        for path in planned_paths:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                _logger.warning("Could not remove a worker-local Finance artifact after S3 upload")
    return artifacts


def discard_finance_artifacts(
    *, output_directory: Path, username: str, run_id: str,
    artifacts: Sequence[Mapping[str, object]],
) -> None:
    """Discard only outputs generated for this abandoned Finance run."""
    root = output_directory.resolve()
    identifier = _safe_filename(str(run_id or "analysis"))[:24]
    for artifact in artifacts:
        filename = str(artifact.get("name") or "")
        if (Path(filename).name != filename or
                not filename.endswith((f"-{identifier}-valuation.xlsx", f"-{identifier}-investment-memo.docx"))):
            raise ValueError("Finance artifact does not belong to this run")
        path = (root / filename).resolve()
        if path.parent != root:
            raise ValueError("Finance artifact path escapes its output directory")
        key = artifact.get("storage_key")
        if key:
            delete_generated_artifact(str(key), username, filename)
        path.unlink(missing_ok=True)


def _run_artifact_metadata(path: Path, run_id: str) -> dict[str, object]:
    metadata = artifact_metadata(path)
    digest = hashlib.sha256()
    with path.open("rb") as artifact:
        for chunk in iter(lambda: artifact.read(1024 * 1024), b""):
            digest.update(chunk)
    metadata["sha256"] = digest.hexdigest()
    metadata["download"] = f"/api/v1/finance/runs/{run_id}/artifacts/{path.name}"
    return metadata


def create_valuation_workbook(path: Path, result: Mapping[str, Any]) -> None:
    """Build a formula-driven workbook with source and audit sheets."""

    workbook = Workbook()
    summary = workbook.active
    summary.title = "Summary"
    inputs = workbook.create_sheet("Inputs")
    dcf_sheet = workbook.create_sheet("DCF Model")
    sensitivity_sheet = workbook.create_sheet("Sensitivity")
    comps_sheet = workbook.create_sheet("Comparable Companies")
    financials_sheet = workbook.create_sheet("Financials")
    audit_sheet = workbook.create_sheet("Audit Trail")
    sources_sheet = workbook.create_sheet("Sources")

    assumptions = dict(result.get("assumptions") or {})
    company = dict(result.get("company") or {})
    analysis = dict(result.get("analysis") or {})
    quote = dict(company.get("quote") or {})
    overview = dict(company.get("overview") or {})
    financials = dict(company.get("financials_summary") or {})
    dcf = dict(analysis.get("dcf") or {})
    dcf_outputs = dict(dcf.get("outputs") or {})
    base_case = dict(dcf_outputs.get("base_case") or {})
    comp_model = dict(analysis.get("comparables") or {})
    comp_outputs = dict(comp_model.get("outputs") or {})
    consensus = dict(comp_outputs.get("consensus") or {})
    price_comparison_reason = _nested(analysis, "valuation_summary", "price_comparison_reason")
    quote_is_stale = str(price_comparison_reason or "").startswith("Market quote is stale")
    quote_context = quote.get("price_type") or "source date"
    if quote_is_stale:
        quote_context = f"not current (provider tagged {quote_context})"

    _sheet_title(summary, f"Falcon Finance - {result.get('primary_symbol', '')} Investment Analysis", 7)
    summary.append(["Metric", "Value", "Unit / context"])
    summary_rows = [
        ("Company", overview.get("name"), result.get("primary_symbol")),
        ("Quote as of", result.get("as_of"), quote_context),
        ("Market price", quote.get("price"), quote.get("currency") or overview.get("currency")),
        ("DCF value per share", base_case.get("value_per_share"), f"editable model · {assumptions.get('currency') or 'currency unknown'}; original in DCF Model column F"),
        ("Comps value per share", consensus.get("value_per_share"), f"editable peer model · {assumptions.get('currency') or 'currency unknown'}"),
        ("DCF upside / (downside)", _nested(analysis, "valuation_summary", "dcf_upside_downside"), price_comparison_reason or "vs. market price"),
        ("Market capitalization", overview.get("market_capitalization"), overview.get("currency")),
    ]
    for row in summary_rows:
        summary.append(list(row))
    _style_table(summary, 2, summary.max_row, 3)
    dcf_basis = assumptions.get("base_free_cash_flow_basis")
    dcf_status = _nested(analysis, "valuation_summary", "dcf_evidence_status")
    summary["A10"] = "Original DCF cash-flow basis"
    if dcf_status == "unavailable":
        summary["B10"] = "DCF unavailable"
        summary["C10"] = "Required model inputs unavailable"
    elif dcf_basis == "operating_cash_flow_less_capex_proxy":
        summary["B10"] = "Operating cash flow less capex"
        summary["C10"] = "Not verified unlevered FCF; review after edits"
    elif dcf_basis == "user_supplied_unverified":
        summary["B10"] = "User-supplied cash flow"
        summary["C10"] = "Not verified as unlevered; review after edits"
    else:
        summary["B10"] = "Basis not recorded"
        summary["C10"] = "Review Inputs before using the DCF"
    for cell in summary[10][:3]:
        cell.font = Font(name="Arial", size=10, bold=True, color=_NAVY)
        cell.fill = PatternFill("solid", fgColor=_PALE_BLUE)
    summary["B5"].number_format = '#,##0.00'
    summary["B6"].number_format = '#,##0.00'
    summary["B7"].number_format = '#,##0.00'
    summary["B8"].number_format = '0.0%'
    summary["B9"].number_format = '#,##0'
    summary.freeze_panes = "A3"

    _sheet_title(inputs, "Model Inputs", 5)
    inputs.append(["Input", "Value", "Source / convention", "Editable", "Input check"])
    growth_rates = list(assumptions.get("forecast_growth_rates") or [])
    input_rows = [
        ("Base free cash flow", assumptions.get("base_free_cash_flow"), assumptions.get("base_free_cash_flow_source"), "Yes"),
        ("Discount rate", assumptions.get("discount_rate"), assumptions.get("discount_rate_source"), "Yes"),
        ("Terminal growth rate", assumptions.get("terminal_growth_rate"), assumptions.get("terminal_growth_rate_source"), "Yes"),
        ("Net debt", assumptions.get("net_debt"), assumptions.get("net_debt_source"), "Yes"),
        ("Diluted shares", assumptions.get("shares_outstanding"), assumptions.get("shares_outstanding_source"), "Yes"),
    ]
    for row in input_rows:
        inputs.append(list(row))
    for index, rate in enumerate(growth_rates, start=1):
        inputs.append([f"Forecast growth - Year {index}", rate, assumptions.get("forecast_growth_rates_source"), "Yes"])
    for row in range(3, inputs.max_row + 1):
        inputs.cell(row, 5, f'=IF(ISNUMBER(B{row}),"","Missing numeric input")')
    inputs["E7"] = '=IF(NOT(ISNUMBER(B7)),"Missing numeric input",IF(B7<=0,"Must be positive",""))'
    _style_table(inputs, 2, inputs.max_row, 5)
    for cell in ("B4", "B5"):
        inputs[cell].number_format = "0.00%"
    for row in range(8, 8 + len(growth_rates)):
        inputs.cell(row, 2).number_format = "0.0%"
    for row in range(3, inputs.max_row + 1):
        inputs.cell(row, 2).fill = PatternFill("solid", fgColor="FFF7CC")
    source_urls = [str(item.get("url")) for item in result.get("sources", []) if item.get("url")]
    source_comment = "Model source references:\n" + "\n".join(source_urls[:12]) if source_urls else "No external source URL recorded."
    for row in range(3, inputs.max_row + 1):
        inputs.cell(row, 2).comment = Comment(source_comment, "Falcon Finance")
    inputs.freeze_panes = "A3"

    _sheet_title(dcf_sheet, "Discounted Cash Flow Model", 6)
    dcf_sheet.append(["Year", "Growth", "Projected FCF", "Discount factor", "PV of FCF", "Backend audited FCF"])
    for index, rate in enumerate(growth_rates, start=1):
        row = index + 2
        input_growth_row = 7 + index
        dcf_sheet.cell(row, 1, index)
        dcf_sheet.cell(row, 2, f"='Inputs'!B{input_growth_row}")
        if index == 1:
            dcf_sheet.cell(row, 3, f"=IF(AND(ISNUMBER('Inputs'!B3),ISNUMBER('Inputs'!B{input_growth_row})),'Inputs'!B3*(1+B{row}),NA())")
        else:
            dcf_sheet.cell(row, 3, f"=IF(ISNUMBER('Inputs'!B{input_growth_row}),C{row - 1}*(1+B{row}),NA())")
        dcf_sheet.cell(row, 4, f"=IF(AND(ISNUMBER('Inputs'!B4),'Inputs'!B4>-1),1/(1+'Inputs'!B4)^A{row},NA())")
        dcf_sheet.cell(row, 5, f"=C{row}*D{row}")
        projected = list(base_case.get("forecast") or [])
        audited_fcf = (
            projected[index - 1].get("projected_free_cash_flow")
            if index <= len(projected) and isinstance(projected[index - 1], Mapping)
            else None
        )
        dcf_sheet.cell(row, 6, audited_fcf)
    final_projection_row = max(3, 2 + len(growth_rates))
    terminal_row = final_projection_row + 2
    dcf_sheet.cell(terminal_row, 1, "Terminal value")
    dcf_sheet.cell(terminal_row, 3, f"=IF(AND(ISNUMBER('Inputs'!B4),ISNUMBER('Inputs'!B5),'Inputs'!B4>'Inputs'!B5),C{final_projection_row}*(1+'Inputs'!B5)/('Inputs'!B4-'Inputs'!B5),NA())")
    dcf_sheet.cell(terminal_row, 4, f"=1/(1+'Inputs'!B4)^{len(growth_rates)}")
    dcf_sheet.cell(terminal_row, 5, f"=C{terminal_row}*D{terminal_row}")
    enterprise_row = terminal_row + 1
    equity_row = terminal_row + 2
    value_row = terminal_row + 3
    dcf_sheet.cell(enterprise_row, 1, "Enterprise value")
    dcf_sheet.cell(enterprise_row, 5, f"=SUM(E3:E{final_projection_row})+E{terminal_row}")
    dcf_sheet.cell(enterprise_row, 6, base_case.get("enterprise_value"))
    dcf_sheet.cell(equity_row, 1, "Equity value")
    dcf_sheet.cell(equity_row, 5, f"=IF(ISNUMBER('Inputs'!B6),E{enterprise_row}-'Inputs'!B6,NA())")
    dcf_sheet.cell(equity_row, 6, base_case.get("equity_value"))
    dcf_sheet.cell(value_row, 1, "Value per share")
    dcf_sheet.cell(value_row, 5, f"=IF('Inputs'!B7>0,E{equity_row}/'Inputs'!B7,NA())")
    dcf_sheet.cell(value_row, 6, base_case.get("value_per_share"))
    if base_case.get("value_per_share") is not None:
        summary["B6"] = f"='DCF Model'!E{value_row}"
    if _nested(analysis, "valuation_summary", "dcf_upside_downside") is not None:
        summary["B8"] = '=IF(AND(ISNUMBER(B5),B5>0,ISNUMBER(B6)),B6/B5-1,NA())'
    _style_table(dcf_sheet, 2, value_row, 6)
    for row in range(3, value_row + 1):
        dcf_sheet.cell(row, 2).number_format = "0.0%"
        for column in (3, 5, 6):
            dcf_sheet.cell(row, column).number_format = '#,##0.00'
    dcf_sheet.freeze_panes = "A3"

    _sheet_title(sensitivity_sheet, "DCF Value per Share Sensitivity", 5)
    sensitivity_sheet["A2"] = "Discount rate / terminal growth"
    sensitivity = dict(dcf_outputs.get("sensitivity") or {})
    discount_rates = list(sensitivity.get("discount_rates") or [])
    terminal_rates = list(sensitivity.get("terminal_growth_rates") or [])
    for column, rate in enumerate(terminal_rates, start=2):
        offset = rate - assumptions["terminal_growth_rate"]
        cell = sensitivity_sheet.cell(
            2, column, f"=IF(ISNUMBER('Inputs'!$B$5),'Inputs'!$B$5+({offset}),NA())"
        )
        cell.number_format = "0.0%"
    for row, rate in enumerate(discount_rates, start=3):
        offset = rate - assumptions["discount_rate"]
        sensitivity_sheet.cell(
            row, 1, f"=IF(ISNUMBER('Inputs'!$B$4),'Inputs'!$B$4+({offset}),NA())"
        ).number_format = "0.0%"
        for column in range(2, len(terminal_rates) + 2):
            letter = get_column_letter(column)
            cash_flows = f"'DCF Model'!$C$3:$C${final_projection_row}"
            years = f"'DCF Model'!$A$3:$A${final_projection_row}"
            last_cash_flow = f"'DCF Model'!$C${final_projection_row}"
            sensitivity_sheet.cell(
                row,
                column,
                f"=IF(OR(NOT(ISNUMBER($A{row})),NOT(ISNUMBER({letter}$2)),"
                f"$A{row}<={letter}$2,NOT(ISNUMBER('Inputs'!$B$6)),"
                f"NOT(ISNUMBER('Inputs'!$B$7)),'Inputs'!$B$7<=0,"
                f"COUNT({cash_flows})<>{len(growth_rates)}),NA(),"
                f"(SUMPRODUCT({cash_flows},1/(1+$A{row})^{years})"
                f"+{last_cash_flow}*(1+{letter}$2)/($A{row}-{letter}$2)"
                f"/(1+$A{row})^{len(growth_rates)}-'Inputs'!$B$6)/'Inputs'!$B$7)",
            ).number_format = "#,##0.00"
    if discount_rates and terminal_rates:
        _style_table(sensitivity_sheet, 2, 2 + len(discount_rates), 1 + len(terminal_rates))
    sensitivity_sheet.freeze_panes = "B3"

    _sheet_title(comps_sheet, "Comparable Company Analysis", 13)
    comps_sheet.append([
        "Company", "Symbol", "Market cap", "Enterprise value", "Revenue", "EBITDA", "Net income", "Currency", "Source URL",
        "EV/revenue", "EV/EBITDA", "P/E", "Input status",
    ])
    comparison_by_symbol = {str(item.get("symbol")): item for item in result.get("comparison", [])}
    for comparable in comp_outputs.get("comparables", []) or []:
        name = str(comparable.get("name") or "")
        peer = comparison_by_symbol.get(name, {})
        raw = dict(comparable.get("inputs") or {})
        comps_sheet.append([
            _safe_text(peer.get("name") or name),
            _safe_text(name),
            raw.get("market_cap"),
            raw.get("enterprise_value"),
            raw.get("revenue"),
            raw.get("ebitda"),
            raw.get("net_income"),
            raw.get("currency") or _nested(peer, "model_inputs", "currency") or _nested(peer, "overview", "currency"),
            _nested(peer, "source", "url"),
        ])
        peer_row = comps_sheet.max_row
        for output_column, numerator, denominator in ((10, "D", "E"), (11, "D", "F"), (12, "C", "G")):
            comps_sheet.cell(
                peer_row, output_column,
                f'=IF(AND(ISNUMBER({numerator}{peer_row}),{numerator}{peer_row}>0,'
                f'ISNUMBER({denominator}{peer_row}),{denominator}{peer_row}>0),'
                f'{numerator}{peer_row}/{denominator}{peer_row},"")',
            )
        comps_sheet.cell(peer_row, 13, f'=IF(COUNT(J{peer_row}:L{peer_row})>0,"Usable","No valid multiple")')
    last_peer_row = comps_sheet.max_row
    if last_peer_row == 2:
        comps_sheet.append(["No valid comparable-company records were available."])
    else:
        selected_row = last_peer_row + 2
        target_row = selected_row + 1
        implied_row = target_row + 1
        consensus_row = implied_row + 1
        comp_value_row = consensus_row + 1
        comps_sheet.cell(selected_row, 1, "Selected peer multiple (median)")
        comps_sheet.cell(target_row, 1, "Target TTM metric")
        comps_sheet.cell(implied_row, 1, "Implied target equity value")
        comps_sheet.cell(consensus_row, 1, "Median implied equity value")
        comps_sheet.cell(comp_value_row, 1, "Comparable value per share")
        target_financials = dict((comp_model.get("inputs") or {}).get("target_financials") or {})
        for column, metric in ((10, "revenue"), (11, "ebitda"), (12, "net_income")):
            letter = get_column_letter(column)
            comps_sheet.cell(
                selected_row, column,
                f'=IF(COUNT({letter}3:{letter}{last_peer_row})>0,'
                f'MEDIAN({letter}3:{letter}{last_peer_row}),"")',
            )
            comps_sheet.cell(target_row, column, target_financials.get(metric))
            net_debt = "-'Inputs'!B6" if column in (10, 11) else ""
            debt_check = ",ISNUMBER('Inputs'!B6)" if net_debt else ""
            comps_sheet.cell(
                implied_row, column,
                f'=IF(AND(ISNUMBER({letter}{selected_row}),ISNUMBER({letter}{target_row}),'
                f'{letter}{target_row}>0{debt_check}),'
                f'{letter}{selected_row}*{letter}{target_row}{net_debt},"")',
            )
        comps_sheet.cell(
            consensus_row, 10,
            f'=IF(COUNT(J{implied_row}:L{implied_row})>0,MEDIAN(J{implied_row}:L{implied_row}),NA())',
        )
        comps_sheet.cell(
            comp_value_row, 10,
            f'=IF(AND(ISNUMBER(J{consensus_row}),ISNUMBER(\'Inputs\'!B7),\'Inputs\'!B7>0),'
            f'J{consensus_row}/\'Inputs\'!B7,NA())',
        )
        if consensus.get("value_per_share") is not None:
            summary["B7"] = f"='Comparable Companies'!J{comp_value_row}"
    _style_table(comps_sheet, 2, comps_sheet.max_row, 13)
    for row in range(3, last_peer_row + 1):
        for column in range(3, 8):
            comps_sheet.cell(row, column).number_format = '#,##0'
            comps_sheet.cell(row, column).font = Font(color=_BLUE)
        for column in range(10, 13):
            comps_sheet.cell(row, column).number_format = '0.0"x"'
    if last_peer_row > 2:
        for column in range(10, 13):
            comps_sheet.cell(target_row, column).number_format = '#,##0.00'
            comps_sheet.cell(target_row, column).font = Font(color=_BLUE)
            comps_sheet.cell(selected_row, column).number_format = '0.0"x"'
            comps_sheet.cell(implied_row, column).number_format = '#,##0.00'
        comps_sheet.cell(consensus_row, 10).number_format = '#,##0.00'
        comps_sheet.cell(comp_value_row, 10).number_format = '#,##0.00'
    comps_sheet.freeze_panes = "A3"

    _sheet_title(financials_sheet, "Source Financial Statements", 10)
    financials_sheet.append(["Statement", "Period", "Fiscal date", "Metric", "Value", "Currency",
                             "Source provider", "Accession", "Source URL", "SEC concept"])
    for statement_name in ("income_statement", "balance_sheet", "cash_flow"):
        for report in financials.get(statement_name, []) or []:
            for metric, value in (report.get("values") or {}).items():
                financials_sheet.append([
                    statement_name.replace("_", " ").title(),
                    report.get("period_type"),
                    report.get("fiscal_date_ending"),
                    _safe_text(metric),
                    _safe_text(value) if isinstance(value, str) else value,
                    report.get("reported_currency"),
                    report.get("source_provider") or "market_data_provider",
                    report.get("source_accession"),
                    report.get("source_url"),
                    (report.get("source_concepts") or {}).get(metric),
                ])
    if financials_sheet.max_row == 2:
        financials_sheet.append(["No normalized statement rows were returned."])
    _style_table(financials_sheet, 2, financials_sheet.max_row, 10)
    financials_sheet.freeze_panes = "A3"

    _sheet_title(audit_sheet, "Calculation Audit Trail", 7)
    audit_sheet.append(["Analysis", "Step", "Description", "Formula", "Inputs", "Result", "Contract"])
    for model_name in ("dcf", "comparables"):
        model = dict(analysis.get(model_name) or {})
        for trace in model.get("calculation_trace", []) or []:
            audit_sheet.append([
                model.get("analysis_type") or model_name,
                trace.get("step"),
                _safe_text(trace.get("description")),
                _safe_text(trace.get("formula")),
                json.dumps(trace.get("inputs"), sort_keys=True, default=str),
                json.dumps(trace.get("result"), sort_keys=True, default=str),
                model.get("contract_version"),
            ])
    if audit_sheet.max_row == 2:
        audit_sheet.append(["No calculation trace was produced."])
    _style_table(audit_sheet, 2, audit_sheet.max_row, 7)
    audit_sheet.freeze_panes = "A3"

    _sheet_title(sources_sheet, "Sources and Data Lineage", 9)
    sources_sheet.append([
        "Citation ID", "Provider", "Dataset", "Title", "URL", "Retrieved at", "As of", "Parameters", "Notes",
    ])
    for source in result.get("sources", []) or []:
        sources_sheet.append([
            source.get("citation_id"),
            source.get("provider"),
            source.get("dataset"),
            _safe_text(source.get("title")),
            source.get("url"),
            source.get("retrieved_at"),
            source.get("as_of"),
            json.dumps(source.get("parameters"), sort_keys=True, default=str),
            " | ".join(str(item) for item in source.get("notes", []) or []),
        ])
    _style_table(sources_sheet, 2, sources_sheet.max_row, 9)
    sources_sheet.freeze_panes = "A3"

    chart_values = [
        ("Market price (not current)" if quote_is_stale else "Market price", quote.get("price")),
        ("DCF", base_case.get("value_per_share")),
        ("Comps", consensus.get("value_per_share")),
    ]
    chart_start = 11
    summary.cell(chart_start, 1, "Valuation comparison")
    summary.cell(chart_start, 1).font = Font(bold=True, color=_NAVY)
    for index, (label, value) in enumerate(chart_values, start=chart_start + 1):
        summary.cell(index, 1, label)
        if value is not None:
            summary.cell(index, 2, f"=B{5 + index - chart_start - 1}")
        summary.cell(index, 2).number_format = '#,##0.00'
    if any(value is not None for _, value in chart_values):
        chart = BarChart()
        chart.type = "col"
        chart.style = 10
        chart.title = "Per-share valuation"
        chart.y_axis.title = overview.get("currency") or "Currency"
        chart.height = 7
        chart.width = 13
        chart.add_data(Reference(summary, min_col=2, min_row=chart_start + 1, max_row=chart_start + 3), titles_from_data=False)
        chart.set_categories(Reference(summary, min_col=1, min_row=chart_start + 1, max_row=chart_start + 3))
        summary.add_chart(chart, "D11")

    for sheet in workbook.worksheets:
        _autofit(sheet)
        sheet.sheet_view.showGridLines = False
        sheet.auto_filter.ref = f"A2:{get_column_letter(sheet.max_column)}{sheet.max_row}"
    comps_sheet.auto_filter.ref = f"A2:M{max(2, last_peer_row)}"
    for column in ("J", "K", "L"):
        comps_sheet.column_dimensions[column].width = 17
    workbook.calculation.fullCalcOnLoad = True
    workbook.calculation.forceFullCalc = True
    workbook.calculation.calcMode = "auto"
    workbook.save(path)


def create_investment_memo(path: Path, result: Mapping[str, Any]) -> None:
    """Create an editable investment memo with risks, sources, and disclaimer."""

    document = Document()
    section = document.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.right_margin = Inches(1)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)
    styles = document.styles
    _configure_document_styles(styles)

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.LEFT
    header_run = header.add_run("FALCON FINANCE  |  INVESTMENT RESEARCH")
    _set_run_font(header_run, size=8, color=RGBColor(107, 114, 128), bold=True)

    memo = dict(result.get("memo") or {})
    kicker = document.add_paragraph()
    kicker.paragraph_format.space_after = Pt(3)
    kicker_run = kicker.add_run("INVESTMENT RESEARCH MEMO")
    _set_run_font(kicker_run, size=9, color=RGBColor(37, 99, 235), bold=True)
    title = document.add_paragraph(style="Title")
    title.alignment = WD_ALIGN_PARAGRAPH.LEFT
    title.add_run(str(memo.get("title") or "Falcon Finance Investment Memo"))
    subtitle = document.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(14)
    subtitle_run = subtitle.add_run(
        f"Prepared by Falcon Finance | As of {result.get('as_of') or 'not available'} | Run {result.get('run_id') or ''}"
    )
    _set_run_font(subtitle_run, size=9, color=RGBColor(107, 114, 128), italic=True)
    lead = document.add_paragraph()
    lead.paragraph_format.left_indent = Inches(0.12)
    lead.paragraph_format.space_after = Pt(10)
    lead_run = lead.add_run(str(memo.get("summary") or "No executive summary was produced."))
    _set_run_font(lead_run, size=11, color=RGBColor(31, 58, 95), bold=True)

    for section_data in memo.get("sections", []) or []:
        document.add_heading(str(section_data.get("heading") or "Analysis"), level=1)
        content = section_data.get("content")
        if isinstance(content, Sequence) and not isinstance(content, (str, bytes)):
            for item in content:
                paragraph = document.add_paragraph(str(item), style="List Bullet")
                paragraph.paragraph_format.keep_together = True
        else:
            document.add_paragraph(str(content or "No analysis available."))

    risks = list(_nested(result, "analysis", "risks") or [])
    document.add_heading("Risk register", level=1)
    if risks:
        table = document.add_table(rows=1, cols=4)
        table.alignment = WD_TABLE_ALIGNMENT.LEFT
        table.autofit = False
        table.style = "Table Grid"
        headers = ("Severity", "Risk", "Evidence", "Source or model")
        for index, heading in enumerate(headers):
            table.rows[0].cells[index].text = heading
            _shade_cell(table.rows[0].cells[index], "E8EEF5")
            table.rows[0].cells[index].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            for run in table.rows[0].cells[index].paragraphs[0].runs:
                _set_run_font(run, size=9, color=RGBColor(31, 77, 120), bold=True)
        _repeat_table_header(table.rows[0])
        for risk in risks:
            cells = table.add_row().cells
            cells[0].text = str(risk.get("severity") or "data gap")
            cells[1].text = str(risk.get("title") or "Unspecified risk")
            cells[2].text = str(risk.get("evidence") or "No evidence supplied")
            source_ids = [str(item) for item in risk.get("citation_ids", []) or []]
            cells[3].text = ", ".join(source_ids) if source_ids else (
                "Model calculation" if risk.get("calculation_refs") else "No external source"
            )
            for cell in cells:
                cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
                for paragraph in cell.paragraphs:
                    paragraph.paragraph_format.space_after = Pt(2)
                    for run in paragraph.runs:
                        _set_run_font(run, size=8.5, color=RGBColor(32, 32, 32))
        _set_table_geometry(table, (900, 1900, 4800, 1760))
        model_risks = [risk for risk in risks if risk.get("calculation_refs")]
        if model_risks:
            document.add_heading("Model calculation references", level=2)
            for risk in model_risks:
                document.add_paragraph(
                    f"{risk.get('title') or 'Model risk'}: "
                    + ", ".join(str(ref) for ref in risk.get("calculation_refs") or [])
                )
    else:
        document.add_paragraph("No machine-detectable risk signals were produced; this is not evidence that risks are absent.")

    document.add_heading("Sources and auditability", level=1)
    for source in result.get("sources", []) or []:
        paragraph = document.add_paragraph(style="List Number")
        paragraph.add_run(f"{source.get('citation_id') or 'source'} — {source.get('title') or source.get('dataset')}: ").bold = True
        paragraph.add_run(str(source.get("url") or "URL unavailable"))
        paragraph.add_run(f" (as of {source.get('as_of') or 'not stated'}, retrieved {source.get('retrieved_at') or 'not stated'})")

    document.add_heading("Important limitations", level=1)
    warnings = list(result.get("warnings") or [])
    for warning in warnings:
        document.add_paragraph(str(warning), style="List Bullet")
    document.add_paragraph(
        "This report is an analytical work product, not investment advice. Values depend on stated assumptions and source data. "
        "Users should verify material facts, market-data entitlements, and suitability before making decisions."
    )

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    footer_run = footer.add_run(f"Falcon Finance | {result.get('primary_symbol') or ''} | Page ")
    _set_run_font(footer_run, size=8, color=RGBColor(107, 114, 128))
    _append_page_field(footer)
    document.core_properties.title = str(memo.get("title") or "Falcon Finance Investment Memo")
    document.core_properties.subject = "Auditable company analysis and valuation"
    document.core_properties.author = "Falcon Finance"
    document.save(path)


def _configure_document_styles(styles) -> None:
    """Apply the decision-memo preset as explicit Word style values."""

    normal = styles["Normal"]
    normal.font.name = "Arial"
    normal.font.size = Pt(11)
    _set_style_font_family(normal, "Arial")
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10

    title = styles["Title"]
    title.font.name = "Arial"
    title.font.size = Pt(23)
    title.font.bold = True
    title.font.color.rgb = RGBColor(0, 0, 0)
    _set_style_font_family(title, "Arial")
    title.paragraph_format.space_before = Pt(0)
    title.paragraph_format.space_after = Pt(4)
    title.paragraph_format.keep_with_next = True

    heading_specs = {
        "Heading 1": (16, RGBColor(46, 116, 181), 12, 6),
        "Heading 2": (13, RGBColor(46, 116, 181), 10, 5),
        "Heading 3": (12, RGBColor(31, 77, 120), 8, 4),
    }
    for name, (size, color, before, after) in heading_specs.items():
        style = styles[name]
        style.font.name = "Arial"
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = color
        _set_style_font_family(style, "Arial")
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    for name in ("List Bullet", "List Number"):
        style = styles[name]
        style.font.name = "Arial"
        style.font.size = Pt(11)
        _set_style_font_family(style, "Arial")
        style.paragraph_format.left_indent = Inches(0.5)
        style.paragraph_format.first_line_indent = Inches(-0.25)
        style.paragraph_format.space_after = Pt(8)
        style.paragraph_format.line_spacing = 1.167


def _set_style_font_family(style, name: str) -> None:
    properties = style._element.get_or_add_rPr()
    fonts = properties.rFonts
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        properties.insert(0, fonts)
    fonts.set(qn("w:ascii"), name)
    fonts.set(qn("w:hAnsi"), name)


def _set_run_font(
    run,
    *,
    size: float,
    color: RGBColor,
    bold: bool | None = None,
    italic: bool | None = None,
) -> None:
    run.font.name = "Arial"
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:ascii"), "Arial")
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:hAnsi"), "Arial")
    run.font.size = Pt(size)
    run.font.color.rgb = color
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic


def _set_table_geometry(table, widths: Sequence[int]) -> None:
    if sum(widths) != 9360:
        raise ValueError("Document table widths must total 9360 DXA.")
    table_properties = table._tbl.tblPr
    width = table_properties.first_child_found_in("w:tblW")
    if width is None:
        width = OxmlElement("w:tblW")
        table_properties.append(width)
    width.set(qn("w:type"), "dxa")
    width.set(qn("w:w"), "9360")
    indent = table_properties.first_child_found_in("w:tblInd")
    if indent is None:
        indent = OxmlElement("w:tblInd")
        table_properties.append(indent)
    indent.set(qn("w:type"), "dxa")
    indent.set(qn("w:w"), "120")

    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for value in widths:
        column = OxmlElement("w:gridCol")
        column.set(qn("w:w"), str(value))
        grid.append(column)
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            properties = cell._tc.get_or_add_tcPr()
            cell_width = properties.first_child_found_in("w:tcW")
            if cell_width is None:
                cell_width = OxmlElement("w:tcW")
                properties.append(cell_width)
            cell_width.set(qn("w:type"), "dxa")
            cell_width.set(qn("w:w"), str(widths[index]))
            margins = properties.first_child_found_in("w:tcMar")
            if margins is None:
                margins = OxmlElement("w:tcMar")
                properties.append(margins)
            for edge, value in (("top", 80), ("bottom", 80), ("start", 120), ("end", 120)):
                node = margins.find(qn(f"w:{edge}"))
                if node is None:
                    node = OxmlElement(f"w:{edge}")
                    margins.append(node)
                node.set(qn("w:w"), str(value))
                node.set(qn("w:type"), "dxa")


def _shade_cell(cell, fill: str) -> None:
    properties = cell._tc.get_or_add_tcPr()
    shading = properties.find(qn("w:shd"))
    if shading is None:
        shading = OxmlElement("w:shd")
        properties.append(shading)
    shading.set(qn("w:fill"), fill)


def _repeat_table_header(row) -> None:
    properties = row._tr.get_or_add_trPr()
    repeat = OxmlElement("w:tblHeader")
    repeat.set(qn("w:val"), "true")
    properties.append(repeat)


def _append_page_field(paragraph) -> None:
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = " PAGE "
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = "1"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    for node in (begin, instruction, separate, text, end):
        run._r.append(node)
    _set_run_font(run, size=8, color=RGBColor(107, 114, 128))


def _sheet_title(sheet, title: str, columns: int) -> None:
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(1, columns))
    cell = sheet.cell(1, 1, _safe_text(title))
    cell.fill = PatternFill("solid", fgColor=_NAVY)
    cell.font = Font(color=_WHITE, bold=True, size=15)
    cell.alignment = Alignment(vertical="center")
    sheet.row_dimensions[1].height = 28


def _style_table(sheet, header_row: int, last_row: int, last_column: int) -> None:
    thin = Side(style="thin", color="D1D5DB")
    for cell in sheet[header_row][:last_column]:
        cell.fill = PatternFill("solid", fgColor=_BLUE)
        cell.font = Font(color=_WHITE, bold=True)
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    for row in sheet.iter_rows(min_row=header_row + 1, max_row=max(last_row, header_row), max_col=last_column):
        for cell in row:
            cell.border = Border(bottom=thin)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        if row[0].row % 2 == 0:
            for cell in row:
                cell.fill = PatternFill("solid", fgColor=_PALE_GRAY)


def _autofit(sheet) -> None:
    for index in range(1, sheet.max_column + 1):
        longest = 0
        for cell in sheet.iter_cols(min_col=index, max_col=index, min_row=1, max_row=min(sheet.max_row, 300)):
            for item in cell:
                longest = max(longest, len(str(item.value or "")))
        sheet.column_dimensions[get_column_letter(index)].width = min(max(longest + 2, 11), 48)


def _safe_filename(value: str) -> str:
    return _SAFE_NAME.sub("-", value.strip()).strip(".-") or "analysis"


def _safe_text(value: Any) -> str:
    text = str(value or "")
    return "'" + text if text.startswith(("=", "+", "-", "@")) else text


def _nested(value: Mapping[str, Any], *keys: str) -> Any:
    current: Any = value
    for key in keys:
        if not isinstance(current, Mapping):
            return None
        current = current.get(key)
    return current
