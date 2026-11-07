import { useState } from "react";
import { getWorkJobProof, type ResearchRun } from "../lib/api";

export default function ResearchProof({ run }: { run: ResearchRun }) {
  const [proof, setProof] = useState<Record<string, unknown> | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!run.work_job_id) return null;
  async function inspect() {
    if (!run.work_job_id || !run.proof_available || busy) return;
    setBusy(true); setError(null);
    try { setProof(await getWorkJobProof(run.work_job_id)); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Proof could not be loaded. Retry after refreshing the Run."); }
    finally { setBusy(false); }
  }
  return <div className="research-notes">
    <button disabled={!run.proof_available || busy} onClick={() => void inspect()}>{busy ? "Loading Proof…" : "Inspect Run Proof"}</button>
    {!run.proof_available && <p>Completion Proof is not available for this Run.</p>}
    {error && <p role="alert">{error}</p>}
    {proof && <pre>{JSON.stringify(proof, null, 2)}</pre>}
  </div>;
}
