import type { ResearchRun } from "../lib/api";

export default function ResearchLimitations({ run }: { run: ResearchRun }) {
  return <div className="research-notes">
    {run.work_job_id && <p role="status">Run status: {run.status || "unknown"}. Progress is based on verified persisted steps.</p>}
    {run.work_job_id && <p>{run.proof_available ? "Persisted Proof is available for this Run." : "Completion Proof is not available for this Run."}</p>}
    {run.warnings?.length ? <div role="note"><strong>Research limitations</strong><ul>{run.warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul></div> : null}
    <p>Findings use search excerpts. Provenance checks do not independently establish every full-source claim; review the original sources before relying on conclusions.</p>
  </div>;
}
