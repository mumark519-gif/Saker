import { useEffect, useRef, useState } from "react";
import { listWorkProof, type WorkProofPage } from "../lib/api";

export default function WorkProofLibrary({ busy, onOpenRun }: { busy: boolean; onOpenRun: (id: string) => void }) {
  const [page, setPage] = useState<WorkProofPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const requestId = useRef(0);
  async function load(offset = 0) {
    const revision = ++requestId.current;
    setLoading(true); setError(null);
    try {
      const next = await listWorkProof(offset);
      if (revision === requestId.current) setPage(next);
    } catch (failure) {
      if (revision === requestId.current) setError(failure instanceof Error ? failure.message : "Proof could not be loaded.");
    } finally { if (revision === requestId.current) setLoading(false); }
  }
  useEffect(() => { void load(); return () => { requestId.current++; }; }, []);
  return <section className="work-missions" aria-label="Proof library" aria-busy={loading}>
    <p>Completion receipts across your Hubs. Each batch checks persisted completed Runs against the existing evidence gate. Open a Run to inspect its latest Proof and exact Deliverable snapshots. Failure reports remain inside their Runs.</p>
    <button type="button" className="soft-button" disabled={busy || loading} onClick={() => void load()}>Refresh Proof</button>
    {loading && <p role="status">Checking persisted Proof…</p>}
    {error && <div role="alert" className="research-error">{error}<button type="button" disabled={busy || loading} onClick={() => void load(page?.offset || 0)}>Retry Proof</button></div>}
    {!loading && !error && page && <>
      <p>Checked {page.inspected} completed Run records in this batch.{page.withheld > 0 ? ` ${page.withheld} record(s) withheld because completion evidence is unavailable or inconsistent.` : ""}</p>
      {page.proof.length === 0 && <p>No available completion receipts in this batch.{page.has_more ? " More completed Run records remain; check the next batch." : ""}</p>}
    </>}
    {page && <>
      <div className="work-mission-list">{page.proof.map(entry => <article key={entry.job_id}>
        <strong>{entry.title}</strong><p>{entry.kind === "coding_v1" ? "Code Run" : "Work Run"}</p>
        <p>Completed at: {entry.completed_at || "Not recorded"}</p>
        <button type="button" className="primary-button" disabled={busy || loading || Boolean(error)} onClick={() => onOpenRun(entry.job_id)}>Inspect Run Proof</button>
      </article>)}</div>
      <div className="work-mission-actions">
        <button type="button" disabled={busy || loading || page.offset === 0} onClick={() => void load(Math.max(0, page.offset - page.limit))}>Previous Proof batch</button>
        <span>Batch {Math.floor(page.offset / page.limit) + 1}</span>
        <button type="button" disabled={busy || loading || !page.has_more} onClick={() => void load(page.offset + page.limit)}>Next Proof batch</button>
      </div>
    </>}
  </section>;
}
