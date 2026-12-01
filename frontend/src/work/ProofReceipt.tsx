import { useEffect, useState } from "react";
import { Check, Copy, Link2 } from "lucide-react";
import { parseTime, receiptUrl, workApi, type Job, type Proof, type Step } from "./api";

// The receipt is Saker Work's signature object: what was done, the evidence
// behind every step, and the independent check that the result is real.
export default function ProofReceipt({ job, proof, steps }: { job: Job; proof: Proof; steps: Step[] }) {
  const byId = new Map(steps.map(s => [s.id, s]));
  const evidence = proof.steps.reduce((sum, s) => sum + s.observation_ids.length, 0);
  const verified = parseTime(proof.verified_at);
  return (
    <article className="fw-receipt" aria-label="Proof of work">
      <header>
        <span className="fw-receipt-seal" aria-hidden>✓</span>
        <div>
          <h3>Proof of work</h3>
          <p>Verified {verified.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}</p>
        </div>
      </header>
      <p className="fw-receipt-goal">{job.title || job.goal}</p>
      <ul className="fw-receipt-lines">
        {proof.steps.map(item => (
          <li key={item.step_id}>
            <span>{byId.get(item.step_id)?.title ?? "Step"}</span>
            <span>{item.observation_ids.length} evidence</span>
          </li>
        ))}
      </ul>
      <dl className="fw-receipt-total">
        <div><dt>Steps checked</dt><dd>{proof.steps.length}</dd></div>
        <div><dt>Evidence records</dt><dd>{evidence}</dd></div>
        <div><dt>Deliverables</dt><dd>{proof.deliverables.length}</dd></div>
      </dl>
      <p className="fw-receipt-id">Receipt {proof.job_id.slice(0, 8)}</p>
      <ShareReceipt jobId={job.id} />
    </article>
  );
}

// A read-only link anyone can open to check the work was verified. It shows step
// titles and evidence counts, never the work itself. Turning it off kills the link.
function ShareReceipt({ jobId }: { jobId: string }) {
  const [token, setToken] = useState<string | null | undefined>(undefined);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { workApi.shareState(jobId).then(r => setToken(r.token)).catch(() => setToken(null)); }, [jobId]);
  async function copy(link: string) {
    try { await navigator.clipboard.writeText(link); setCopied(true); window.setTimeout(() => setCopied(false), 1800); }
    catch { setError("Copy failed. Select the link and copy it."); }
  }
  async function create() {
    setError(null);
    try { const r = await workApi.share(jobId); setToken(r.token); await copy(receiptUrl(r.token)); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not create the link."); }
  }
  if (token === undefined) return null;
  return (
    <div className="fw-receipt-share">
      {token ? (
        <>
          <input className="fw-input" readOnly value={receiptUrl(token)} aria-label="Receipt link" onFocus={e => e.currentTarget.select()} />
          <div className="fw-receipt-share-actions">
            <button type="button" className="fw-btn fw-btn-small" onClick={() => void copy(receiptUrl(token))}>
              {copied ? <Check size={14} /> : <Copy size={14} />}{copied ? "Copied" : "Copy link"}
            </button>
            <button type="button" className="fw-btn fw-btn-small fw-btn-quiet" onClick={() => void workApi.unshare(jobId).then(() => setToken(null))}>Turn off link</button>
          </div>
          <p className="fw-row-hint">Anyone with the link sees the steps, evidence counts and verification, not your files or results.</p>
        </>
      ) : (
        <button type="button" className="fw-btn fw-btn-small" onClick={() => void create()}><Link2 size={14} />Share receipt</button>
      )}
      {error && <p className="fw-row-hint" role="alert">{error}</p>}
    </div>
  );
}
