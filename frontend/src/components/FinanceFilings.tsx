import { useState, type FormEvent } from "react";
import { getSecCompanyFacts, getSecFilings, type SecCompanyFactsResult, type SecFilingsResult } from "../lib/api";

export default function FinanceFilings() {
  const [cik, setCik] = useState("");
  const [forms, setForms] = useState("10-K,10-K/A,10-Q,10-Q/A,8-K,8-K/A");
  const [limit, setLimit] = useState(40);
  const [result, setResult] = useState<SecFilingsResult | null>(null);
  const [facts, setFacts] = useState<SecCompanyFactsResult | null>(null);
  const [factsRunning, setFactsRunning] = useState(false);
  const [factsError, setFactsError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (running) return;
    setRunning(true);
    setError(null);
    setResult(null);
    try {
      setResult(await getSecFilings(cik.trim(), forms.trim(), limit));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not retrieve SEC filings. Try again.");
    } finally {
      setRunning(false);
    }
  }

  async function loadFacts() {
    if (factsRunning || !/^[0-9]{1,10}$/.test(cik.trim())) return;
    setFactsRunning(true); setFactsError(null); setFacts(null);
    try { setFacts(await getSecCompanyFacts(cik.trim())); }
    catch (failure) { setFactsError(failure instanceof Error ? failure.message : "Could not retrieve SEC company facts."); }
    finally { setFactsRunning(false); }
  }

  function downloadEvidence() {
    if (!result) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(result, null, 2)], { type: "application/json" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `sec-${result.cik}-filings.json`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return <section className="product-panel finance-form-panel" aria-label="SEC company filings">
    <h2>SEC company filings</h2>
    <p>Find recent company reports by SEC Central Index Key (CIK), then open the original filing.</p>
    <form onSubmit={(event) => void submit(event)}>
      <fieldset disabled={running} className="finance-metric-grid">
        <legend>Filing search</legend>
        <label>Company CIK
          <input required inputMode="numeric" pattern="[0-9]{1,10}" maxLength={10}
            placeholder="For example, 320193" value={cik} onChange={(event) => setCik(event.target.value)} />
        </label>
        <label>Forms (comma separated; blank for all)
          <input maxLength={200} value={forms} onChange={(event) => setForms(event.target.value)} />
        </label>
        <label>Maximum results
          <input type="number" min={1} max={200} step={1} required value={limit}
            onChange={(event) => setLimit(Number(event.target.value))} />
        </label>
        <button type="submit" className="soft-button">{running ? "Retrieving filings…" : "Find filings"}</button>
      </fieldset>
    </form>
    <button type="button" className="soft-button" disabled={factsRunning || !/^[0-9]{1,10}$/.test(cik.trim())} onClick={() => void loadFacts()}>
      {factsRunning ? "Retrieving XBRL facts…" : "Load SEC financial facts"}
    </button>
    {running && <p role="status">Retrieving recent submissions from SEC EDGAR…</p>}
    {error && <p className="finance-error" role="alert">{error}</p>}
    {!result && !running && !error && <p className="finance-inline-empty">Enter a company CIK to retrieve its filings.</p>}
    {result && <div aria-live="polite">
      <h3>{result.name || "Company"} — CIK {result.cik}</h3>
      <p>{result.filings.length} filings returned · Retrieved {new Date(result.source.retrieved_at).toLocaleString()}</p>
      <a href={result.source.url} target="_blank" rel="noopener noreferrer">SEC submissions source</a>{" "}
      <button type="button" className="soft-button" onClick={downloadEvidence}>Download source evidence</button>
      {result.filings.length === 0 && <p className="finance-inline-empty">No matching filings were found in the recent submissions block. Try other form filters.</p>}
      <div className="finance-data-list">
        {result.filings.map((filing) => <article className="finance-data-list-item" key={filing.accessionNumber}>
          <h4><a href={filing.document_url} target="_blank" rel="noopener noreferrer">{filing.form} · Filed {filing.filingDate}</a></h4>
          <p>{filing.primaryDocDescription || filing.form}{filing.reportDate ? ` · Reporting date ${filing.reportDate}` : ""}</p>
          <small>Accession {filing.accessionNumber}</small>
        </article>)}
      </div>
      {result.limitations.map((limitation) => <p key={limitation}>{limitation}</p>)}
    </div>}
    {factsError && <p className="finance-error" role="alert">{factsError}</p>}
    {facts && <div aria-live="polite">
      <h3>{facts.name || "Company"} — reported financial facts</h3>
      <p>Source: <a href={facts.source.url} target="_blank" rel="noopener noreferrer">SEC company facts</a> · retrieved {new Date(facts.source.retrieved_at).toLocaleString()}</p>
      <p>Response SHA-256: <code>{facts.source.response_sha256}</code></p>
      <div className="finance-data-list">{facts.facts.map((concept) => <article className="finance-data-list-item" key={concept.concept}>
        <h4>{concept.label} <small>({concept.concept})</small></h4>
        {!concept.observations.length && <p>No matching 10-K or 10-Q facts in the requested unit.</p>}
        {concept.observations.map((item) => <p key={`${item.accession}:${item.start || "instant"}:${item.end}`}>
          <strong>{item.value.toLocaleString(undefined, { maximumFractionDigits: 8 })} {item.unit}</strong>
          {` · Period ${item.start ? `${item.start} to ` : ""}${item.end} · ${item.form} filed ${item.filed} · `}
          <a href={item.filing_url} target="_blank" rel="noopener noreferrer">accession {item.accession}</a>
        </p>)}
      </article>)}</div>
      {facts.limitations.map((limitation) => <p key={limitation}>{limitation}</p>)}
    </div>}
  </section>;
}
