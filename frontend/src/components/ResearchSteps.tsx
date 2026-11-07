import type { ResearchRun } from "../lib/api";

export default function ResearchSteps({run}: {run: ResearchRun}) {
  if (!run.work_job_id) return null;
  return <section className="research-notes" aria-label="Research execution steps">
    <h3>Execution steps</h3>
    {!run.steps?.length ? <p>No persisted execution steps are available. Refresh the Run.</p> :
      <ol>{run.steps.map(step => <li key={step.id}>
        <strong>{step.title}</strong>
        <p>{step.status} · {step.attempts} of {step.max_attempts} attempts · {step.verified ? "Step verification passed" : "Step verification not established"}</p>
        {step.started_at && <p>Started: <time dateTime={step.started_at}>{step.started_at}</time></p>}
        {step.completed_at && <p>Finished: <time dateTime={step.completed_at}>{step.completed_at}</time></p>}
        {step.error && <p role="alert">{step.error}</p>}
      </li>)}</ol>}
    <p>Step state comes from the saved Run. Completed steps alone do not establish final completion Proof.</p>
  </section>;
}
