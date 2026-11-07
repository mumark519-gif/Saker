import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import type { ProductSurface } from "../app/App";
import ProductSwitcher from "./ProductSwitcher";
import {
  ApiError,
  analyzeRealEstate,
  analyzeBudget,
  analyzeFixedRateBond,
  analyzePortfolio,
  analyzeMarketPortfolio,
  analyzeUnitEconomics,
  forecastCashFlow,
  createFinanceRun,
  downloadFinanceArtifact,
  getFinanceRun,
  getFinanceCompanyOverview,
  getFinanceCompanyNewsStories,
  listFinanceRuns,
  retryFinanceRun,
  listSavedFinanceCalculations,
  listProjects,
  saveFinanceCalculation,
  type CreateFinanceRunInput,
  type FinanceArtifact,
  type FinanceCompanyAnalysis,
  type FinanceRun,
  type FinanceRunEvent,
  type NewsStory,
  type Project,
  type SavedFinanceCalculation,
  type AuditedFinanceAnalysis,
  type CashFlowPeriodInput,
  type BudgetCategoryInput,
} from "../lib/api";
import { Icon } from "./ProductView";
import FinanceMonitoring from "./FinanceMonitoring";
import FinanceFilings from "./FinanceFilings";
import FinanceMarkets from "./FinanceMarkets";
import { formatPercentagePointDifference, resolveFinanceRisks } from "../lib/financeEvidence";
import { crossCheckAmount, crossCheckDifference, crossCheckSignedAmount, statementCrossChecks } from "../lib/financeCrossCheck";
import { financeRevisionDraft } from "../lib/financeRevision";
import { financeRunCanRetry, financeRunIsStopped } from "../lib/financeRunState";
import { valuationSnapshot } from "../lib/financeValuation";

type FinanceTab = "overview" | "valuation" | "comparison" | "risks" | "memo";
type FinanceWorkspacePane = "analysis" | "models" | "monitoring" | "filings" | "markets";

const RESULT_TABS: Array<{ id: FinanceTab; label: string }> = [
  { id: "overview", label: "Overview" },
  { id: "valuation", label: "Valuation" },
  { id: "comparison", label: "Comparison" },
  { id: "risks", label: "Risks & events" },
  { id: "memo", label: "Memo" },
];


function humanize(value: string): string {
  return value
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function formatDate(value?: string | null, includeTime = true): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;

  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    year: date.getFullYear() !== new Date().getFullYear() ? "numeric" : undefined,
    hour: includeTime ? "numeric" : undefined,
    minute: includeTime ? "2-digit" : undefined,
  }).format(date);
}

function downloadBlob(blob: Blob, name: string) {
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = name;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
}

function formatBytes(value?: number): string {
  if (value == null || !Number.isFinite(value)) return "";
  if (value < 1024) return `${value} B`;
  if (value < 1024 ** 2) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / 1024 ** 2).toFixed(1)} MB`;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function formatScalar(key: string, value: unknown): string {
  if (value == null) return "—";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value !== "number") return String(value);

  const normalizedKey = key.toLowerCase();
  const looksLikeRate = /(rate|margin|growth|yield|return|weight|share|percent|wacc)/.test(normalizedKey);
  if (looksLikeRate && Math.abs(value) <= 2) {
    return new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 2 }).format(value);
  }

  const looksLikeMoney = /(price|revenue|income|cash|value|cap|debt|ebit|sales|earnings|fcf)/.test(normalizedKey);
  if (looksLikeMoney && Math.abs(value) >= 1_000) {
    return new Intl.NumberFormat(undefined, {
      notation: "compact",
      maximumFractionDigits: 2,
    }).format(value);
  }

  return new Intl.NumberFormat(undefined, { maximumFractionDigits: 3 }).format(value);
}

function displayError(error: unknown, fallback: string): string {
  if (error instanceof ApiError && error.status >= 500) return "Falcon Finance is temporarily unavailable. Your inputs are preserved; please try again shortly.";
  if (error instanceof ApiError || error instanceof Error) return error.message;
  return fallback;
}

function DataView({ value, empty = "No data was returned for this section." }: { value: unknown; empty?: string }) {
  if (value == null || value === "") {
    return <InlineEmpty text={empty} />;
  }

  if (Array.isArray(value)) {
    if (!value.length) return <InlineEmpty text={empty} />;

    return (
      <div className="finance-data-list">
        {value.map((item, index) => (
          <div className="finance-data-list-item" key={index}>
            {isRecord(item) ? <DataView value={item} /> : <span>{formatScalar("value", item)}</span>}
          </div>
        ))}
      </div>
    );
  }

  if (isRecord(value)) {
    const entries = Object.entries(value).filter(([, item]) => item != null && item !== "");
    if (!entries.length) return <InlineEmpty text={empty} />;

    const scalars = entries.filter(([, item]) => !Array.isArray(item) && !isRecord(item));
    const nested = entries.filter(([, item]) => Array.isArray(item) || isRecord(item));

    return (
      <>
        {scalars.length > 0 && (
          <dl className="finance-metric-grid">
            {scalars.map(([key, item]) => (
              <div key={key}>
                <dt>{humanize(key)}</dt>
                <dd>{formatScalar(key, item)}</dd>
              </div>
            ))}
          </dl>
        )}
        {nested.length > 0 && (
          <div className="finance-nested-data">
            {nested.map(([key, item]) => (
              <section key={key}>
                <h4>{humanize(key)}</h4>
                <DataView value={item} />
              </section>
            ))}
          </div>
        )}
      </>
    );
  }

  return <p className="finance-prose">{formatScalar("value", value)}</p>;
}

function InlineEmpty({ text }: { text: string }) {
  return <div className="finance-inline-empty">{text}</div>;
}

function SectionCard({ title, eyebrow, children }: { title: string; eyebrow?: string; children: ReactNode }) {
  return (
    <section className="finance-section-card">
      <div className="finance-section-heading">
        {eyebrow && <span>{eyebrow}</span>}
        <h3>{title}</h3>
      </div>
      {children}
    </section>
  );
}

function RunStatus({ status }: { status: string }) {
  const normalized = status.toLowerCase();
  return (
    <span className={`finance-status finance-status-${normalized}`}>
      <i aria-hidden="true" />
      {humanize(normalized)}
    </span>
  );
}

function runSymbol(run: FinanceRun): string {
  return run.output?.primary_symbol || "Finance run";
}

function progressForRun(run: FinanceRun): number {
  if (run.status === "completed") return 100;
  if (["failed", "cancelled", "canceled"].includes(run.status)) return 100;

  const eventProgress = [...(run.events || [])].reverse().find((event) => {
    if (!isRecord(event.payload)) return false;
    return typeof event.payload.progress === "number" || typeof event.payload.percent === "number";
  });

  if (eventProgress && isRecord(eventProgress.payload)) {
    const raw = Number(eventProgress.payload.progress ?? eventProgress.payload.percent);
    if (Number.isFinite(raw)) return Math.max(0, Math.min(100, raw <= 1 ? raw * 100 : raw));
  }

  if (run.status === "queued" || run.status === "pending") return 8;
  return Math.min(88, 20 + (run.events?.length || 0) * 11);
}

function ActivityTimeline({ run }: { run: FinanceRun }) {
  const events = run.events || [];
  const progress = progressForRun(run);

  return (
    <section className="finance-activity" aria-live="polite">
      <div className="finance-activity-head">
        <div>
          <span>RUN ACTIVITY</span>
          <strong>{financeRunIsStopped(run) ? "Execution log" : "Analysis in progress"}</strong>
        </div>
        <b>{Math.round(progress)}%</b>
      </div>
      <div className={`finance-progress${financeRunIsStopped(run) ? " terminal" : ""}`}>
        <span style={{ width: `${progress}%` }} />
      </div>
      <div className="finance-events">
        {events.length ? (
          events.map((event, index) => <EventRow event={event} index={index} key={`${event.created_at || "event"}-${index}`} />)
        ) : (
          <div className="finance-event finance-event-placeholder">
            <i />
            <div>
              <strong>{run.status === "queued" ? "Run queued" : "Preparing analysis"}</strong>
              <small>Updates will appear here as Falcon completes each stage.</small>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}

function EventRow({ event, index }: { event: FinanceRunEvent; index: number }) {
  return (
    <div className="finance-event">
      <i className={index === 0 ? "current" : ""} />
      <div>
        <strong>{event.message || humanize(event.type)}</strong>
        <small>{formatDate(event.created_at)} · {humanize(event.type)}</small>
      </div>
    </div>
  );
}

function AnalysisOverview({ output }: { output: FinanceCompanyAnalysis }) {
  const secFacts = output.company?.sec_facts;
  const secSource = isRecord(secFacts) && isRecord(secFacts.source) ? secFacts.source : null;
  const secUrl = typeof secSource?.url === "string" && secSource.url.startsWith("https://data.sec.gov/") ? secSource.url : null;
  return (
    <div className="finance-result-grid">
      <SectionCard eyebrow={output.primary_symbol} title="Company overview">
        <DataView value={output.company?.overview} />
      </SectionCard>
      <SectionCard title="Market snapshot" eyebrow={`AS OF ${formatDate(output.as_of, false)}`}>
        <DataView value={output.company?.quote} />
      </SectionCard>
      <SectionCard title="Financials" eyebrow="FUNDAMENTALS">
        <DataView value={output.company?.financials_summary} />
      </SectionCard>
      <SectionCard title="Historical performance" eyebrow="TRACED RATIOS">
        <DataView value={output.analysis?.financial_performance} empty="Comparable annual financial statements were unavailable." />
      </SectionCard>
      {isRecord(secFacts) && <div className="finance-crosscheck-panel"><SectionCard title="SEC filing cross-check" eyebrow="REPORTED XBRL FACTS">
        <p>Only matching periods and currencies are screened. A difference over 5% requires filing review; a smaller difference is not accounting reconciliation. SEC partial reports may fill missing periods or replace incomplete provider reports where labeled.</p>
        <FinanceStatementCrossCheckTable output={output} />
        {secUrl && <p><a href={secUrl} target="_blank" rel="noopener noreferrer">Open original SEC company facts</a></p>}
        <details><summary>Inspect underlying US-GAAP observations</summary><DataView value={secFacts.facts} empty="No supported US-GAAP facts were returned." /></details>
      </SectionCard></div>}
      <SectionCard title="Earnings view" eyebrow="ANALYSIS">
        <DataView value={output.analysis?.earnings} />
      </SectionCard>
      <SectionCard title="Model assumptions" eyebrow="INPUTS">
        <DataView value={output.assumptions} />
      </SectionCard>
    </div>
  );
}

function FinanceStatementCrossCheckTable({ output }: { output: FinanceCompanyAnalysis }) {
  const rows = statementCrossChecks(output.analysis?.statement_cross_checks);
  const sourceLink = (id: string, label: string) => {
    const index = output.sources.findIndex(source => source.citation_id === id);
    return index >= 0 ? <a href={`#finance-source-${index}`} key={id}>{label}</a> : <span key={id}>{label} (unresolved)</span>;
  };
  if (!rows.length) return <p>No comparable provider and SEC metrics were available for the same period and currency.</p>;
  return <div className="finance-crosscheck-table"><table>
    <thead><tr><th>Statement / period</th><th>Metric</th><th>Primary provider</th><th>SEC filed value</th><th>Difference</th><th>Evidence</th></tr></thead>
    <tbody>{rows.map((row, index) => <tr className={row.status === "difference_over_5_pct" ? "material" : ""} key={`${row.statement_type}:${row.period_type}:${row.period_end}:${row.metric}:${index}`}>
      <td>{humanize(row.statement_type)}<small>{row.period_type} · {row.period_end}</small></td>
      <th scope="row">{humanize(row.metric)}</th>
      <td>{crossCheckAmount(row.provider_value, row.currency)}<small>{row.provider}</small></td>
      <td>{crossCheckAmount(row.sec_value, row.currency)}<small>Accession {row.sec_accession}</small></td>
      <td><strong>{crossCheckDifference(row)}</strong><small>{row.comparison_basis === "spending_magnitude" ? "Primary spend magnitude − SEC" : "Primary − SEC"}: {crossCheckSignedAmount(row)}</small><small>{row.status === "difference_over_5_pct" ? "Review difference" : "Within 5% screen"}</small></td>
      <td><div className="finance-crosscheck-links">{row.provider_source_ids.map(id => sourceLink(id, "Provider citation"))}{sourceLink(row.sec_source_id, "SEC dataset")}{row.sec_filing_url && <a href={row.sec_filing_url} target="_blank" rel="noopener noreferrer">Original filing ↗</a>}</div></td>
    </tr>)}</tbody>
  </table></div>;
}

