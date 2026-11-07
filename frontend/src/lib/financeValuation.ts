export interface ValuationSnapshot {
  comparisonAvailable: boolean;
  reason: string | null;
  currency: string | null;
  quoteAsOf: string | null;
  fundamentalsAsOf: string | null;
  fundamentalsCurrent: boolean;
  marketPrice: string;
  dcfValue: string;
  compsValue: string;
  dcfUpside: string;
  compsUpside: string;
  dcfBasisNote: string | null;
  dcfSourceConflictReason: string | null;
}

function record(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown> : {};
}

function text(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

function number(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function amount(value: unknown, currency: string | null): string {
  const numeric = number(value);
  if (numeric === null) return "—";
  const formatted = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(numeric);
  return currency ? `${formatted} ${currency}` : formatted;
}

function percentage(value: unknown): string {
  const numeric = number(value);
  return numeric === null ? "—" : new Intl.NumberFormat(undefined, {
    style: "percent", maximumFractionDigits: 1,
  }).format(numeric);
}

export function valuationSnapshot(raw: unknown): ValuationSnapshot {
  const summary = record(raw);
  const comparisonAvailable = summary.price_comparison_status === "available";
  const currency = text(summary.currency);
  const dcfBasisNote = summary.dcf_evidence_status === "illustrative"
    ? summary.dcf_cash_flow_basis === "operating_cash_flow_less_capex_proxy"
      ? "Illustrative DCF: operating cash flow less capex is a proxy, not verified unlevered free cash flow."
      : summary.dcf_cash_flow_basis === "analyst_supplied_fcff_components_unverified"
        ? "Illustrative DCF: analyst-supplied FCFF components and their source have not been independently verified."
      : "Illustrative DCF: user-supplied cash flow has not been independently verified as unlevered."
    : number(summary.dcf_value_per_share) !== null && !summary.dcf_evidence_status
      ? "This older run does not record the DCF cash-flow basis; inspect its assumptions before relying on it."
      : null;
  return {
    comparisonAvailable,
    reason: text(summary.price_comparison_reason),
    currency,
    quoteAsOf: text(summary.market_price_as_of),
    fundamentalsAsOf: text(summary.fundamentals_as_of),
    fundamentalsCurrent: summary.fundamentals_status === "current",
    marketPrice: amount(summary.market_price, currency),
    dcfValue: amount(summary.dcf_value_per_share, currency),
    compsValue: amount(summary.comps_value_per_share, currency),
    dcfUpside: comparisonAvailable ? percentage(summary.dcf_upside_downside) : "—",
    compsUpside: comparisonAvailable ? percentage(summary.comps_upside_downside) : "—",
    dcfBasisNote,
    dcfSourceConflictReason: text(summary.dcf_source_conflict_reason),
  };
}
