import type { FinanceCompanyAnalysis } from "./api";

export interface FinanceRevisionDraft {
  primarySymbol: string;
  comparisonSymbols: string;
  goal: string;
  discountRate: string;
  terminalGrowthRate: string;
  forecastGrowthRates: string;
  baseFreeCashFlow: string;
  fcffComponents: {
    ebit: string;
    taxRate: string;
    depreciation: string;
    capex: string;
    workingCapital: string;
    currency: string;
    periodEnd: string;
    source: string;
  } | null;
  netDebt: string;
  sharesOutstanding: string;
}

function percent(value: unknown): string {
  return typeof value === "number" && Number.isFinite(value) ? String(Number((value * 100).toFixed(6))) : "";
}

function priorUserOverride(value: unknown, source: unknown): string {
  return typeof value === "number" && Number.isFinite(value) &&
    typeof source === "string" && source.startsWith("User supplied") ? String(value) : "";
}

export function financeRevisionDraft(output: FinanceCompanyAnalysis): FinanceRevisionDraft {
  const assumptions = output.assumptions || {};
  const fcff = assumptions.fcff_calculation && typeof assumptions.fcff_calculation === "object"
    ? assumptions.fcff_calculation as Record<string, unknown> : null;
  const inputs = fcff?.inputs && typeof fcff.inputs === "object" ? fcff.inputs as Record<string, unknown> : null;
  const asNumber = (value: unknown): string => typeof value === "number" && Number.isFinite(value) ? String(value) : "";
  return {
    primarySymbol: output.primary_symbol,
    comparisonSymbols: (output.comparison_symbols || []).join(", "),
    goal: output.goal,
    discountRate: percent(assumptions.discount_rate),
    terminalGrowthRate: percent(assumptions.terminal_growth_rate),
    forecastGrowthRates: Array.isArray(assumptions.forecast_growth_rates)
      ? assumptions.forecast_growth_rates.map(percent).filter(Boolean).join(", ") : "",
    baseFreeCashFlow: priorUserOverride(assumptions.base_free_cash_flow, assumptions.base_free_cash_flow_source),
    fcffComponents: fcff && inputs ? {
      ebit: asNumber(inputs.ebit),
      taxRate: percent(inputs.tax_rate),
      depreciation: asNumber(inputs.depreciation_and_amortization),
      capex: asNumber(inputs.capital_expenditures),
      workingCapital: asNumber(inputs.change_in_net_working_capital),
      currency: typeof fcff.currency === "string" ? fcff.currency : "",
      periodEnd: typeof fcff.period_end === "string" ? fcff.period_end : "",
      source: typeof fcff.source_reference === "string" ? fcff.source_reference : "",
    } : null,
    netDebt: priorUserOverride(assumptions.net_debt, assumptions.net_debt_source),
    sharesOutstanding: priorUserOverride(assumptions.shares_outstanding, assumptions.shares_outstanding_source),
  };
}