function ValuationView({ output }: { output: FinanceCompanyAnalysis }) {
  const summary = valuationSnapshot(output.analysis?.valuation_summary);
  return (
    <div className="finance-result-grid finance-result-grid-two">
      <div className="finance-valuation-summary-card">
      <SectionCard title="Valuation snapshot" eyebrow="MODEL VS. MARKET">
        <div className="finance-valuation-summary">
          <p className={summary.comparisonAvailable ? "finance-valuation-available" : "finance-valuation-withheld"}>
            {summary.comparisonAvailable
              ? summary.dcfSourceConflictReason ? "Comparable market comparison available; DCF signal withheld" : "Market comparison available"
              : "Market comparison withheld"}
          </p>
          {summary.reason && <p className="finance-prose">{summary.reason}</p>}
          {summary.dcfBasisNote && <p className="finance-prose">{summary.dcfBasisNote}</p>}
          {summary.dcfSourceConflictReason && <p className="finance-valuation-withheld">{summary.dcfSourceConflictReason}</p>}
          <dl className="finance-metric-grid">
            <div><dt>Market price</dt><dd>{summary.marketPrice}</dd></div>
            <div><dt>DCF value per share</dt><dd>{summary.dcfValue}</dd></div>
            <div><dt>Comps value per share</dt><dd>{summary.compsValue}</dd></div>
            <div><dt>DCF upside / downside</dt><dd>{summary.dcfUpside}</dd></div>
            <div><dt>Comps upside / downside</dt><dd>{summary.compsUpside}</dd></div>
            <div><dt>Quote as of</dt><dd>{summary.quoteAsOf || "Unavailable"}</dd></div>
            <div><dt>Overview reporting period</dt><dd>{summary.fundamentalsAsOf || "Unavailable"}{summary.fundamentalsCurrent ? "" : " · not current"}</dd></div>
          </dl>
        </div>
      </SectionCard>
      </div>
      <SectionCard title="Discounted cash flow" eyebrow="ILLUSTRATIVE MODEL">
        <DataView value={output.analysis?.dcf} empty="A DCF result was not available for this company." />
      </SectionCard>
      {Boolean(output.assumptions?.fcff_calculation) && <SectionCard title="Analyst FCFF calculation" eyebrow="UNVERIFIED INPUTS">
        <DataView value={output.assumptions.fcff_calculation} />
      </SectionCard>}
      <SectionCard title="Comparable valuation" eyebrow="RELATIVE VALUE">
        <DataView value={output.analysis?.comparables} empty="Comparable-company valuation was not available." />
      </SectionCard>
    </div>
  );
}

function ComparisonView({ output }: { output: FinanceCompanyAnalysis }) {
  if (!output.comparison?.length) {
    return <InlineEmpty text="No comparison companies were included in this run." />;
  }

  return (
    <div className="finance-comparison-grid">
      <SectionCard title="Operating peer screen" eyebrow="SOURCE-BACKED METRICS">
        <PeerOperatingScreen output={output} />
      </SectionCard>
      {output.comparison.map((company, index) => {
        const symbol = String(company.symbol || company.ticker || output.comparison_symbols[index] || `Peer ${index + 1}`);
        return (
          <SectionCard title={symbol} eyebrow={index === 0 ? "PEER SET" : `PEER ${index + 1}`} key={`${symbol}-${index}`}>
            <DataView value={company} />
          </SectionCard>
        );
      })}
    </div>
  );
}

function PeerOperatingScreen({ output }: { output: FinanceCompanyAnalysis }) {
  const screen = output.analysis?.peer_comparison;
  if (!isRecord(screen) || !Array.isArray(screen.peers) || !screen.peers.length) {
    return <InlineEmpty text="No comparable peer metrics were available." />;
  }
  const primary = isRecord(screen.primary) ? screen.primary : {};
  const primaryMetrics = isRecord(primary.metrics) ? primary.metrics : {};
  const percent = (value: unknown) => typeof value === "number" && Number.isFinite(value)
    ? `${(value * 100).toFixed(1)}%` : "—";
  const multiple = (value: unknown) => typeof value === "number" && Number.isFinite(value)
    ? `${value.toFixed(1)}x` : "—";
  const metrics = [
    { key: "quarterly_revenue_growth_yoy", label: "Revenue growth YoY", format: percent },
    { key: "operating_margin_ttm", label: "Operating margin TTM", format: percent },
    { key: "profit_margin", label: "Profit margin", format: percent },
    { key: "return_on_equity_ttm", label: "Return on equity TTM", format: percent },
    { key: "trailing_pe", label: "Trailing P/E", format: multiple },
    { key: "ev_to_revenue", label: "EV / revenue", format: multiple },
    { key: "ev_to_ebitda", label: "EV / EBITDA", format: multiple },
    { key: "beta", label: "Beta", format: (value: unknown) => typeof value === "number" && Number.isFinite(value) ? value.toFixed(2) : "—" },
  ];
  const sourceLinks = (row: Record<string, unknown>) => (Array.isArray(row.source_ids) ? row.source_ids : [])
    .filter((id): id is string => typeof id === "string")
    .map((id) => {
      const index = (output.sources || []).findIndex((source) => source.citation_id === id);
      return index >= 0 ? <a href={`#finance-source-${index}`} key={id}>{id}</a> : <span key={id}>Unresolved: {id}</span>;
    });
  return <div className="finance-peer-screen">
    <p>Primary: {String(primary.symbol || output.primary_symbol)} · quarter ended {String(primary.latest_reported_quarter || "unknown")}</p>
    <div className="finance-risk-evidence">{sourceLinks(primary)}</div>
    {screen.peers.filter(isRecord).map((peer, index) => {
      const peerMetrics = isRecord(peer.metrics) ? peer.metrics : {};
      const deltas = isRecord(peer.operating_deltas_percentage_points) ? peer.operating_deltas_percentage_points : {};
      return <section key={`${String(peer.symbol || "peer")}-${index}`}>
        <h4>{String(peer.symbol || `Peer ${index + 1}`)} · quarter ended {String(peer.latest_reported_quarter || "unknown")}</h4>
        <p>{peer.comparison_status === "periods_nearby" ? `Quarter ends ${peer.period_gap_days} days apart; operating differences are primary minus peer.` : "Quarter ends are too far apart or unverified; operating differences are withheld."}</p>
        <table><thead><tr><th>Metric</th><th>Primary</th><th>Peer</th><th>Difference</th></tr></thead><tbody>
          {metrics.map(({ key, label, format }) => <tr key={key}><th>{label}</th><td>{format(primaryMetrics[key])}</td><td>{format(peerMetrics[key])}</td><td>{formatPercentagePointDifference(deltas[key])}</td></tr>)}
        </tbody></table>
        <div className="finance-risk-evidence">{sourceLinks(peer)}</div>
      </section>;
    })}
    <p>{String(screen.limitation || "Provider metrics require independent review.")}</p>
  </div>;
}

function RisksView({ output }: { output: FinanceCompanyAnalysis }) {
  const risks = resolveFinanceRisks(output.analysis?.risks, output.sources || []);
  return (
    <div className="finance-result-grid finance-result-grid-two">
      <SectionCard title="Key risks" eyebrow="DOWNSIDE">
        {risks.length ? <div className="finance-risk-list">{risks.map((risk, index) => <article className="finance-risk" key={`${risk.title}-${index}`}>
          <div className="finance-risk-heading"><span>{humanize(risk.severity)}</span><strong>{risk.title}</strong></div>
          <p>{risk.evidence}</p>
          <div className="finance-risk-evidence">
            {risk.sources.map(({ citationId, sourceIndex, source }) => <a href={`#finance-source-${sourceIndex}`} key={citationId} title={source.title || citationId}>Source {sourceIndex + 1}: {citationId}</a>)}
            {risk.calculationRefs.map((reference) => <span key={reference}>Model: {reference}</span>)}
            {risk.missingCitationIds.map((citationId) => <span className="finance-risk-missing" key={citationId}>Unresolved source: {citationId}</span>)}
            {!risk.sources.length && !risk.calculationRefs.length && !risk.missingCitationIds.length && <span>No external source attached</span>}
          </div>
        </article>)}</div> : <InlineEmpty text="No material risk items were returned." />}
      </SectionCard>
      <SectionCard title="News & events" eyebrow="CATALYSTS">
        <DataView value={output.analysis?.news_events} empty="No recent events were included in the analysis." />
      </SectionCard>
    </div>
  );
}

