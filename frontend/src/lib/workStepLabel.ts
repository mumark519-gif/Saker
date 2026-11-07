import type { WorkJob } from "./api";

export function workStepLabel(job: Pick<WorkJob, "status" | "current_step_id" | "steps">): string {
  if (["completed", "failed", "cancelled", "needs_attention"].includes(job.status)) return "No active step";
  const current = job.steps?.find(step => step.id === job.current_step_id);
  if (current?.title) return current.title;
  if (job.current_step_id) return "Step details unavailable";
  if (["pending", "queued", "created"].includes(job.status)) return "Awaiting execution";
  return "No active step reported";
}
