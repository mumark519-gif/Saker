import { useEffect, useState } from "react";
import { when, workApi, type Metrics, type ProofReceiptRow } from "./api";

export default function ProofLibrary({ metrics }: { metrics: Metrics | null }) {
  const [rows, setRows] = useState<ProofReceiptRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    workApi.proofLibrary().then(setRows).catch(e => setError(e instanceof Error ? e.message : "Could not load proof."));
  }, []);
  const rate = metrics?.proven_success_rate;
  return (
    <div className="fw-page">
      <header className="fw-page-head"><h1>Proof</h1></header>
      {rate == null ? (
        <p className="fw-empty">Your record starts with your first finished task. Each one Saker completes and checks adds a receipt here.</p>
      ) : <section className="fw-record" aria-label="Reliability record">
        <div className="fw-record-main">
          <span className="fw-record-value">{`${Math.round(rate * 100)}%`}</span>
          <p>of finished tasks were completed <em>and</em> passed verification. Stopped tasks don't count against Saker; unproven ones do.</p>
        </div>
        {metrics && (
          <dl className="fw-record-stats">
            <div><dt>Proven</dt><dd>{metrics.completed_with_proof}</dd></div>
            <div><dt>Done, not proven</dt><dd>{metrics.completed_without_proof}</dd></div>
            <div><dt>Could not finish</dt><dd>{metrics.failed_or_blocked}</dd></div>
            <div><dt>Stopped by you</dt><dd>{metrics.cancelled}</dd></div>
          </dl>
        )}
      </section>}
      {error && <p className="fw-banner fw-banner-error">{error}</p>}
      {rows === null ? <p className="fw-empty">Loading receipts…</p> : rows.length === 0
        ? (rate == null ? null : <p className="fw-empty">No receipts yet. Every task Saker finishes and verifies gets one.</p>)
        : <div className="fw-panel fw-panel-flush"><ul className="fw-list">{rows.map(row => (
            <li key={row.job_id}><a href={`#/run/${row.job_id}`}>
              <span className="fw-dot" data-tone="proven" />
              <span className="fw-list-main"><strong>{row.title}</strong><span>Proof receipt</span></span>
              <span className="fw-list-meta">{when(row.completed_at)}</span>
            </a></li>))}
          </ul></div>}
    </div>
  );
}
