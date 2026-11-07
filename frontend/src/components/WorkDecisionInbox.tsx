import { useEffect, useRef, useState } from "react";
import { listWorkDecisions, type WorkDecisionPage } from "../lib/api";
import { decisionReviewState } from "../lib/workDecision";

export default function WorkDecisionInbox({ busy, onOpenRun }: { busy: boolean; onOpenRun: (id: string) => void }) {
  const [page, setPage] = useState<WorkDecisionPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const requestId = useRef(0);
  const [moment, setMoment] = useState(() => Date.now());
  async function load(offset = 0) {
    const current = ++requestId.current;
    setLoading(true); setError(null);
    try {
      const next = await listWorkDecisions(offset);
      if (current === requestId.current) setPage(next);
    } catch (failure) {
      if (current === requestId.current) setError(failure instanceof Error ? failure.message : "Decisions could not be loaded.");
    } finally { if (current === requestId.current) setLoading(false); }
  }
  useEffect(() => {
    void load();
    const timer = window.setInterval(() => setMoment(Date.now()), 1000);
    return () => { requestId.current++; window.clearInterval(timer); };
  }, []);
  return <section className="work-missions" aria-label="Run Decision inbox" aria-busy={loading}>
    <p>Outstanding Run-step Decisions across your Hubs, including expired reviews. Open a Run to inspect the exact destination, material data, scope and impact before deciding. Browser-only session reviews remain in Live View.</p>
    <button type="button" className="soft-button" disabled={loading || busy} onClick={() => void load(0)}>Refresh Decisions</button>
    {loading && <p role="status">Loading Decisions…</p>}
    {error && <div className="research-error" role="alert">{error}<button type="button" disabled={loading || busy} onClick={() => void load(page?.offset || 0)}>Retry Decisions</button></div>}
    {!loading && !error && page?.decisions.length === 0 && <p>No outstanding Run-step Decisions on this page.</p>}
    {page && <><div className="work-mission-list">{page.decisions.map(entry => {
      const state = decisionReviewState(entry.decision, moment);
      return <article key={entry.decision.id}>
        <strong>{entry.job_title}</strong><p>{entry.step_title}</p>
        <small>{entry.capability} · risk level {entry.decision.risk_level}{entry.decision.requires_second_confirmation ? " · second confirmation required" : ""}</small>
        <p>{state.valid ? <>Review expires <time dateTime={entry.decision.expires_at || undefined}>{new Date(state.deadline).toLocaleString()}</time>.</> : "Expired or unavailable review — request fresh scope inside the Run."}</p>
        <button type="button" className="primary-button" disabled={busy || loading || Boolean(error)} onClick={() => onOpenRun(entry.job_id)}>Review Run</button>
      </article>;
    })}</div>
      <div className="work-mission-actions">
        <button type="button" disabled={busy || loading || page.offset === 0} onClick={() => void load(Math.max(0, page.offset - page.limit))}>Previous Decisions</button>
        <span>Page {Math.floor(page.offset / page.limit) + 1}</span>
        <button type="button" disabled={busy || loading || !page.has_more} onClick={() => void load(page.offset + page.limit)}>Next Decisions</button>
      </div>
    </>}
  </section>;
}
