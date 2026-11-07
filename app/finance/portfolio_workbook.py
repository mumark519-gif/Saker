"""Formula-driven portfolio workbook from a persisted audited calculation."""

from __future__ import annotations

from datetime import date
from io import BytesIO
from typing import Any, Mapping

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

_NAVY = "17324D"
_BLUE = "2563EB"
_GREEN = "047857"
_AMBER = "FFF1C2"
_WHITE = "FFFFFF"
_RATE = '0.0%;(0.0%);–'
_NUMBER = '#,##0.00;(#,##0.00);–'


def _text(sheet: Any, row: int, column: int, value: Any) -> None:
    cell = sheet.cell(row, column, str(value))
    cell.data_type = "s"


def _heading(sheet: Any, row: int, values: list[str]) -> None:
    for column, value in enumerate(values, start=1):
        _text(sheet, row, column, value)
        cell = sheet.cell(row, column)
        cell.fill = PatternFill("solid", fgColor=_NAVY)
        cell.font = Font(name="Arial", size=10, bold=True, color=_WHITE)
        cell.alignment = Alignment(horizontal="center", vertical="center")


def _base(sheet: Any, title: str) -> None:
    sheet.sheet_view.showGridLines = False
    _text(sheet, 2, 1, title)
    sheet["A2"].font = Font(name="Arial", size=14, bold=True, color=_NAVY)
    sheet.column_dimensions["A"].width = 29


