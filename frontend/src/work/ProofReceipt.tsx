import { parseTime, type Job, type Proof, type Step } from "./api";

// The receipt is Falcon Work's signature object: what was done, the evidence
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
    </article>
  );
}
