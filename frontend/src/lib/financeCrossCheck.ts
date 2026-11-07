export interface StatementCrossCheck {
  statement_type: string;
  period_type: string;
  period_end: string;
  metric: string;
  currency: string;
  provider: string;
  provider_value: number;
  provider_source_ids: string[];
  sec_value: number;
  comparison_basis: "reported_value" | "spending_magnitude";
  sec_accession: string;
  sec_filing_url: string | null;
  sec_source_id: string;
  difference: number;
  difference_percent: number | null;
  status: "difference_over_5_pct" | "within_5_pct_screen";
}

function record(value: unknown): value is Record<string, unknown> {
  return Boolean(value && typeof value === "object" && !Array.isArray(value));
}

function secFilingUrl(value: unknown): string | null {
  if (typeof value !== "string") return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && url.hostname === "www.sec.gov" &&
      url.pathname.startsWith("/Archives/edgar/data/") && !url.username && !url.password ? value : null;
  } catch { return null; }
}

export function statementCrossChecks(value: unknown): StatementCrossCheck[] {
  if (!Array.isArray(value)) return [];
  return value.filter(record).flatMap(item => {
    const required = ["statement_type", "period_type", "period_end", "metric", "currency",
      "provider", "sec_accession", "sec_source_id"] as const;
    if (required.some(key => typeof item[key] !== "string") ||
      typeof item.provider_value !== "number" || !Number.isFinite(item.provider_value) ||
      typeof item.sec_value !== "number" || !Number.isFinite(item.sec_value) ||
      typeof item.difference !== "number" || !Number.isFinite(item.difference) ||
      !["difference_over_5_pct", "within_5_pct_screen"].includes(String(item.status))) return [];
    return [{
      statement_type: String(item.statement_type), period_type: String(item.period_type),
      period_end: String(item.period_end), metric: String(item.metric), currency: String(item.currency),
      provider: String(item.provider), provider_value: item.provider_value,
      provider_source_ids: Array.isArray(item.provider_source_ids)
        ? item.provider_source_ids.filter((id): id is string => typeof id === "string") : [],
      sec_value: item.sec_value, sec_accession: String(item.sec_accession),
      comparison_basis: (item.comparison_basis === "spending_magnitude" ? "spending_magnitude" : "reported_value") as StatementCrossCheck["comparison_basis"],
      sec_filing_url: secFilingUrl(item.sec_filing_url), sec_source_id: String(item.sec_source_id),
      difference: item.difference,
      difference_percent: typeof item.difference_percent === "number" && Number.isFinite(item.difference_percent)
        ? item.difference_percent : null,
      status: item.status as StatementCrossCheck["status"],
    }];
  }).sort((a, b) => Number(b.status === "difference_over_5_pct") - Number(a.status === "difference_over_5_pct") ||
    b.period_end.localeCompare(a.period_end) || a.metric.localeCompare(b.metric));
}

export function crossCheckAmount(value: number, currency: string): string {
  return `${new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }).format(value)} ${currency}`;
}

export function crossCheckDifference(row: StatementCrossCheck): string {
  if (row.difference_percent === null) return row.difference === 0 ? "0%" : "SEC baseline is zero";
  return `${(row.difference_percent * 100).toFixed(1)}%`;
}

export function crossCheckSignedAmount(row: StatementCrossCheck): string {
  return `${new Intl.NumberFormat("en-US", { maximumFractionDigits: 2, signDisplay: "exceptZero" }).format(row.difference)} ${row.currency}`;
}
