import type { WorkJob } from "../lib/api";

export default function WorkRunResult({ job }: { job: WorkJob }) {
  if (job.status !== "completed" && job.status !== "needs_attention") return null;
  const verified = job.status === "completed" && job.proof_available === true;
  return <section className="work-job-result" aria-label="Recorded Run result">
    <strong>{verified ? "Verified result" : "Recorded result — verification unavailable"}</strong>
    {!verified && <p>Completion is not verified. Refresh the Run and inspect Proof before relying on this result.</p>}
    {job.result == null ? <p>No result has been recorded for this Run.</p> : <pre>{JSON.stringify(job.result, null, 2)}</pre>}
  </section>;
}
