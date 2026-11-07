import type { WorkApproval, WorkJobStep } from "./api";

export function decisionActionDetails(step: WorkJobStep) {
  const input = step.input || {};
  const details: Record<string, unknown> = { capability: step.capability, risk_level: step.risk_level };
  for (const key of ["target_url", "connector", "operation", "parameters", "target_element", "proposal_id", "base_revision", "changes"]) {
    if (input[key] !== undefined) details[key] = input[key];
  }
  return details;
}

// Persisted backend request timestamps may be serialized without an offset;
// they represent UTC, not the browser's local timezone.
function timestamp(value: string | null | undefined): number {
  if (!value) return NaN;
  const normalized = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?$/.test(value)
    ? `${value}Z` : value;
  return Date.parse(normalized);
}

export function decisionReviewState(decision: WorkApproval, moment: number) {
  const requested = timestamp(decision.requested_at);
  const deadline = timestamp(decision.expires_at);
  const pending = decision.status === "pending";
  const valid = Number.isFinite(moment) && Number.isFinite(requested) && Number.isFinite(deadline)
    && requested <= moment && deadline > requested && moment < deadline;
  return { deadline, pending, valid, expired: decision.status === "expired" || (pending && !valid) };
}