function MemoView({ output }: { output: FinanceCompanyAnalysis }) {
  if (!output.memo) {
    return <InlineEmpty text="No memo was requested for this run." />;
  }

  return (
    <article className="finance-memo">
      <span>FALCON FINANCE MEMO</span>
      <h2>{output.memo.title}</h2>
      <p className="finance-memo-summary">{output.memo.summary}</p>
      {(output.memo.sections || []).map((section, index) => (
        <section key={`${section.heading}-${index}`}>
          <h3>{section.heading}</h3>
          {Array.isArray(section.content)
            ? <ul>{section.content.map((item, itemIndex) => <li key={itemIndex}>{item}</li>)}</ul>
            : <p>{section.content}</p>}
        </section>
      ))}
    </article>
  );
}

function ResultTab({ tab, output }: { tab: FinanceTab; output: FinanceCompanyAnalysis }) {
  switch (tab) {
    case "overview":
      return <AnalysisOverview output={output} />;
    case "valuation":
      return <ValuationView output={output} />;
    case "comparison":
      return <ComparisonView output={output} />;
    case "risks":
      return <RisksView output={output} />;
    case "memo":
      return <MemoView output={output} />;
  }
}

function CalculationEvidence({ result }: { result: AuditedFinanceAnalysis }) {
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState<{ name: string; download: string; workbook_artifact?: { name: string; download: string } } | null>(null);
  const savedArtifact = result.artifact || saved;
  const [saveError, setSaveError] = useState<string | null>(null);
  useEffect(() => { setSaved(null); setSaveError(null); }, [result]);
  function download() {
    const data = new Blob([JSON.stringify(result, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(data);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `falcon-${result.analysis_type.replace(/[^a-z0-9_-]/gi, "-")}-calculation.json`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  async function save() {
    setSaving(true); setSaveError(null);
    try { setSaved(await saveFinanceCalculation(result)); }
    catch (error) { setSaveError(displayError(error, "Could not save this calculation.")); }
    finally { setSaving(false); }
  }
  async function downloadSaved(artifact: { name: string; download: string }) {
    setSaveError(null);
    try {
      const blob = await downloadFinanceArtifact(artifact.download);
      downloadBlob(blob, artifact.name);
    } catch (error) {
      setSaveError(displayError(error, "Could not download the saved calculation."));
    }
  }
  return <SectionCard title="Calculation evidence">
    {!result.artifact && <button type="button" className="soft-button" disabled={saving} onClick={() => void save()}>
      {saving ? "Saving…" : "Save to Falcon artifacts"}
    </button>}{" "}
    <button type="button" className="soft-button" onClick={download}>Download calculation record</button>
    {savedArtifact && <p role="status">Saved as <button type="button" className="link-button" onClick={() => void downloadSaved(savedArtifact)}>{savedArtifact.name}</button>.</p>}
    {result.report_artifact && <p>Portfolio report: <button type="button" className="link-button" onClick={() => void downloadSaved(result.report_artifact!)}>{result.report_artifact.name}</button></p>}
    {(result.workbook_artifact || saved?.workbook_artifact) && <p>Editable portfolio workbook: <button type="button" className="link-button" onClick={() => void downloadSaved((result.workbook_artifact || saved!.workbook_artifact)!)}>{(result.workbook_artifact || saved?.workbook_artifact)?.name}</button></p>}
    {saveError && <p className="finance-error" role="alert">{saveError}</p>}
    <details><summary>Assumptions used for this result</summary><DataView value={result.inputs} /></details>
    <details><summary>Formulas</summary><DataView value={result.formulas} /></details>
    <details><summary>Calculation steps</summary><DataView value={result.calculation_trace} /></details>
    <p>This record contains the calculated result and its submitted assumptions. Recalculate after editing the form.</p>
  </SectionCard>;
}

function RealEstateModel() {
  const [values, setValues] = useState({ purchasePrice: "300000", monthlyRent: "3000", vacancy: "5",
    operatingExpenses: "10000", capex: "2000", loanAmount: "240000", interestRate: "6", term: "30" });
  const [result, setResult] = useState<AuditedFinanceAnalysis | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const field = (key: keyof typeof values, label: string) => (
    <label><span>{label}</span><input type="number" step={key === "term" ? "1" : "any"} value={values[key]}
      onChange={(event) => setValues((current) => ({ ...current, [key]: event.target.value }))} required /></label>
  );
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setRunning(true); setError(null);
    try {
      setResult(await analyzeRealEstate({
        purchase_price: Number(values.purchasePrice), monthly_rent: Number(values.monthlyRent),
        vacancy_rate: Number(values.vacancy) / 100, annual_operating_expenses: Number(values.operatingExpenses),
        annual_capex_reserve: Number(values.capex), loan_amount: Number(values.loanAmount),
        annual_interest_rate: Number(values.interestRate) / 100, loan_term_years: Number(values.term),
      }));
    } catch (runError) { setError(displayError(runError, "Could not analyze this property.")); }
    finally { setRunning(false); }
  };
  return <div className="finance-launch-grid">
    <section className="product-panel finance-form-panel">
      <div className="panel-heading"><div><h2>Income property</h2><p>Underwrite income, debt service and equity returns.</p></div></div>
      <form className="finance-form" onSubmit={submit}>
        <div className="finance-form-grid">{field("purchasePrice", "Purchase price")}{field("monthlyRent", "Monthly rent")}
          {field("vacancy", "Vacancy %")}{field("operatingExpenses", "Annual operating expenses")}
          {field("capex", "Annual capex reserve")}{field("loanAmount", "Loan amount")}
          {field("interestRate", "Interest rate %")}{field("term", "Loan term years")}</div>
        <button className="primary-button" type="submit" disabled={running}>{running ? "Calculating…" : "Analyze property"}</button>
      </form>
      {error && <div className="finance-error" role="alert">{error}</div>}
    </section>
    <section className="product-panel finance-form-panel">
      <div className="panel-heading"><div><h2>Underwriting result</h2><p>Auditable assumptions and calculated returns.</p></div></div>
      {result ? <><DataView value={result.outputs} />
        {result.warnings.length > 0 && <SectionCard title="Warnings"><DataView value={result.warnings} /></SectionCard>}
        <CalculationEvidence result={result} /></> :
        <InlineEmpty text="Enter property assumptions to calculate NOI, cap rate, DSCR and cash-on-cash return." />}
    </section>
  </div>;
}

function UnitEconomicsModel() {
  const [values, setValues] = useState({ price: "100", variableCost: "40", fixedCosts: "3000",
    units: "100", acquisitionCost: "30", lifetimeUnits: "3" });
  const [result, setResult] = useState<AuditedFinanceAnalysis | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const field = (key: keyof typeof values, label: string) => (
    <label><span>{label}</span><input type="number" step="any" value={values[key]}
      onChange={(event) => setValues((current) => ({ ...current, [key]: event.target.value }))} required /></label>
  );
  const submit = async (event: FormEvent) => {
    event.preventDefault(); setRunning(true); setError(null);
    try {
      setResult(await analyzeUnitEconomics({ selling_price_per_unit: Number(values.price),
        variable_cost_per_unit: Number(values.variableCost), fixed_costs: Number(values.fixedCosts),
        expected_units: Number(values.units), customer_acquisition_cost: Number(values.acquisitionCost),
        customer_lifetime_units: Number(values.lifetimeUnits) }));
    } catch (runError) { setError(displayError(runError, "Could not calculate unit economics.")); }
    finally { setRunning(false); }
  };
  return <div className="finance-launch-grid">
    <section className="product-panel finance-form-panel">
      <div className="panel-heading"><div><h2>Unit economics</h2><p>Model contribution, break-even, profit and customer value.</p></div></div>
      <form className="finance-form" onSubmit={submit}><div className="finance-form-grid">
        {field("price", "Selling price per unit")}{field("variableCost", "Variable cost per unit")}
        {field("fixedCosts", "Fixed costs")}{field("units", "Expected units")}
        {field("acquisitionCost", "Customer acquisition cost")}{field("lifetimeUnits", "Customer lifetime units")}
      </div><button className="primary-button" type="submit" disabled={running}>{running ? "Calculating…" : "Calculate economics"}</button></form>
      {error && <div className="finance-error" role="alert">{error}</div>}
    </section>
    <section className="product-panel finance-form-panel">
      <div className="panel-heading"><div><h2>Economics result</h2><p>Contribution, break-even and profitability evidence.</p></div></div>
      {result ? <><DataView value={result.outputs} />
        {result.warnings.length > 0 && <SectionCard title="Warnings"><DataView value={result.warnings} /></SectionCard>}
        <CalculationEvidence result={result} /></> :
        <InlineEmpty text="Enter operating assumptions to calculate break-even, profit, LTV and CAC payback." />}
    </section>
  </div>;
}

const EMPTY_CASH_PERIOD: CashFlowPeriodInput = { period: "Month 1", revenue: 50000, other_inflows: 0,
  cost_of_goods_sold: 15000, operating_expenses: 20000, capital_expenditures: 5000,
  debt_service: 0, taxes: 0, other_outflows: 0 };

function CashFlowModel() {
  const [openingCash, setOpeningCash] = useState("100000");
  const [periods, setPeriods] = useState<CashFlowPeriodInput[]>([{ ...EMPTY_CASH_PERIOD }, { ...EMPTY_CASH_PERIOD, period: "Month 2" }]);
  const [result, setResult] = useState<AuditedFinanceAnalysis | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const updatePeriod = (index: number, key: keyof CashFlowPeriodInput, value: string) => setPeriods((current) =>
    current.map((period, position) => position === index ? { ...period, [key]: key === "period" ? value : Number(value) } : period));
  const submit = async (event: FormEvent) => {
    event.preventDefault(); setRunning(true); setError(null);
    try { setResult(await forecastCashFlow({ opening_cash: Number(openingCash), periods_per_year: 12, periods })); }
    catch (runError) { setError(displayError(runError, "Could not build the cash-flow forecast.")); }
    finally { setRunning(false); }
  };
  return <div className="finance-launch-grid">
    <section className="product-panel finance-form-panel">
      <div className="panel-heading"><div><h2>Cash-flow forecast</h2><p>Roll cash forward across explicit monthly assumptions.</p></div></div>
      <form className="finance-form" onSubmit={submit}>
        <label><span>Opening cash</span><input type="number" value={openingCash} onChange={(event) => setOpeningCash(event.target.value)} required /></label>
        {periods.map((period, index) => <div className="finance-nested-data" key={index}><section>
          <h4>{period.period || `Period ${index + 1}`}</h4><div className="finance-form-grid">
            <label><span>Period</span><input value={period.period} onChange={(event) => updatePeriod(index, "period", event.target.value)} required /></label>
            {(["revenue", "other_inflows", "cost_of_goods_sold", "operating_expenses", "capital_expenditures", "debt_service", "taxes", "other_outflows"] as const)
              .map((key) => <label key={key}><span>{humanize(key)}</span><input type="number" min="0" value={period[key]}
                onChange={(event) => updatePeriod(index, key, event.target.value)} required /></label>)}
          </div>{periods.length > 1 && <button type="button" className="soft-button" onClick={() => setPeriods((current) => current.filter((_, position) => position !== index))}>Remove period</button>}
        </section></div>)}
        <button type="button" className="soft-button" onClick={() => setPeriods((current) => [...current, { ...EMPTY_CASH_PERIOD, period: `Month ${current.length + 1}` }])}>Add period</button>
        <button className="primary-button" type="submit" disabled={running}>{running ? "Forecasting…" : "Build forecast"}</button>
      </form>{error && <div className="finance-error" role="alert">{error}</div>}
    </section>
    <section className="product-panel finance-form-panel"><div className="panel-heading"><div><h2>Cash outlook</h2><p>Balances, runway and funding warnings.</p></div></div>
      {result ? <><DataView value={result.outputs} />{result.warnings.length > 0 && <SectionCard title="Warnings"><DataView value={result.warnings} /></SectionCard>}
        <CalculationEvidence result={result} /></> : <InlineEmpty text="Add forecast periods to calculate ending cash, burn and runway." />}
    </section>
  </div>;
}

function BudgetModel() {
  const [threshold, setThreshold] = useState("10");
  const [categories, setCategories] = useState<BudgetCategoryInput[]>([
    { name: "Sales", category_type: "revenue", budget: 100000, actual: 108000, favorable_when: "higher" },
    { name: "Payroll", category_type: "expense", budget: 50000, actual: 52000, favorable_when: "lower" },
  ]);
  const [result, setResult] = useState<AuditedFinanceAnalysis | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const update = (index: number, key: keyof BudgetCategoryInput, value: string) => setCategories((current) =>
    current.map((category, position) => position === index ? { ...category,
      [key]: key === "budget" || key === "actual" ? Number(value) : value } as BudgetCategoryInput : category));
  const submit = async (event: FormEvent) => {
    event.preventDefault(); setRunning(true); setError(null);
    try { setResult(await analyzeBudget({ categories, materiality_threshold: Number(threshold) / 100 })); }
    catch (runError) { setError(displayError(runError, "Could not analyze this budget.")); }
    finally { setRunning(false); }
  };
  return <div className="finance-launch-grid">
    <section className="product-panel finance-form-panel">
      <div className="panel-heading"><div><h2>Budget variance</h2><p>Compare actual performance with revenue and expense plans.</p></div></div>
      <form className="finance-form" onSubmit={submit}>
        <label><span>Materiality threshold %</span><input type="number" min="0" value={threshold} onChange={(event) => setThreshold(event.target.value)} required /></label>
        {categories.map((category, index) => <div className="finance-nested-data" key={index}><section><h4>{category.name || `Category ${index + 1}`}</h4>
          <div className="finance-form-grid"><label><span>Name</span><input value={category.name} onChange={(event) => update(index, "name", event.target.value)} required /></label>
            <label><span>Type</span><select value={category.category_type} onChange={(event) => update(index, "category_type", event.target.value)}>
              <option value="revenue">Revenue</option><option value="expense">Expense</option><option value="other">Other</option></select></label>
            <label><span>Budget</span><input type="number" value={category.budget} onChange={(event) => update(index, "budget", event.target.value)} required /></label>
            <label><span>Actual</span><input type="number" value={category.actual} onChange={(event) => update(index, "actual", event.target.value)} required /></label>
            <label><span>Favorable when</span><select value={category.favorable_when || "higher"} onChange={(event) => update(index, "favorable_when", event.target.value)}>
              <option value="higher">Higher</option><option value="lower">Lower</option></select></label></div>
          {categories.length > 1 && <button type="button" className="soft-button" onClick={() => setCategories((current) => current.filter((_, position) => position !== index))}>Remove category</button>}
        </section></div>)}
        <button type="button" className="soft-button" onClick={() => setCategories((current) => [...current, { name: `Category ${current.length + 1}`, category_type: "expense", budget: 0, actual: 0, favorable_when: "lower" }])}>Add category</button>
        <button className="primary-button" type="submit" disabled={running}>{running ? "Analyzing…" : "Analyze budget"}</button>
      </form>{error && <div className="finance-error" role="alert">{error}</div>}
    </section>
    <section className="product-panel finance-form-panel"><div className="panel-heading"><div><h2>Variance result</h2><p>Material variances and operating-plan performance.</p></div></div>
      {result ? <><DataView value={result.outputs} />{result.warnings.length > 0 && <SectionCard title="Warnings"><DataView value={result.warnings} /></SectionCard>}
        <CalculationEvidence result={result} /></> : <InlineEmpty text="Add budget categories to classify material favorable and unfavorable variances." />}
    </section>
  </div>;
}

function PortfolioModel() {
  const [marketMode, setMarketMode] = useState(false);
  const [weeks, setWeeks] = useState(52);
  const [holdings, setHoldings] = useState([
    { name: "NVDA", weight: "60", returns: "2, -1, 3, -2" },
    { name: "AMD", weight: "40", returns: "1, -2, 4, -1" },
  ]);
  const [riskFreeRate, setRiskFreeRate] = useState("4");
  const [periodsPerYear, setPeriodsPerYear] = useState(252);
  const [normalizeWeights, setNormalizeWeights] = useState(false);
  const [confidence, setConfidence] = useState("95");
  const [scenarioName, setScenarioName] = useState("Market selloff");
  const [scenarioShocks, setScenarioShocks] = useState("-20, -30");
  const [result, setResult] = useState<AuditedFinanceAnalysis | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const update = (index: number, key: "name" | "weight" | "returns", value: string) => setHoldings((current) =>
    current.map((holding, position) => position === index ? { ...holding, [key]: value } : holding));
  const submit = async (event: FormEvent) => {
    event.preventDefault(); setRunning(true); setError(null);
    try {
      const parsed = holdings.map((holding) => ({ name: holding.name.trim(), weight: Number(holding.weight) / 100,
        returns: holding.returns.split(/[\s,]+/).filter(Boolean).map((value) => Number(value) / 100) }));
      if (parsed.some((holding) => !holding.name || !Number.isFinite(holding.weight) || (!marketMode && (!holding.returns.length || holding.returns.some((value) => !Number.isFinite(value))))))
        throw new Error("Every holding needs a name and numeric percentage returns.");
      const shockValues = scenarioShocks.split(/[\s,]+/).filter(Boolean).map(Number);
      if (scenarioName.trim() && (shockValues.length !== parsed.length || shockValues.some((value) => !Number.isFinite(value) || value < -100 || value > 1000)))
        throw new Error("Enter one scenario shock percentage per holding, between -100% and 1000%.");
      const scenarios = scenarioName.trim() ? [{ name: scenarioName.trim(), shocks: Object.fromEntries(parsed.map((holding, index) => [holding.name, shockValues[index] / 100])) }] : [];
      setResult(marketMode
        ? await analyzeMarketPortfolio({ holdings: parsed.map((holding) => ({ symbol: holding.name, weight: holding.weight })),
          weeks, risk_free_rate: Number(riskFreeRate) / 100, confidence_level: Number(confidence) / 100,
          normalize_weights: normalizeWeights, scenarios })
        : await analyzePortfolio({ holdings: parsed, periods_per_year: periodsPerYear,
          risk_free_rate: Number(riskFreeRate) / 100, confidence_level: Number(confidence) / 100,
          normalize_weights: normalizeWeights, scenarios }));
    } catch (runError) { setError(displayError(runError, "Could not analyze this portfolio.")); }
    finally { setRunning(false); }
  };
  return <div className="finance-launch-grid">
    <section className="product-panel finance-form-panel"><div className="panel-heading"><div><h2>Portfolio risk</h2><p>Analyze aligned periodic total returns and exposure.</p></div></div>
      <form className="finance-form" onSubmit={submit}><div className="finance-form-grid">
        <label><span>Data source</span><select value={marketMode ? "market" : "manual"} onChange={(event) => { setMarketMode(event.target.value === "market"); setResult(null); }}>
          <option value="manual">My aligned returns</option><option value="market">Provider weekly adjusted prices</option>
        </select></label>
        {marketMode && <label><span>Weeks of history</span><input type="number" min="8" max="260" value={weeks} onChange={(event) => setWeeks(Number(event.target.value))} required /></label>}
        {!marketMode && <label><span>Return frequency</span><select value={periodsPerYear} onChange={(event) => setPeriodsPerYear(Number(event.target.value))}>
          <option value={252}>Trading days (252/year)</option><option value={365}>Calendar days (365/year)</option>
          <option value={52}>Weekly</option><option value={12}>Monthly</option><option value={4}>Quarterly</option><option value={1}>Annual</option>
        </select></label>}
        <label><span>Annual risk-free rate %</span><input type="number" step="any" value={riskFreeRate} onChange={(event) => setRiskFreeRate(event.target.value)} required /></label>
        <label><span>Confidence level %</span><input type="number" step="any" min="1" max="99.9" value={confidence} onChange={(event) => setConfidence(event.target.value)} required /></label></div>
        <label><input type="checkbox" checked={normalizeWeights} onChange={(event) => setNormalizeWeights(event.target.checked)} /> Normalize supplied weights to 100%</label>
        <div className="finance-form-grid"><label><span>Stress scenario name (optional)</span><input value={scenarioName} onChange={(event) => setScenarioName(event.target.value)} /></label>
          <label><span>Holding shocks % (same order, comma-separated)</span><input value={scenarioShocks} onChange={(event) => setScenarioShocks(event.target.value)} placeholder="-20, -30" disabled={!scenarioName.trim()} /></label></div>
        <p>Stress scenarios apply one-period hypothetical price shocks to the effective weights. They are not forecasts or historical VaR.</p>
        <p>{marketMode ? "Uses historical weekly adjusted closes and provider-reported currency. Mixed currencies are rejected; provider access and data coverage are required." : "Use the same dates and return frequency for every holding."} Without normalization, supplied weights are preserved, including unallocated cash or leveraged exposure.</p>
        {holdings.map((holding, index) => <div className="finance-nested-data" key={index}><section><h4>{holding.name || `Holding ${index + 1}`}</h4>
          <div className="finance-form-grid"><label><span>Name or ticker</span><input value={holding.name} onChange={(event) => update(index, "name", event.target.value)} required /></label>
            <label><span>Weight %</span><input type="number" step="any" value={holding.weight} onChange={(event) => update(index, "weight", event.target.value)} required /></label>
            {!marketMode && <label><span>Periodic returns %</span><input value={holding.returns} onChange={(event) => update(index, "returns", event.target.value)} placeholder="2, -1, 3" required /></label>}</div>
          {holdings.length > 1 && <button type="button" className="soft-button" onClick={() => setHoldings((current) => current.filter((_, position) => position !== index))}>Remove holding</button>}
        </section></div>)}
        <button type="button" className="soft-button" onClick={() => setHoldings((current) => [...current, { name: `Asset ${current.length + 1}`, weight: "0", returns: "0, 0, 0, 0" }])}>Add holding</button>
        <button className="primary-button" type="submit" disabled={running}>{running ? "Analyzing…" : "Analyze portfolio"}</button>
      </form>{error && <div className="finance-error" role="alert">{error}</div>}
    </section>
    <section className="product-panel finance-form-panel"><div className="panel-heading"><div><h2>Portfolio result</h2><p>Return, risk, concentration and asset contributions.</p></div></div>
      {result ? <><DataView value={result.outputs} />{"market_data" in result && <SectionCard title="Market data evidence"><DataView value={result.market_data} /></SectionCard>}{result.warnings.length > 0 && <SectionCard title="Warnings"><DataView value={result.warnings} /></SectionCard>}
        <CalculationEvidence result={result} /></> : <InlineEmpty text="Enter aligned return histories to calculate portfolio risk and concentration." />}
    </section>
  </div>;
}

function BondModel() {
  const [values, setValues] = useState({ face: "1000", coupon: "6", maturity: "10", yield: "6", frequency: "2" });
  const [result, setResult] = useState<AuditedFinanceAnalysis | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const field = (key: keyof typeof values, label: string) => <label><span>{label}</span><input type="number" step="any"
    value={values[key]} onChange={(event) => setValues((current) => ({ ...current, [key]: event.target.value }))} required /></label>;
  const submit = async (event: FormEvent) => {
    event.preventDefault(); setRunning(true); setError(null);
    try { setResult(await analyzeFixedRateBond({ face_value: Number(values.face), annual_coupon_rate: Number(values.coupon) / 100,
      years_to_maturity: Number(values.maturity), annual_yield: Number(values.yield) / 100,
      payments_per_year: Number(values.frequency) })); }
    catch (runError) { setError(displayError(runError, "Could not analyze this bond.")); }
    finally { setRunning(false); }
  };
  return <div className="finance-launch-grid">
    <section className="product-panel finance-form-panel"><div className="panel-heading"><div><h2>Fixed-rate bond</h2><p>Price contractual cash flows and interest-rate sensitivity.</p></div></div>
      <form className="finance-form" onSubmit={submit}><div className="finance-form-grid">
        {field("face", "Face value")}{field("coupon", "Annual coupon rate %")}{field("maturity", "Years to maturity")}{field("yield", "Annual yield %")}
        <label><span>Payments per year</span><select value={values.frequency} onChange={(event) => setValues((current) => ({ ...current, frequency: event.target.value }))}>
          <option value="1">Annual</option><option value="2">Semiannual</option><option value="4">Quarterly</option><option value="12">Monthly</option></select></label>
      </div><button className="primary-button" type="submit" disabled={running}>{running ? "Pricing…" : "Analyze bond"}</button></form>
      {error && <div className="finance-error" role="alert">{error}</div>}
    </section>
    <section className="product-panel finance-form-panel"><div className="panel-heading"><div><h2>Bond result</h2><p>Price, income, duration and convexity.</p></div></div>
      {result ? <><DataView value={result.outputs} />{result.warnings.length > 0 && <SectionCard title="Warnings"><DataView value={result.warnings} /></SectionCard>}
        <CalculationEvidence result={result} /></> : <InlineEmpty text="Enter bond terms to value its cash flows and rate sensitivity." />}
    </section>
  </div>;
}

function BusinessModels() {
  const [model, setModel] = useState<"real-estate" | "unit-economics" | "cash-flow" | "budget" | "portfolio" | "bond" | "saved">("real-estate");
  return <><nav className="finance-workspace-tabs" aria-label="Business model type">
    <button className={model === "real-estate" ? "active" : ""} onClick={() => setModel("real-estate")}>Real estate</button>
    <button className={model === "unit-economics" ? "active" : ""} onClick={() => setModel("unit-economics")}>Unit economics</button>
    <button className={model === "cash-flow" ? "active" : ""} onClick={() => setModel("cash-flow")}>Cash flow</button>
    <button className={model === "budget" ? "active" : ""} onClick={() => setModel("budget")}>Budget</button>
    <button className={model === "portfolio" ? "active" : ""} onClick={() => setModel("portfolio")}>Portfolio</button>
    <button className={model === "bond" ? "active" : ""} onClick={() => setModel("bond")}>Fixed income</button>
    <button className={model === "saved" ? "active" : ""} onClick={() => setModel("saved")}>Saved calculations</button>
  </nav>{model === "real-estate" ? <RealEstateModel /> : model === "unit-economics" ? <UnitEconomicsModel /> : model === "cash-flow" ? <CashFlowModel /> : model === "budget" ? <BudgetModel /> : model === "portfolio" ? <PortfolioModel /> : model === "bond" ? <BondModel /> : <SavedCalculations />}</>;
}

function SavedCalculations() {
  const [items, setItems] = useState<SavedFinanceCalculation[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setItems(await listSavedFinanceCalculations());
      setError(null);
    } catch (loadError) {
      setError(displayError(loadError, "Could not load saved calculations."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  async function downloadItem(item: { download: string; name: string }) {
    setError(null);
    try {
      downloadBlob(await downloadFinanceArtifact(item.download), item.name);
    } catch (downloadError) {
      setError(displayError(downloadError, "Could not download the calculation record."));
    }
  }

  return <section className="product-panel finance-form-panel">
    <div className="panel-heading"><div><h2>Saved calculations</h2><p>Reopen auditable models stored in your Falcon artifact library.</p></div>
      <button type="button" className="soft-button" disabled={loading} onClick={() => void load()}>{loading ? "Loading…" : "Refresh"}</button>
    </div>
    {error && <div className="finance-error" role="alert">{error}</div>}
    {!loading && !error && items.length === 0 && <InlineEmpty text="No saved calculations yet. Run a model to create an auditable record here." />}
    <div className="finance-stack">
      {items.map((item) => <details className="section-card" key={item.artifact_id}>
        <summary><strong>{item.record ? humanize(item.record.analysis_type) : "Unreadable calculation"}</strong> · {formatDate(new Date(item.created_at * 1000).toISOString())}</summary>
        {item.status !== "ready" || !item.record ? <div className="finance-error" role="status">{item.error || "This record is unavailable."}</div> : <>
          {item.integrity === "legacy_unverified" && <p className="finance-inline-empty">This older record predates audit digests; its stored contents cannot be verified.</p>}
          <SectionCard title="Outputs"><DataView value={item.record.outputs} /></SectionCard>
          <SectionCard title="Inputs"><DataView value={item.record.inputs} /></SectionCard>
          <SectionCard title="Formulas"><DataView value={item.record.formulas} /></SectionCard>
          <SectionCard title="Calculation trace"><DataView value={item.record.calculation_trace} /></SectionCard>
          {item.record.market_data && <SectionCard title="Market source evidence"><DataView value={item.record.market_data} /></SectionCard>}
          {item.record.warnings.length > 0 && <SectionCard title="Warnings"><DataView value={item.record.warnings} /></SectionCard>}
        </>}
        {item.status === "ready" && <button type="button" className="soft-button" onClick={() => void downloadItem(item)}>Download record</button>}
        {item.report_artifact && <button type="button" className="soft-button" onClick={() => void downloadItem(item.report_artifact!)}>Download portfolio report</button>}
        {item.workbook_artifact && <button type="button" className="soft-button" onClick={() => void downloadItem(item.workbook_artifact!)}>Download editable workbook</button>}
      </details>)}
    </div>
  </section>;
}

export default function FinanceView({
  onMenuClick,
  onNavigate,
  initialRunId,
  initialSymbol,
  onAskCompany,
}: {
  onMenuClick: () => void;
  onNavigate: (surface: ProductSurface) => void;
  initialRunId?: string | null;
  initialSymbol?: string | null;
  onAskCompany: (symbol:string)=>void;
}) {
  const [primarySymbol, setPrimarySymbol] = useState(initialSymbol || "AAPL");
  const [companyContext, setCompanyContext] = useState<{symbol:string;name:string;provider:string}|null>(null);
  const [companyStories, setCompanyStories] = useState<NewsStory[]>([]);
  const [companyContextLoading, setCompanyContextLoading] = useState(false);
  const [companyContextError, setCompanyContextError] = useState<string | null>(null);
  const companyRequestRef = useRef(0);
  const loadCompanyContext = useCallback(async (symbol: string) => {
    const selected = symbol.trim().toUpperCase();
    if (!selected) return;
    const requestId = ++companyRequestRef.current;
    setCompanyContextLoading(true);
    setCompanyContextError(null);
    setCompanyStories([]);
    try {
      const overview = await getFinanceCompanyOverview(selected);
      if (requestId !== companyRequestRef.current) return;
      setCompanyContext({ symbol: overview.symbol, name: overview.name,
                          provider: overview.citations[0]?.provider || "Finance provider" });
      const related = await getFinanceCompanyNewsStories(overview.symbol);
      if (requestId === companyRequestRef.current) setCompanyStories(related.stories);
    } catch (cause) {
      if (requestId === companyRequestRef.current) setCompanyContextError(displayError(cause, "Company context could not be loaded."));
    } finally {
      if (requestId === companyRequestRef.current) setCompanyContextLoading(false);
    }
  }, []);

  useEffect(() => {
    if (initialSymbol) void loadCompanyContext(initialSymbol);
  }, [initialSymbol, loadCompanyContext]);
  const [comparisonSymbols, setComparisonSymbols] = useState("MSFT, GOOGL");
  const [goal, setGoal] = useState("Build an investment-grade company analysis and valuation.");
  const [discountRate, setDiscountRate] = useState("10.0");
  const [terminalGrowthRate, setTerminalGrowthRate] = useState("2.5");
  const [forecastGrowthRates, setForecastGrowthRates] = useState("8, 7, 6, 5, 4");
  const [baseFreeCashFlow, setBaseFreeCashFlow] = useState("");
  const [useAnalystFcff, setUseAnalystFcff] = useState(false);
  const [fcffEbit, setFcffEbit] = useState("");
  const [fcffTaxRate, setFcffTaxRate] = useState("");
  const [fcffDepreciation, setFcffDepreciation] = useState("");
  const [fcffCapex, setFcffCapex] = useState("");
  const [fcffWorkingCapital, setFcffWorkingCapital] = useState("");
  const [fcffCurrency, setFcffCurrency] = useState("");
  const [fcffPeriodEnd, setFcffPeriodEnd] = useState("");
  const [fcffSource, setFcffSource] = useState("");
  const [netDebt, setNetDebt] = useState("");
  const [sharesOutstanding, setSharesOutstanding] = useState("");
  const [revisionOf, setRevisionOf] = useState<string | null>(null);
  const [spreadsheet, setSpreadsheet] = useState(true);
  const [memo, setMemo] = useState(true);
  const [projectId, setProjectId] = useState("");
  const [projects, setProjects] = useState<Project[]>([]);
  const [runs, setRuns] = useState<FinanceRun[]>([]);
  const [hasOlderRuns, setHasOlderRuns] = useState(false);
  const [loadingOlderRuns, setLoadingOlderRuns] = useState(false);
  const [selectedRun, setSelectedRun] = useState<FinanceRun | null>(null);
  const [activeTab, setActiveTab] = useState<FinanceTab>("overview");
  const [workspacePane, setWorkspacePane] = useState<FinanceWorkspacePane>("analysis");
  const [initialLoading, setInitialLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [retryingRun, setRetryingRun] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [downloading, setDownloading] = useState<string | null>(null);
  const [pendingSymbols, setPendingSymbols] = useState<Record<string, string>>({});

  const loadRuns = useCallback(async (silent = false) => {
    if (!silent) setInitialLoading(true);
    try {
      const nextRuns = await listFinanceRuns();
      setRuns(nextRuns);
      setHasOlderRuns(nextRuns.length === 100);
      setSelectedRun((current) => {
        if (!current) return nextRuns[0] || null;
        return nextRuns.find((run) => run.id === current.id) || current;
      });
      setError(null);
    } catch (loadError) {
      if (!silent) setError(displayError(loadError, "Could not load finance runs."));
    } finally {
      if (!silent) setInitialLoading(false);
    }
  }, []);

  const loadOlderRuns = useCallback(async () => {
    setLoadingOlderRuns(true);
    try {
      const older = await listFinanceRuns(runs.length);
      setRuns((current) => {
        const known = new Set(current.map((run) => run.id));
        return [...current, ...older.filter((run) => !known.has(run.id))];
      });
      setHasOlderRuns(older.length === 100);
      setError(null);
    } catch (loadError) {
      setError(displayError(loadError, "Could not load older Finance runs."));
    } finally {
      setLoadingOlderRuns(false);
    }
  }, [runs.length]);

  useEffect(() => {
    void Promise.all([
      loadRuns(),
      listProjects().then(setProjects).catch(() => setProjects([])),
    ]);
  }, [loadRuns]);

  useEffect(() => {
    if (!initialRunId) return;
    let cancelled = false;
    setDetailLoading(true);
    setWorkspacePane("analysis");
    void getFinanceRun(initialRunId).then((run) => {
      if (!cancelled) { setSelectedRun(run); setError(null); }
    }).catch((loadError) => {
      if (!cancelled) setError(displayError(loadError, "Could not open this Finance run."));
    }).finally(() => { if (!cancelled) setDetailLoading(false); });
    return () => { cancelled = true; };
  }, [initialRunId]);

  useEffect(() => {
    if (!selectedRun || financeRunIsStopped(selectedRun)) return;

    let cancelled = false;
    let timer: number | undefined;
    const poll = async () => {
      try {
        const next = await getFinanceRun(selectedRun.id);
        if (cancelled) return;
        setSelectedRun(next);
        setRuns((current) => current.map((run) => run.id === next.id ? next : run));
        if (!financeRunIsStopped(next)) {
          timer = window.setTimeout(poll, 2200);
        } else {
          void loadRuns(true);
        }
      } catch (pollError) {
        if (!cancelled) {
          setError(displayError(pollError, "The finance run could not be refreshed."));
          timer = window.setTimeout(poll, 4500);
        }
      }
    };

    timer = window.setTimeout(poll, 1400);
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [selectedRun?.id, selectedRun?.status, loadRuns]);

  const selectedSymbol = selectedRun
    ? selectedRun.output?.primary_symbol || pendingSymbols[selectedRun.id] || "Analysis"
    : "Analysis";

  const latestEvent = selectedRun?.events?.[selectedRun.events.length - 1];

  const stats = useMemo(() => ({
    total: runs.length,
    active: runs.filter((run) => !financeRunIsStopped(run)).length,
    completed: runs.filter((run) => run.status === "completed").length,
  }), [runs]);

  const parsePercent = (value: string, label: string): number => {
    const parsed = Number(value);
    if (!Number.isFinite(parsed)) throw new Error(`${label} must be a number.`);
    return parsed / 100;
  };

  const optionalNumber = (value: string, label: string, positive = false): number | undefined => {
    if (!value.trim()) return undefined;
    const parsed = Number(value);
    if (!Number.isFinite(parsed) || (positive && parsed <= 0)) throw new Error(`${label} must be ${positive ? "a positive" : "a finite"} number.`);
    return parsed;
  };

  const reviseSelectedRun = () => {
    if (selectedRun?.status !== "completed" || !selectedRun.output) return;
    const draft = financeRevisionDraft(selectedRun.output);
    setPrimarySymbol(draft.primarySymbol);
    setComparisonSymbols(draft.comparisonSymbols);
    setGoal(draft.goal);
    setDiscountRate(draft.discountRate);
    setTerminalGrowthRate(draft.terminalGrowthRate);
    setForecastGrowthRates(draft.forecastGrowthRates);
    setBaseFreeCashFlow(draft.baseFreeCashFlow);
    setUseAnalystFcff(!!draft.fcffComponents);
    setFcffEbit(draft.fcffComponents?.ebit || "");
    setFcffTaxRate(draft.fcffComponents?.taxRate || "");
    setFcffDepreciation(draft.fcffComponents?.depreciation || "");
    setFcffCapex(draft.fcffComponents?.capex || "");
    setFcffWorkingCapital(draft.fcffComponents?.workingCapital || "");
    setFcffCurrency(draft.fcffComponents?.currency || "");
    setFcffPeriodEnd(draft.fcffComponents?.periodEnd || "");
    setFcffSource(draft.fcffComponents?.source || "");
    setNetDebt(draft.netDebt);
    setSharesOutstanding(draft.sharesOutstanding);
    setProjectId(selectedRun.project_id && projects.some((project) => project.id === selectedRun.project_id) ? selectedRun.project_id : "");
    setRevisionOf(selectedRun.id);
    document.getElementById("finance-analysis-form")?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (submitting) return;

    try {
      const symbol = primarySymbol.trim().toUpperCase();
      if (!/^[A-Z0-9.-]{1,15}$/.test(symbol)) throw new Error("Enter a valid primary ticker symbol.");
      if (!goal.trim()) throw new Error("Describe the decision or analysis goal.");

      const comparisons = Array.from(new Set(
        comparisonSymbols
          .split(/[\s,]+/)
          .map((item) => item.trim().toUpperCase())
          .filter((item) => item && item !== symbol),
      ));
      const growthRates = forecastGrowthRates
        .split(/[\s,]+/)
        .filter(Boolean)
        .map((value) => parsePercent(value, "Each forecast growth rate"));
      if (!growthRates.length) throw new Error("Enter at least one forecast growth rate.");

      const discount = parsePercent(discountRate, "Discount rate");
      const terminal = parsePercent(terminalGrowthRate, "Terminal growth rate");
      if (discount <= terminal) throw new Error("Discount rate must be greater than terminal growth rate.");
      const baseFcfOverride = optionalNumber(baseFreeCashFlow, "Base free cash flow");
      if (useAnalystFcff && baseFcfOverride !== undefined) throw new Error("Use either a base cash-flow override or analyst FCFF components, not both.");
      const fcffComponents = useAnalystFcff ? {
        ebit: Number(fcffEbit),
        tax_rate: parsePercent(fcffTaxRate, "FCFF tax rate"),
        depreciation_and_amortization: Number(fcffDepreciation),
        capital_expenditures: Number(fcffCapex),
        change_in_net_working_capital: Number(fcffWorkingCapital),
        currency: fcffCurrency.trim().toUpperCase(),
        period_end: fcffPeriodEnd,
        source_reference: fcffSource.trim(),
      } : undefined;
      if (fcffComponents && (
        [fcffEbit, fcffTaxRate, fcffDepreciation, fcffCapex, fcffWorkingCapital].some((value) => !value.trim()) ||
        ![fcffComponents.ebit, fcffComponents.tax_rate, fcffComponents.depreciation_and_amortization,
          fcffComponents.capital_expenditures, fcffComponents.change_in_net_working_capital].every(Number.isFinite) ||
        fcffComponents.tax_rate < 0 || fcffComponents.tax_rate > 1 ||
        fcffComponents.depreciation_and_amortization < 0 || fcffComponents.capital_expenditures < 0 ||
        !/^[A-Z]{3}$/.test(fcffComponents.currency) || !fcffComponents.period_end || !fcffComponents.source_reference
      )) throw new Error("Complete valid analyst FCFF amounts, tax rate, valuation currency, annual period and source reference.");
      const netDebtOverride = optionalNumber(netDebt, "Net debt");
      const sharesOverride = optionalNumber(sharesOutstanding, "Shares outstanding", true);

      const payload: CreateFinanceRunInput = {
        primary_symbol: symbol,
        comparison_symbols: comparisons,
        goal: goal.trim(),
        assumptions: {
          discount_rate: discount,
          terminal_growth_rate: terminal,
          forecast_growth_rates: growthRates,
          ...(baseFcfOverride !== undefined ? { base_free_cash_flow: baseFcfOverride } : {}),
          ...(fcffComponents ? { fcff_components: fcffComponents } : {}),
          ...(netDebtOverride !== undefined ? { net_debt: netDebtOverride } : {}),
          ...(sharesOverride !== undefined ? { shares_outstanding: sharesOverride } : {}),
        },
        artifacts: { spreadsheet, memo },
        ...(projectId ? { project_id: projectId } : {}),
        ...(revisionOf ? { revision_of: revisionOf } : {}),
      };

      setSubmitting(true);
      setError(null);
      const created = await createFinanceRun(payload);
      setPendingSymbols((current) => ({ ...current, [created.id]: symbol }));
      setRuns((current) => [created, ...current.filter((run) => run.id !== created.id)]);
      setSelectedRun(created);
      setActiveTab("overview");
      setRevisionOf(null);
    } catch (submitError) {
      setError(displayError(submitError, "Could not start the finance run."));
    } finally {
      setSubmitting(false);
    }
  };

  const selectRun = async (run: FinanceRun) => {
    setSelectedRun(run);
    setActiveTab("overview");
    setDetailLoading(true);
    setError(null);
    try {
      const detail = await getFinanceRun(run.id);
      setSelectedRun(detail);
      setRuns((current) => current.map((item) => item.id === detail.id ? detail : item));
    } catch (detailError) {
      setError(displayError(detailError, "Could not load this finance run."));
    } finally {
      setDetailLoading(false);
    }
  };

  const retrySelectedRun = async () => {
    if (!selectedRun || !financeRunCanRetry(selectedRun)) return;
    setRetryingRun(true);
    setError(null);
    try {
      const retried = await retryFinanceRun(selectedRun.id);
      setRuns((current) => [retried, ...current.filter((run) => run.id !== retried.id)]);
      setSelectedRun(retried);
      setActiveTab("overview");
    } catch (retryError) {
      setError(displayError(retryError, "Could not retry this Finance run."));
    } finally {
      setRetryingRun(false);
    }
  };

  const refresh = async () => {
    setRefreshing(true);
    setError(null);
    try {
      await loadRuns(false);
      if (selectedRun) {
        const detail = await getFinanceRun(selectedRun.id);
        setSelectedRun(detail);
        setRuns((current) => current.map((item) => item.id === detail.id ? detail : item));
      }
    } catch (refreshError) {
      setError(displayError(refreshError, "Could not refresh finance runs."));
    } finally {
      setRefreshing(false);
    }
  };

  const downloadArtifact = async (artifact: FinanceArtifact) => {
    setDownloading(artifact.artifact_id);
    setError(null);
    try {
      const blob = await downloadFinanceArtifact(artifact.download);
      const objectUrl = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = objectUrl;
      anchor.download = artifact.name || `${artifact.artifact_id}.${artifact.type}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } catch (downloadError) {
      setError(displayError(downloadError, "Could not download this artifact."));
    } finally {
      setDownloading(null);
    }
  };

  return (
    <section className="product-page finance-page" data-surface="finance">
      <header className="product-topbar finance-product-topbar">
        <ProductSwitcher currentSurface="finance" onNavigate={onNavigate} variant="topbar" />
        <div className="topbar-actions">
          <button className="icon-action" onClick={() => void refresh()} aria-label="Refresh finance runs" disabled={refreshing}>
            <Icon name="refresh" size={17} />
          </button>
          <button className="soft-button" onClick={() => onNavigate("settings")}>Settings</button>
        </div>
      </header>

      <div className="product-scroll finance-scroll">
        <div className="product-hero finance-hero">
          <div className="product-hero-main">
            <div className="hero-icon"><Icon name="chart" size={22} /></div>
            <div className="product-hero-copy">
              <div className="product-eyebrow">FALCON FINANCE</div>
              <h1>Markets and company analysis</h1>
              <p>Quote-style market data, sourced company analysis, and watchlists. Prices stay provider-timed — nothing is invented.</p>
            </div>
          </div>
          <div className="finance-hero-stats" aria-label="Finance run summary">
            <span><strong>{stats.active}</strong> active</span>
            <span><strong>{stats.completed}</strong> complete</span>
            <span><strong>{stats.total}</strong> total</span>
          </div>
        </div>
        <nav className="finance-workspace-tabs" aria-label="Finance workspace">
          <button className={workspacePane === "markets" ? "active" : ""} onClick={() => setWorkspacePane("markets")}>Markets</button>
          <button className={workspacePane === "filings" ? "active" : ""} onClick={() => setWorkspacePane("filings")}>
            SEC filings
          </button>
          <button className={workspacePane === "analysis" ? "active" : ""} onClick={() => setWorkspacePane("analysis")}>
            <Icon name="chart" size={16} /> Analysis
          </button>
          <button className={workspacePane === "models" ? "active" : ""} onClick={() => setWorkspacePane("models")}>
            <Icon name="spark" size={16} /> Business models
          </button>
          <button className={workspacePane === "monitoring" ? "active" : ""} onClick={() => setWorkspacePane("monitoring")}>
            <Icon name="task" size={16} /> Watchlists & alerts
          </button>
        </nav>

        {workspacePane === "markets" ? (
          <FinanceMarkets />
        ) : workspacePane === "filings" ? (
          <FinanceFilings />
        ) : workspacePane === "monitoring" ? (
          <FinanceMonitoring projects={projects} />
        ) : workspacePane === "models" ? (
          <BusinessModels />
        ) : <>
        {error && (
          <div className="finance-error" role="alert">
            <Icon name="spark" size={16} />
            <span>{error}</span>
            <button className="soft-button" type="button" onClick={() => void refresh()} disabled={refreshing}>{refreshing ? "Retrying…" : "Retry"}</button>
            <button onClick={() => setError(null)} aria-label="Dismiss error">×</button>
          </div>
        )}

        <section className="product-panel finance-company-news">
          <div className="panel-heading"><div><h2>Company & sourced News</h2>
            <p>Company identity comes from the configured Finance provider. Story links are publisher text mentions, not proof of market impact.</p></div>
            <button type="button" className="soft-button" disabled={companyContextLoading || !primarySymbol.trim()}
              onClick={() => void loadCompanyContext(primarySymbol)}>{companyContextLoading ? "Loading…" : "Load company context"}</button>
          </div>
          {companyContextError && <p role="alert">{companyContextError}</p>}
          {companyContext && <>
            <p><strong>{companyContext.name} ({companyContext.symbol})</strong> · Identity: {companyContext.provider}</p>
            <button type="button" className="soft-button" onClick={()=>onAskCompany(companyContext.symbol)}>Ask Falcon about this company →</button>
            {companyStories.length > 0 ? <ul>{companyStories.map(story => <li key={story.id}>
              <a href={story.url} target="_blank" rel="noopener noreferrer">{story.title}</a>
              <small> · {story.source} · {story.published_at ? new Date(story.published_at).toLocaleString() : "Publication time unavailable"}</small>
            </li>)}</ul> : !companyContextLoading && !companyContextError && <p>No matching stories from configured News feeds.</p>}
          </>}
        </section>

        <div className="finance-launch-grid">
          <section id="finance-analysis-form" className="product-panel finance-form-panel">
            <div className="panel-heading">
              <div><h2>Start an analysis</h2><p>Configure the company, peers and valuation assumptions.</p></div>
              <span className="finance-model-badge">Falcon Finance</span>
            </div>
            <form onSubmit={submit} className="finance-form">
              {revisionOf && <p className="finance-revision-note">Revising run #{revisionOf.slice(0, 8)}. This creates a new run; provider-derived cash flow, debt and shares will be refreshed unless you enter explicit overrides. <button type="button" onClick={() => setRevisionOf(null)}>Remove revision link</button></p>}
              <div className="finance-form-grid">
                <label>
                  <span>Primary symbol</span>
                  <input value={primarySymbol} onChange={(event) => { companyRequestRef.current++; setPrimarySymbol(event.target.value.toUpperCase()); setRevisionOf(null); setCompanyContext(null); setCompanyStories([]); setCompanyContextError(null); setCompanyContextLoading(false); }} placeholder="AAPL" autoComplete="off" required />
                </label>
                <label>
                  <span>Comparison symbols</span>
                  <input value={comparisonSymbols} onChange={(event) => setComparisonSymbols(event.target.value.toUpperCase())} placeholder="MSFT, GOOGL" autoComplete="off" />
                </label>
                <label className="finance-wide-field">
                  <span>Analysis goal</span>
                  <textarea rows={3} value={goal} onChange={(event) => setGoal(event.target.value)} placeholder="What decision should this analysis support?" required />
                </label>
              </div>

              <fieldset className="finance-assumptions">
                <legend>Valuation assumptions</legend>
                <div className="finance-form-grid finance-rates-grid">
                  <label>
                    <span>Discount rate</span>
                    <div className="finance-unit-input"><input type="number" step="0.1" value={discountRate} onChange={(event) => setDiscountRate(event.target.value)} required /><b>%</b></div>
                  </label>
                  <label>
                    <span>Terminal growth</span>
                    <div className="finance-unit-input"><input type="number" step="0.1" value={terminalGrowthRate} onChange={(event) => setTerminalGrowthRate(event.target.value)} required /><b>%</b></div>
                  </label>
                  <label className="finance-wide-field">
                    <span>Forecast growth by year</span>
                    <div className="finance-unit-input"><input value={forecastGrowthRates} onChange={(event) => setForecastGrowthRates(event.target.value)} placeholder="8, 7, 6, 5, 4" required /><b>%</b></div>
                    <small>Comma-separated annual rates</small>
                  </label>
                  <label><span>Base free cash flow override</span><input type="number" step="any" value={baseFreeCashFlow} onChange={(event) => setBaseFreeCashFlow(event.target.value)} placeholder="Use sourced annual cash flow" /><small>Optional; full currency units, not millions.</small></label>
                  <label className="finance-wide-field"><span><input type="checkbox" checked={useAnalystFcff} onChange={(event) => setUseAnalystFcff(event.target.checked)} /> Calculate base FCFF from analyst inputs</span><small>EBIT × (1 − tax rate) + D&amp;A − capex − increase in net working capital. Analyst inputs remain unverified.</small></label>
                  {useAnalystFcff && <>
                    <label><span>Annual EBIT</span><input type="number" step="any" value={fcffEbit} onChange={(event) => setFcffEbit(event.target.value)} required /></label>
                    <label><span>Tax rate</span><div className="finance-unit-input"><input type="number" step="any" min="0" max="100" value={fcffTaxRate} onChange={(event) => setFcffTaxRate(event.target.value)} required /><b>%</b></div></label>
                    <label><span>Depreciation and amortization</span><input type="number" step="any" min="0" value={fcffDepreciation} onChange={(event) => setFcffDepreciation(event.target.value)} required /></label>
                    <label><span>Capital expenditures (positive spending)</span><input type="number" step="any" min="0" value={fcffCapex} onChange={(event) => setFcffCapex(event.target.value)} required /></label>
                    <label><span>Change in net working capital</span><input type="number" step="any" value={fcffWorkingCapital} onChange={(event) => setFcffWorkingCapital(event.target.value)} required /><small>Positive is cash investment; negative is a release.</small></label>
                    <label><span>Valuation currency</span><input value={fcffCurrency} onChange={(event) => setFcffCurrency(event.target.value.toUpperCase())} maxLength={3} placeholder="USD" required /></label>
                    <label><span>Annual period end</span><input type="date" value={fcffPeriodEnd} onChange={(event) => setFcffPeriodEnd(event.target.value)} required /></label>
                    <label><span>Source reference</span><input value={fcffSource} onChange={(event) => setFcffSource(event.target.value)} maxLength={500} placeholder="Filing and adjustment note" required /></label>
                  </>}
                  <label><span>Net debt override</span><input type="number" step="any" value={netDebt} onChange={(event) => setNetDebt(event.target.value)} placeholder="Use sourced balance sheet" /><small>Optional; debt minus cash in valuation currency.</small></label>
                  <label><span>Shares outstanding override</span><input type="number" step="any" min="0" value={sharesOutstanding} onChange={(event) => setSharesOutstanding(event.target.value)} placeholder="Use company overview" /><small>Optional; full share count, not millions.</small></label>
                </div>
              </fieldset>

              <div className="finance-output-options">
                <div>
                  <strong>Deliverables</strong>
                  <small>Generated files remain attached to the run.</small>
                </div>
                <label className="finance-check"><input type="checkbox" checked={spreadsheet} onChange={(event) => setSpreadsheet(event.target.checked)} /><span><Icon name="file" size={15} /> Spreadsheet</span></label>
                <label className="finance-check"><input type="checkbox" checked={memo} onChange={(event) => setMemo(event.target.checked)} /><span><Icon name="file" size={15} /> Memo</span></label>
              </div>

              <div className="finance-submit-row">
                <label>
                  <span>Project</span>
                  <select value={projectId} onChange={(event) => setProjectId(event.target.value)}>
                    <option value="">No project</option>
                    {projects.map((project) => <option value={project.id} key={project.id}>{project.name}</option>)}
                  </select>
                </label>
                <button className="primary-button finance-run-button" type="submit" disabled={submitting}>
                  {submitting ? <><i className="finance-spinner" /> Starting…</> : <>Run analysis <span>→</span></>}
                </button>
              </div>
            </form>
          </section>

          <section className="product-panel finance-history-panel">
            <div className="panel-heading">
              <div><h2>Run history</h2><p>Resume any recent finance analysis.</p></div>
              <button className="ghost-button" onClick={() => void refresh()} disabled={refreshing}>{refreshing ? "Refreshing…" : "Refresh"}</button>
            </div>
            {initialLoading ? (
              <div className="finance-history-skeleton"><i /><i /><i /></div>
            ) : runs.length ? (
              <div className="finance-history-list">
                {runs.map((run) => (
                  <button className={selectedRun?.id === run.id ? "active" : ""} onClick={() => void selectRun(run)} key={run.id}>
                    <span className="finance-run-mark">{(run.output?.primary_symbol || pendingSymbols[run.id] || "FI").slice(0, 2)}</span>
                    <span className="finance-run-copy">
                      <strong>{run.output?.primary_symbol || pendingSymbols[run.id] || run.goal}</strong>
                      <small>{formatDate(run.created_at)}</small>
                    </span>
                    <RunStatus status={run.status} />
                  </button>
                ))}
                {hasOlderRuns && (
                  <button className="finance-history-more" onClick={() => void loadOlderRuns()} disabled={loadingOlderRuns}>
                    {loadingOlderRuns ? "Loading older runs…" : "Load older runs"}
                  </button>
                )}
              </div>
            ) : (
              <div className="finance-history-empty"><Icon name="chart" size={20} /><strong>No runs yet</strong><span>Your analyses will collect here.</span></div>
            )}
          </section>
        </div>

        {selectedRun ? (
          <section className="product-panel finance-result-panel">
            <div className="finance-result-header">
              <div>
                <div className="finance-result-kicker"><RunStatus status={selectedRun.status} /><span>#{selectedRun.id.slice(0, 8)}</span>{selectedRun.revision_of && <span>Revises #{selectedRun.revision_of.slice(0, 8)}</span>}</div>
                <h2>{selectedSymbol}</h2>
                <p>{selectedRun.output?.goal || selectedRun.goal}</p>
              </div>
              <div className="finance-result-meta">
                <span>Started<strong>{formatDate(selectedRun.started_at || selectedRun.created_at)}</strong></span>
                <span>As of<strong>{formatDate(selectedRun.output?.as_of, false)}</strong></span>
              </div>
              {selectedRun.status === "queued" && selectedRun.retry_after && (
                <p role="status">Provider quota reached. Falcon will retry this run after {formatDate(selectedRun.retry_after)} (attempt {(selectedRun.retry_count || 0) + 1} of 3).</p>
              )}
              {selectedRun.status === "completed" && selectedRun.output && <button type="button" className="ghost-button" onClick={reviseSelectedRun}>Revise assumptions</button>}
            </div>

            {detailLoading ? (
              <div className="finance-detail-loading"><i /><i /><i /></div>
            ) : ["failed", "blocked", "needs_attention"].includes(selectedRun.status) || selectedRun.stalled ? (
              <div className="finance-run-failed">
                <span>!</span><div><strong>{selectedRun.status === "needs_attention" ? "Analysis evidence needs attention" : selectedRun.stalled ? "Analysis stopped reporting progress" : "Analysis could not be completed"}</strong><p>{selectedRun.status === "needs_attention" ? "Saved evidence no longer passes verification. Results are withheld; inspect the Work run before taking further action." : selectedRun.stalled ? "This run has had no progress for over an hour. You can start a new run while retaining its history." : selectedRun.error || latestEvent?.message || "Falcon Finance encountered an unexpected error."}</p>{selectedRun.status !== "needs_attention" && <button className="ghost-button" onClick={() => void retrySelectedRun()} disabled={retryingRun || !financeRunCanRetry(selectedRun)}>{retryingRun ? "Retrying…" : "Retry analysis"}</button>}</div>
              </div>
            ) : !selectedRun.output ? (
              <ActivityTimeline run={selectedRun} />
            ) : (
              <>
                {selectedRun.output.coverage?.status === "limited" && (
                  <section className="finance-warnings" role="status">
                    <div><Icon name="spark" size={17} /><strong>Analysis completed with limited data coverage</strong></div>
                    <p>Unavailable: {selectedRun.output.coverage.missing.map((item) => item.replace(/_/g, " ")).join(", ")}. Review the detailed notes before using this analysis.</p>
                  </section>
                )}
                <div className="finance-tabs" role="tablist" aria-label="Finance analysis results">
                  {RESULT_TABS.map((tab) => (
                    <button role="tab" aria-selected={activeTab === tab.id} className={activeTab === tab.id ? "active" : ""} onClick={() => setActiveTab(tab.id)} key={tab.id}>{tab.label}</button>
                  ))}
                </div>
                <div className="finance-tab-content" role="tabpanel"><ResultTab tab={activeTab} output={selectedRun.output} /></div>

                {(selectedRun.output.warnings || []).length > 0 && (
                  <section className="finance-warnings">
                    <div><Icon name="spark" size={17} /><strong>Review notes</strong></div>
                    <ul>{selectedRun.output.warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul>
                  </section>
                )}

                {(selectedRun.output.artifacts || []).length > 0 && (
                  <section className="finance-artifacts">
                    <div className="finance-subhead"><span>DELIVERABLES</span><strong>Generated artifacts</strong></div>
                    <div className="finance-artifact-grid">
                      {selectedRun.output.artifacts.map((artifact) => (
                        <button onClick={() => void downloadArtifact(artifact)} disabled={downloading === artifact.artifact_id} key={artifact.artifact_id}>
                          <span className="finance-artifact-icon"><Icon name="file" size={18} /></span>
                          <span><strong>{artifact.name}</strong><small>{humanize(artifact.type)}{artifact.size_bytes ? ` · ${formatBytes(artifact.size_bytes)}` : ""}</small></span>
                          <b>{downloading === artifact.artifact_id ? "…" : "↓"}</b>
                        </button>
                      ))}
                    </div>
                  </section>
                )}

                <section className="finance-sources">
                  <div className="finance-subhead"><span>SOURCE TRAIL</span><strong>{(selectedRun.output.sources || []).length} cited sources</strong></div>
                  {(selectedRun.output.sources || []).length ? (
                    <div className="finance-source-list">
                      {selectedRun.output.sources.map((source, index) => {
                        const label = source.title || source.dataset || source.publisher || source.provider || `Source ${index + 1}`;
                        const meta = [source.publisher || source.provider, formatDate(source.as_of || source.retrieved_at, false)].filter((item) => item && item !== "—").join(" · ");
                        const content = <><span>{index + 1}</span><div><strong>{label}</strong><small>{source.citation_id || "No citation ID"} · {meta || source.url || "Finance source"}</small></div><b>↗</b></>;
                        return source.url?.startsWith("http")
                          ? <a id={`finance-source-${index}`} href={source.url} target="_blank" rel="noopener noreferrer" key={`${source.citation_id || source.url}-${index}`}>{content}</a>
                          : <div id={`finance-source-${index}`} className="finance-source-static" key={`${source.citation_id || label}-${index}`}>{content}</div>;
                      })}
                    </div>
                  ) : <InlineEmpty text="No source citations were attached to this run." />}
                </section>

                <ActivityTimeline run={selectedRun} />
              </>
            )}
          </section>
        ) : !initialLoading && (
          <section className="product-panel finance-empty-result">
            <div><Icon name="chart" size={25} /></div>
            <h2>Build your first company analysis</h2>
            <p>Choose a primary ticker, add peers, set your assumptions and Falcon will create an auditable analysis with optional files.</p>
          </section>
        )}
        </>}
      </div>
    </section>
  );
}