def create_portfolio_workbook(result: Mapping[str, Any]) -> bytes:
    """Export a recalculating portfolio model; historical source values stay separate."""

    if result.get("analysis_type") not in {"portfolio_analysis", "market_portfolio_analysis"}:
        raise ValueError("A saved portfolio calculation is required")
    inputs = result["inputs"]
    holdings = inputs["holdings"]
    outputs = result["outputs"]
    count = int(outputs["observation_count"])
    if not holdings or len(holdings) > 100 or not 1 <= count <= 500 or any(len(item["returns"]) != count for item in holdings):
        raise ValueError("Portfolio calculation has inconsistent observations")
    market = result.get("market_data")
    if market and (len(market.get("aligned_dates", [])) != count + 1 or any(
        len(market.get("adjusted_closes", {}).get(item["name"], [])) != count + 1 for item in holdings
    )):
        raise ValueError("Market source prices do not match the aligned return history")

    book = Workbook()
    summary = book.active
    summary.title = "Summary"
    control = book.create_sheet("Holdings")
    returns = book.create_sheet("Returns")
    prices = book.create_sheet("Prices") if market else None
    scenarios = list(inputs.get("scenarios") or [])
    stress = book.create_sheet("Scenarios") if scenarios else None
    source = book.create_sheet("Sources") if market else None
    for sheet, title in ((summary, "Portfolio analysis"), (control, "Holdings and controls"),
                         (returns, "Periodic portfolio returns")):
        _base(sheet, title)
    if prices:
        _base(prices, "Vendor-adjusted weekly closes")
    if stress:
        _base(stress, "Hypothetical one-period shocks")
    if source:
        _base(source, "Market-data sources and limitations")
    summary.sheet_properties.tabColor = _NAVY
    control.sheet_properties.tabColor = _BLUE

    control["A3"] = "Normalize weights (1=yes, 0=no)"
    control["B3"] = int(bool(inputs["normalize_weights"]))
    control["A4"] = "Annual risk-free rate"
    control["B4"] = float(inputs["risk_free_rate"])
    control["B4"].number_format = _RATE
    control["A5"] = "Periods per year"
    control["B5"] = int(inputs["periods_per_year"])
    for address in ("B3", "B4", "B5"):
        control[address].font = Font(name="Arial", size=10, color=_BLUE)
        control[address].fill = PatternFill("solid", fgColor=_AMBER)
    _heading(control, 7, ["Holding", "Input weight", "Effective weight", "Gross weight", "HHI component"])
    first_holding = 8
    last_holding = first_holding + len(holdings) - 1
    for index, holding in enumerate(holdings):
        row = first_holding + index
        _text(control, row, 1, holding["name"])
        control.cell(row, 2, float(holding["weight"]))
        control.cell(row, 3, f'=IF(AND(ISNUMBER(B{row}),OR($B$3=0,AND($B$3=1,SUM($B${first_holding}:$B${last_holding})<>0))),IF($B$3=1,B{row}/SUM($B${first_holding}:$B${last_holding}),B{row}),NA())')
        control.cell(row, 4, f"=ABS(C{row})")
        control.cell(row, 5, f'=IF(SUM($D${first_holding}:$D${last_holding})>0,(D{row}/SUM($D${first_holding}:$D${last_holding}))^2,NA())')
        control.cell(row, 2).fill = PatternFill("solid", fgColor=_AMBER)
        control.cell(row, 2).font = Font(name="Arial", size=10, color=_BLUE)
        for column in (2, 3, 4, 5):
            control.cell(row, column).number_format = _RATE if column != 5 else "0.0000"
    control.column_dimensions["B"].width = 18
    control.column_dimensions["C"].width = 19
    control.column_dimensions["D"].width = 17
    control.column_dimensions["E"].width = 18
    control.freeze_panes = "B8"

    last_asset_column = 1 + len(holdings)
    portfolio_column = last_asset_column + 1
    wealth_column = portfolio_column + 1
    peak_column = wealth_column + 1
    drawdown_column = peak_column + 1
    portfolio_letter = get_column_letter(portfolio_column)
    wealth_letter = get_column_letter(wealth_column)
    peak_letter = get_column_letter(peak_column)
    drawdown_letter = get_column_letter(drawdown_column)
    last_asset_letter = get_column_letter(last_asset_column)
    _text(returns, 3, 1, "Effective weights")
    for index in range(len(holdings)):
        column = 2 + index
        returns.cell(3, column, f"=Holdings!C{first_holding + index}")
        returns.cell(3, column).font = Font(name="Arial", size=10, color=_GREEN)
        returns.cell(3, column).number_format = _RATE
    _heading(returns, 5, ["Observation date" if market else "Period", *[str(item["name"]) for item in holdings],
                          "Portfolio return", "Wealth index", "Running peak", "Drawdown"])
    if prices:
        _heading(prices, 5, ["Observation date", *[str(item["name"]) for item in holdings]])
        for index, day in enumerate(market["aligned_dates"]):
            row = 6 + index
            prices.cell(row, 1, date.fromisoformat(day))
            prices.cell(row, 1).number_format = "yyyy-mm-dd"
            for offset, holding in enumerate(holdings, start=2):
                prices.cell(row, offset, float(market["adjusted_closes"][holding["name"]][index]))
                prices.cell(row, offset).number_format = _NUMBER
        prices.freeze_panes = "B6"
    first_return = 6
    last_return = first_return + count - 1
    for period in range(count):
        row = first_return + period
        if market:
            returns.cell(row, 1, date.fromisoformat(market["aligned_dates"][period + 1]))
            returns.cell(row, 1).number_format = "yyyy-mm-dd"
        else:
            returns.cell(row, 1, period + 1)
        for offset, holding in enumerate(holdings, start=2):
            letter = get_column_letter(offset)
            if market:
                returns.cell(row, offset, f'=IF(AND(ISNUMBER(Prices!{letter}{row}),ISNUMBER(Prices!{letter}{row + 1}),Prices!{letter}{row}>0),Prices!{letter}{row + 1}/Prices!{letter}{row}-1,NA())')
            else:
                returns.cell(row, offset, float(holding["returns"][period]))
                returns.cell(row, offset).fill = PatternFill("solid", fgColor=_AMBER)
                returns.cell(row, offset).font = Font(name="Arial", size=10, color=_BLUE)
            returns.cell(row, offset).number_format = _RATE
        returns.cell(row, portfolio_column, f"=IF(COUNT(B{row}:{last_asset_letter}{row})=COLUMNS(B{row}:{last_asset_letter}{row}),SUMPRODUCT(B{row}:{last_asset_letter}{row},$B$3:${last_asset_letter}$3),NA())")
        returns.cell(row, wealth_column, f"=(1+{portfolio_letter}{row})" if period == 0 else f"={wealth_letter}{row-1}*(1+{portfolio_letter}{row})")
        returns.cell(row, peak_column, f"=MAX(1,{wealth_letter}$6:{wealth_letter}{row})")
        returns.cell(row, drawdown_column, f"={wealth_letter}{row}/{peak_letter}{row}-1")
        for column in (portfolio_column, drawdown_column):
            returns.cell(row, column).number_format = _RATE
        for column in (wealth_column, peak_column):
            returns.cell(row, column).number_format = _NUMBER
    for column in range(2, drawdown_column + 1):
        returns.column_dimensions[get_column_letter(column)].width = 17
    returns.column_dimensions["A"].width = 18
    returns.freeze_panes = "B6"

    _heading(summary, 4, ["Metric", "Editable model", "Backend audited snapshot"])
    summary_rows = [
        ("Observation count", f"=IF(COUNT(Returns!{portfolio_letter}{first_return}:{portfolio_letter}{last_return})=ROWS(Returns!{portfolio_letter}{first_return}:{portfolio_letter}{last_return}),COUNT(Returns!{portfolio_letter}{first_return}:{portfolio_letter}{last_return}),NA())", count, "0"),
        ("Cumulative return", f"=Returns!{wealth_letter}{last_return}-1", outputs["return_metrics"]["total_return"], _RATE),
        ("Annualized geometric return", '=IF(AND(ISNUMBER(B5),B5>0,ISNUMBER(Holdings!B5),Holdings!B5>0,1+B6>0),(1+B6)^(Holdings!B5/B5)-1,NA())', outputs["return_metrics"]["annualized_geometric_return"], _RATE),
        ("Annualized volatility", f"=IF(AND(ISNUMBER(B5),ISNUMBER(Holdings!B5),Holdings!B5>0),IF(B5>1,STDEV.S(Returns!{portfolio_letter}{first_return}:{portfolio_letter}{last_return})*SQRT(Holdings!B5),0),NA())", outputs["risk_metrics"]["annualized_volatility"], _RATE),
        ("Maximum drawdown", f"=-MIN(Returns!{drawdown_letter}{first_return}:{drawdown_letter}{last_return})", outputs["risk_metrics"]["maximum_drawdown"], _RATE),
        ("Net exposure", f"=SUM(Holdings!C{first_holding}:C{last_holding})", outputs["exposure_and_concentration"]["net_exposure"], _RATE),
        ("Gross exposure", f"=SUM(Holdings!D{first_holding}:D{last_holding})", outputs["exposure_and_concentration"]["gross_exposure"], _RATE),
        ("Effective holdings", f"=1/SUM(Holdings!E{first_holding}:E{last_holding})", outputs["exposure_and_concentration"]["effective_number_of_holdings"], _NUMBER),
        ("Sharpe ratio", '=IF(AND(ISNUMBER(Holdings!B4),B8>0),(AVERAGE(Returns!' + f'{portfolio_letter}{first_return}:{portfolio_letter}{last_return}' + ')*Holdings!B5-Holdings!B4)/B8,NA())', outputs["risk_metrics"]["sharpe_ratio"], _NUMBER),
    ]
    for row, (label, formula, original, fmt) in enumerate(summary_rows, start=5):
        _text(summary, row, 1, label)
        summary.cell(row, 2, formula)
        if original is not None:
            summary.cell(row, 3, original)
        summary.cell(row, 2).number_format = fmt
        summary.cell(row, 3).number_format = fmt
    summary.column_dimensions["A"].width = 33
    summary.column_dimensions["B"].width = 22
    summary.column_dimensions["C"].width = 25
    _text(summary, 16, 1, "Price basis" if market else "Input basis")
    _text(summary, 16, 2, "Vendor-adjusted weekly close" if market else "User-supplied aligned returns")
    _text(summary, 17, 1, "Currency")
    _text(summary, 17, 2, market["currency"] if market else "Not supplied")
    _text(summary, 19, 1, "Historical metrics are not forecasts.")

    if stress:
        _heading(stress, 5, ["Holding", "Effective weight", *[str(case["name"]) for case in scenarios]])
        for index, holding in enumerate(holdings):
            row = 6 + index
            _text(stress, row, 1, holding["name"])
            stress.cell(row, 2, f"=Holdings!C{first_holding + index}")
            stress.cell(row, 2).number_format = _RATE
            for case_index, case in enumerate(scenarios):
                column = 3 + case_index
                stress.cell(row, column, float(case["shocks"].get(holding["name"], 0)))
                stress.cell(row, column).number_format = _RATE
                stress.cell(row, column).fill = PatternFill("solid", fgColor=_AMBER)
                stress.cell(row, column).font = Font(name="Arial", size=10, color=_BLUE)
        total_row = 6 + len(holdings)
        _text(stress, total_row, 1, "Portfolio return")
        for case_index, case in enumerate(scenarios):
            column = 3 + case_index
            letter = get_column_letter(column)
            stress.cell(total_row, column, f"=IF(COUNT({letter}6:{letter}{total_row-1})=ROWS({letter}6:{letter}{total_row-1}),SUMPRODUCT($B$6:$B${total_row-1},{letter}6:{letter}{total_row-1}),NA())")
            stress.cell(total_row, column).number_format = _RATE
            _text(summary, 21 + case_index, 1, f"Scenario: {case['name']}")
            summary.cell(21 + case_index, 2, f"=Scenarios!{letter}{total_row}")
            summary.cell(21 + case_index, 3, outputs["stress_scenarios"][case_index]["portfolio_return"])
            for summary_column in (2, 3):
                summary.cell(21 + case_index, summary_column).number_format = _RATE
        stress.column_dimensions["A"].width = 28
        for column in range(2, len(scenarios) + 3):
            stress.column_dimensions[get_column_letter(column)].width = 19
        stress.freeze_panes = "C6"

    if source:
        _heading(source, 4, ["Provider", "Dataset", "As of", "Retrieved", "URL"])
        for index, citation in enumerate(market["citations"], start=5):
            for column, key in enumerate(("provider", "dataset", "as_of", "retrieved_at", "url"), start=1):
                _text(source, index, column, citation.get(key) or "")
        note_row = 7 + len(market["citations"])
        for warning in result.get("warnings", []):
            _text(source, note_row, 1, warning)
            note_row += 1
        source.column_dimensions["A"].width = 23
        source.column_dimensions["B"].width = 36
        source.column_dimensions["C"].width = 16
        source.column_dimensions["D"].width = 28
        source.column_dimensions["E"].width = 78
        source.freeze_panes = "A5"

    output = BytesIO()
    book.save(output)
    return output.getvalue()
