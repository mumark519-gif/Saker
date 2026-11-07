import { useState, type FormEvent } from "react";
import { getFinanceMarketObservation } from "../lib/api";
import { financeMarketError, financeMarketPath, recentMarketPoints, type FinanceMarketKind } from "../lib/financeMarket";

const COMMODITIES = ["GOLD", "SILVER", "WTI", "BRENT", "NATURAL_GAS", "COPPER", "ALUMINUM", "WHEAT", "CORN", "COTTON", "SUGAR", "COFFEE", "ALL_COMMODITIES"];

function record(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown> : {};
}

function display(value: unknown): string {
  if (typeof value === "number" && Number.isFinite(value)) {
    return new Intl.NumberFormat(undefined, { maximumFractionDigits: 6 }).format(value);
  }
  return typeof value === "string" && value.trim() ? value : "—";
}

export default function FinanceMarkets() {
  const [kind, setKind] = useState<FinanceMarketKind>("stock");
  const [symbol, setSymbol] = useState("");
  const [quote, setQuote] = useState("USD");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Record<string, unknown> | null>(null);
  const [lookupLabel, setLookupLabel] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (running) return;
    setError(null);
    setResult(null);
    const requestedSymbol = symbol.trim().toUpperCase();
    const requestedQuote = quote.trim().toUpperCase();
    try {
      financeMarketPath(kind, requestedSymbol, requestedQuote);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Check the market symbol.");
      return;
    }
    setRunning(true);
    try {
      const observation = await getFinanceMarketObservation(kind, requestedSymbol, requestedQuote);
      setResult(observation);
      setLookupLabel(`${requestedSymbol}${kind === "fx" || kind === "crypto" ? `/${requestedQuote}` : ""}`);
    } catch (failure) {
      setError(financeMarketError(failure));
    } finally {
      setRunning(false);
    }
  }

  const citations = Array.isArray(result?.citations) ? result.citations.map(record) : [];
  const points = recentMarketPoints(result?.points);
  const latest = points[0] || {};
  const observationTime = result?.market_time || result?.refreshed_at || latest.date;
  const observedValue = result?.price ?? result?.rate ?? latest.value;
  const unit = result?.currency || result?.quote_currency || result?.unit;
  const warnings = Array.isArray(result?.warnings) ? result.warnings : [];
  const chartPoints = [...points].reverse().filter((point): point is Record<string, unknown> & { value: number } =>
    typeof point.value === "number" && Number.isFinite(point.value));
  const chartMin = chartPoints.length ? Math.min(...chartPoints.map(point => point.value)) : 0;
  const chartMax = chartPoints.length ? Math.max(...chartPoints.map(point => point.value)) : 1;
  const chartSpan = Math.max(chartMax - chartMin, Number.EPSILON);
  const sparkline = chartPoints.length > 1
    ? chartPoints.map((point, index) => {
      const x = (index / (chartPoints.length - 1)) * 100;
      const y = 12 + (76 * (1 - (point.value - chartMin) / chartSpan));
      return `${index ? "L" : "M"}${x.toFixed(2)} ${y.toFixed(2)}`;
    }).join(" ")
    : "";

  return <section className="product-panel finance-form-panel" aria-label="Finance market data">
    <h2>Market data</h2>
    <p>Request a provider observation. Prices can be delayed or end-of-day; check the reported observation time and original source before using them in a decision.</p>
    <form onSubmit={(event) => void submit(event)}>
      <fieldset disabled={running} className="finance-metric-grid">
        <legend>Market lookup</legend>
        <label>Asset class
          <select value={kind} onChange={(event) => { setKind(event.target.value as FinanceMarketKind); setSymbol(""); setResult(null); }}>
            <option value="stock">Stock</option><option value="etf">ETF</option>
            <option value="crypto">Crypto</option><option value="fx">FX</option>
            <option value="commodity">Commodity</option>
          </select>
        </label>
        <label>{kind === "fx" ? "Base currency" : kind === "commodity" ? "Commodity" : "Symbol"}
          {kind === "commodity" ? <select required value={symbol} onChange={(event) => setSymbol(event.target.value)}>
            <option value="">Select a commodity</option>
            {COMMODITIES.map((item) => <option value={item} key={item}>{item.replace(/_/g, " ")}</option>)}
          </select> : <input required value={symbol} maxLength={32} placeholder={kind === "fx" ? "EUR" : kind === "crypto" ? "BTC" : "Ticker"}
            onChange={(event) => setSymbol(event.target.value.toUpperCase())} />}
        </label>
        {(kind === "fx" || kind === "crypto") && <label>Quote currency
          <input required value={quote} maxLength={3} placeholder="USD" onChange={(event) => setQuote(event.target.value.toUpperCase())} />
        </label>}
        <button type="submit" className="soft-button">{running ? "Retrieving…" : "Get market data"}</button>
      </fieldset>
    </form>
    {running && <p role="status">Requesting provider data…</p>}
    {error && <p className="finance-error" role="alert">{error}</p>}
    {!result && !running && !error && <p className="finance-inline-empty">Choose an asset class and symbol to retrieve a sourced observation.</p>}
    {result && <div className="finance-market-result" aria-live="polite">
      <div className="finance-quote-header">
        <div>
          <small>{kind.toUpperCase()}</small>
          <h3>{lookupLabel}</h3>
        </div>
        <div className="finance-quote-price">
          <strong>{display(observedValue)}{display(unit) === "—" ? "" : ` ${display(unit)}`}</strong>
          <span>As of {display(observationTime)}{result.change_percent != null ? ` · ${display(result.change_percent)}` : ""}</span>
        </div>
      </div>
      {sparkline && <div className="finance-sparkline" aria-label="Recent observation sparkline">
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img">
          <path d={`${sparkline} L100 100 L0 100 Z`} fill="currentColor" opacity="0.12" />
          <path d={sparkline} fill="none" stroke="currentColor" strokeWidth="1.8" vectorEffect="non-scaling-stroke" />
        </svg>
      </div>}
      <dl className="finance-metric-grid">
        <div><dt>{kind === "commodity" ? "Latest series value" : "Observed price / rate"}</dt><dd>{display(observedValue)} {display(unit) === "—" ? "" : display(unit)}</dd></div>
        <div><dt>Observation as of</dt><dd>{display(observationTime)}</dd></div>
        <div><dt>Provider price type</dt><dd>{display(result.price_type || result.interval)}</dd></div>
        {result.change_percent != null && <div><dt>Reported change</dt><dd>{display(result.change_percent)}</dd></div>}
      </dl>
      {points.length > 0 && <div className="finance-market-points"><h4>Recent observations</h4>
        <table><thead><tr><th>Date</th><th>Value</th></tr></thead><tbody>
          {points.map((point, index) => <tr key={`${display(point.date)}-${index}`}><td>{display(point.date)}</td><td>{display(point.value)}</td></tr>)}
        </tbody></table>
      </div>}
      {warnings.map((warning, index) => <p key={index} className="finance-prose">{display(warning)}</p>)}
      <h4>Provider sources</h4>
      {citations.length ? <ul className="finance-market-sources">{citations.map((source, index) => {
        const url = typeof source.url === "string" && source.url.startsWith("https://") ? source.url : null;
        return <li key={`${display(source.citation_id)}-${index}`}>
          {url ? <a href={url} target="_blank" rel="noopener noreferrer">{display(source.title)}</a> : display(source.title)}
          <span> · {display(source.provider)} · retrieved {display(source.retrieved_at)} · source as of {display(source.as_of)}</span>
        </li>;
      })}</ul> : <p className="finance-prose">No source citation was returned; verify independently before relying on this observation.</p>}
    </div>}
  </section>;
}
