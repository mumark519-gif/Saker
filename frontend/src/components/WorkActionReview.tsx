import type { WorkApproval, WorkJobStep } from "../lib/api";
import { decisionActionDetails } from "../lib/workDecision";

export default function WorkActionReview({ step, decision }: { step: WorkJobStep; decision: WorkApproval }) {
  const details = decisionActionDetails(step);
  const parameters = details.parameters && typeof details.parameters === "object"
    ? details.parameters as Record<string, unknown> : {};
  const destination = typeof details.target_url === "string" ? details.target_url
    : details.connector === "github" && typeof parameters.repository === "string" ? `GitHub repository: ${parameters.repository}`
    : details.proposal_id ? `Code proposal: ${String(details.proposal_id)}` : null;
  return <section className="work-approval-scope work-action-review" aria-label="Exact action review">
    <h4>Review exact action</h4>
    <dl>
      <dt>Action</dt><dd>{step.title} · {step.capability || "Capability not specified"}</dd>
      <dt>Destination or resource</dt><dd>{destination || "Not specified in the persisted action. Inspect the details before deciding."}</dd>
      <dt>Risk</dt><dd>Level {decision.risk_level}{decision.requires_second_confirmation ? " · separate destructive-action confirmation required" : ""}</dd>
      <dt>Impact</dt><dd>{decision.requires_second_confirmation
        ? "May destroy or remove data. Review the exact resource and changes; reversal is not guaranteed."
        : step.kind === "code_apply" ? "Applies the persisted code proposal to its base revision. Review every change."
        : "May change the destination's state. An approval is permission to attempt this exact action, not proof of completion."}</dd>
      <dt>Scope</dt><dd><code>{decision.scope_hash}</code></dd>
    </dl>
    <details><summary>Material data and persisted action details</summary><pre>{JSON.stringify(details, null, 2)}</pre></details>
    <p>Inspect all material data before approving. External actions can take effect before a response arrives; an uncertain result requires review rather than a blind retry.</p>
  </section>;
}
