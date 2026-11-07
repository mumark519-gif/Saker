import type { WorkJob } from "../lib/api";

function records(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value) ? value.filter(item => item && typeof item === "object" && !Array.isArray(item)) : [];
}
const text = (value: unknown) => typeof value === "string" || typeof value === "number" ? String(value) : "Not recorded";
const count = (value: unknown) => typeof value === "number" && Number.isSafeInteger(value) && value >= 0 ? String(value) : "Not recorded";

export default function WorkProof({ job, proof }: { job: WorkJob; proof: Record<string, unknown> }) {
  if (proof.job_id !== job.id || proof.project_id !== job.project_id) {
    return <p role="alert">This evidence does not match the selected Run and Hub. Refresh the Run before reviewing Proof.</p>;
  }
  const verification = proof.verification && typeof proof.verification === "object" ? proof.verification as Record<string, unknown> : {};
  const verified = job.status === "completed" && job.proof_available && proof.status === "completed"
    && (job.kind === "coding_v1" ? verification.status === "passed" && verification.final_test_performed === true : verification.verified === true);
  const steps = records(proof.steps);
  const deliverables = records(proof.deliverables);
  const tests = records(verification.runs);
  const allContexts = records(proof.model_context);
  const contexts = allContexts.slice(0, 20);
  return <section className="work-job-result" aria-label="Run Proof">
    <h3>{verified ? "Verified completion Proof" : "Run evidence — completion not verified"}</h3>
    <p>{verified ? "The backend completion gate accepted this Run's persisted verification evidence. Review its scope and limitations below." : "This record is diagnostic evidence, not a successful completion receipt."}</p>
    <dl><dt>Run</dt><dd>{job.goal}</dd><dt>Recorded status</dt><dd>{text(proof.status)}</dd><dt>Verified at</dt><dd>{text(proof.verified_at)}</dd><dt>Record generated at</dt><dd>{text(proof.generated_at)}</dd></dl>
    <h4>Verification and limitations</h4><pre>{JSON.stringify(verification, null, 2)}</pre>
    {job.kind === "coding_v1" && <section aria-label="Coding model context">
      <h4>Repository context supplied to the model</h4>
      <p>These receipts describe selected source before sanitization, not whole-project understanding, token usage or verified completion.</p>
      {allContexts.length > contexts.length && <p>Showing the first {contexts.length} of {allContexts.length} recorded actions. All receipts remain available in the original Proof record below.</p>}
      {contexts.length === 0 ? <p>No model-context receipt was recorded.</p> : <ul>{contexts.map((item, index) => {
        const context = records([item.context])[0];
        return <li key={index}><strong>Action: {text(item.action_id)}</strong>{!context ? <p>Context receipt unavailable for this action.</p> : <>
          <p>Selected source characters: {count(context.included_characters)} · Omitted files: {count(context.omitted_files)}</p>
          <p>Limits: {count(context.file_limit)} files · {count(context.character_limit)} source characters</p>
          {records(context.selected_files).length > 50 && <p>Showing the first 50 selected files. Review the original Proof record for the remaining entries.</p>}
          <ul>{records(context.selected_files).slice(0, 50).map((file, fileIndex) => <li key={fileIndex}>
            <code>{text(file.path)}</code> · {count(file.included_characters)} source characters · {file.truncated === true ? "Truncated" : file.truncated === false ? "Complete selected file" : "Truncation not recorded"}
          </li>)}</ul>
        </>}</li>;
      })}</ul>}
    </section>}
    {steps.length > 0 && <><h4>Step evidence</h4><ul>{steps.map((step, index) => <li key={`${text(step.step_id)}:${index}`}>
      <strong>{job.steps?.find(item => item.id === step.step_id)?.title || text(step.step_id)}</strong>
      <p>{text(step.status)}</p><p>Observation references: {Array.isArray(step.observation_ids) ? step.observation_ids.map(text).join(", ") || "None recorded" : "Not recorded"}</p>
    </li>)}</ul></>}
    {tests.length > 0 && <><h4>Recorded test verification</h4><ul>{tests.map((run, index) => <li key={index}>
      {run.independent_final === true ? "Independent final test" : "Test run"}: {text(run.status)} · exit {text(run.exit_code)}
      <p>{Array.isArray(run.command) ? run.command.map(text).join(" ") : "Command not recorded"}</p>
      <p>Evidence reference: {text(run.stdout_ref)}</p>
    </li>)}</ul></>}
    {deliverables.length > 0 && <><h4>Deliverable snapshots</h4><ul>{deliverables.map((item, index) => <li key={index}>
      {text(item.kind)} · {text(item.id)} · {item.version == null ? "Binary output" : `Version ${text(item.version)}`}
      {item.sha256 != null && <p>SHA-256: <code>{text(item.sha256)}</code></p>}
    </li>)}</ul><p>Proof refers to these recorded snapshots, not later edits to a Deliverable.</p></>}
    <details><summary>Original persisted Proof record</summary><pre>{JSON.stringify(proof, null, 2)}</pre></details>
  </section>;
}
