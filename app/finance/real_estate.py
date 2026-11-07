"""Auditable income-property underwriting calculations."""

from __future__ import annotations

import math

from app.finance.audit import build_audit_result, calculation_step, require_non_negative, require_rate


def analyze_income_property(*, purchase_price: float, monthly_rent: float, vacancy_rate: float,
                            annual_operating_expenses: float, annual_capex_reserve: float = 0,
                            loan_amount: float = 0, annual_interest_rate: float = 0,
                            loan_term_years: int = 30) -> dict:
    price = require_non_negative(purchase_price, "purchase_price")
    if price <= 0:
        raise ValueError("purchase_price must be greater than zero")
    rent = require_non_negative(monthly_rent, "monthly_rent")
    vacancy = require_rate(vacancy_rate, "vacancy_rate")
    if not 0 <= vacancy <= 1:
        raise ValueError("vacancy_rate must be between 0 and 1")
    expenses = require_non_negative(annual_operating_expenses, "annual_operating_expenses")
    capex = require_non_negative(annual_capex_reserve, "annual_capex_reserve")
    loan = require_non_negative(loan_amount, "loan_amount")
    if loan > price:
        raise ValueError("loan_amount cannot exceed purchase_price")
    rate = require_rate(annual_interest_rate, "annual_interest_rate")
    if rate < 0:
        raise ValueError("annual_interest_rate cannot be negative")
    if isinstance(loan_term_years, bool) or not isinstance(loan_term_years, int) or loan_term_years <= 0:
        raise ValueError("loan_term_years must be a positive integer")

    gross_income = rent * 12
    effective_income = gross_income * (1 - vacancy)
    noi = effective_income - expenses
    cap_rate = noi / price
    monthly_rate = rate / 12
    payments = loan_term_years * 12
    # log1p/expm1 retain precision near zero and avoid overflowing (1+r)^n.
    monthly_debt_service = 0.0 if loan == 0 else (
        loan / payments if monthly_rate == 0 else
        loan * monthly_rate / -math.expm1(-payments * math.log1p(monthly_rate))
    )
    annual_debt_service = monthly_debt_service * 12
    cash_flow = noi - capex - annual_debt_service
    equity = price - loan
    cash_on_cash = cash_flow / equity if equity > 0 else None
    dscr = noi / annual_debt_service if annual_debt_service > 0 else None
    if any(value is not None and not math.isfinite(value) for value in (
        gross_income, effective_income, noi, cap_rate, monthly_debt_service,
        annual_debt_service, cash_flow, equity, cash_on_cash, dscr,
    )):
        raise ValueError("Property inputs produce results outside the supported numeric range")
    warnings = []
    if noi <= 0:
        warnings.append("Net operating income is non-positive.")
    if dscr is not None and dscr < 1.25:
        warnings.append("Debt-service coverage is below 1.25x.")
    if equity == 0:
        warnings.append("Cash-on-cash return is undefined at zero initial equity.")

    return build_audit_result(
        analysis_type="income_property_underwriting",
        inputs={"purchase_price": price, "monthly_rent": rent, "vacancy_rate": vacancy,
                "annual_operating_expenses": expenses, "annual_capex_reserve": capex,
                "loan_amount": loan, "annual_interest_rate": rate, "loan_term_years": loan_term_years},
        formulas=[
            {"name": "noi", "expression": "NOI = Monthly Rent × 12 × (1 − Vacancy Rate) − Operating Expenses"},
            {"name": "cap_rate", "expression": "Cap Rate = NOI / Purchase Price"},
            {"name": "monthly_debt_service", "expression": "Payment = Loan × r / (1 − (1+r)^(-n)); r = Annual Rate / 12; n = Years × 12; at r=0, Payment = Loan / n"},
            {"name": "dscr", "expression": "DSCR = NOI / Annual Debt Service"},
            {"name": "cash_on_cash", "expression": "Cash-on-Cash = Pre-tax Cash Flow / Initial Equity"},
        ],
        methodology=["Uses stabilized annual income and expenses.", "Uses a fully amortizing fixed-rate loan.",
                     "Excludes taxes, closing costs, appreciation, sale proceeds, and depreciation."],
        warnings=warnings,
        calculation_trace=[calculation_step("property_underwriting", "Calculate income, debt service and equity returns.",
                                            formula="NOI, cap rate, amortizing debt service, DSCR and cash-on-cash",
                                            inputs={"gross_income": gross_income, "equity": equity},
                                            result={"noi": noi, "annual_debt_service": annual_debt_service,
                                                    "cash_flow": cash_flow})],
        outputs={"gross_scheduled_income": gross_income, "effective_gross_income": effective_income,
                 "net_operating_income": noi, "cap_rate": cap_rate, "monthly_debt_service": monthly_debt_service,
                 "annual_debt_service": annual_debt_service, "debt_service_coverage_ratio": dscr,
                 "annual_pre_tax_cash_flow": cash_flow, "initial_equity": equity, "cash_on_cash_return": cash_on_cash},
    )
