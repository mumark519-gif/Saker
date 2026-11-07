export type FinanceMarketKind = "stock" | "etf" | "fx" | "crypto" | "commodity";

export function financeMarketError(failure: unknown): string {
  if (!(failure instanceof Error)) return "Could not retrieve market data.";
  const candidate = failure as Error & { status?: number; retryAfterSeconds?: number | null };
  if (candidate.status === 429 && typeof candidate.retryAfterSeconds === "number") {
    const minutes = Math.ceil(candidate.retryAfterSeconds / 60);
    return `${candidate.message} Try again in about ${minutes >= 120 ? `${Math.ceil(minutes / 60)} hours` : `${minutes} minutes`}.`;
  }
  return candidate.message;
}

export function recentMarketPoints(raw: unknown, limit = 12): Array<Record<string, unknown>> {
  if (!Array.isArray(raw)) return [];
  return raw.filter((point): point is Record<string, unknown> =>
    point !== null && typeof point === "object" && !Array.isArray(point)
    && typeof point.date === "string" && typeof point.value === "number" && Number.isFinite(point.value)
  ).sort((a, b) => String(b.date).localeCompare(String(a.date))).slice(0, limit);
}

const COMMODITIES = new Set([
  "WTI", "BRENT", "NATURAL_GAS", "COPPER", "ALUMINUM", "WHEAT", "CORN",
  "COTTON", "SUGAR", "COFFEE", "ALL_COMMODITIES", "GOLD", "SILVER", "XAU", "XAG",
]);

export function financeMarketPath(kind: FinanceMarketKind, rawSymbol: string, rawQuote = "USD"): string {
  const symbol = rawSymbol.trim().toUpperCase();
  const quote = rawQuote.trim().toUpperCase();
  if (kind === "stock" || kind === "etf") {
    if (!/^[A-Z0-9][A-Z0-9.^_-]{0,31}$/.test(symbol)) throw new Error("Enter a valid stock or ETF ticker.");
    return `/finance/market/quote?${new URLSearchParams({ symbol, asset_type: kind })}`;
  }
  if (kind === "fx") {
    if (!/^[A-Z]{3}$/.test(symbol) || !/^[A-Z]{3}$/.test(quote)) throw new Error("FX requires two three-letter currency codes.");
    return `/finance/market/fx?${new URLSearchParams({ base: symbol, quote })}`;
  }
  if (kind === "crypto") {
    if (!/^[A-Z0-9]{2,12}$/.test(symbol) || !/^[A-Z]{3}$/.test(quote)) throw new Error("Crypto requires a 2–12 character asset and a three-letter quote currency.");
    return `/finance/market/crypto?${new URLSearchParams({ symbol, quote })}`;
  }
  if (kind === "commodity") {
    if (!COMMODITIES.has(symbol)) throw new Error("Choose a supported commodity symbol.");
    return `/finance/market/commodities/${encodeURIComponent(symbol)}?interval=monthly&limit=24`;
  }
  throw new Error("Unsupported market type.");
}
