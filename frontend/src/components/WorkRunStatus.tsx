import type { WorkJob } from "../lib/api";

export default function WorkRunStatus({ job }: { job: Pick<WorkJob, "status" | "lifecycle" | "worker_active" | "execution_service" | "retry_after"> }) {
  const lifecycle = job.lifecycle || job.status;
  if (job.status === "needs_attention" || lifecycle === "partially_completed") return <p role="alert">This Run’s completion evidence could not be validated. Completion is not verified. Inspect Plan, Trail and Deliverables, then refresh after the evidence has been checked. Execution controls are unavailable for this recorded completion.</p>;
  if (lifecycle === "awaiting_approval" || job.status === "waiting_approval") return <p role="status">Awaiting your Decision. Review the exact action, costs, and consequences before approving.</p>;
  if (lifecycle === "awaiting_input") return <p role="status">Awaiting required input. Falcon asked only for the essential fields needed to continue safely.</p>;
  if (lifecycle === "recovering") return <p role="status">Recovering from an interrupted worker. State is restored from durable checkpoints; no completion is claimed.</p>;
  if (lifecycle === "paused" || job.status === "paused") return <p role="status">Paused at a durable checkpoint. Resume to continue from the recorded state.</p>;
  if (lifecycle === "completed" || job.status === "completed") return <p role="status">Completed. Independent verification passed for this Run’s recorded evidence.</p>;
  if (lifecycle === "failed" || job.status === "failed" || job.status === "blocked") return <p role="status">Failed or blocked. Inspect the Trail, then resume or cancel after correcting the recoverable cause.</p>;
  if (lifecycle === "cancelled" || job.status === "cancelled") return <p role="status">Cancelled. No further execution will run for this job.</p>;
  const retryTime = job.retry_after ? new Date(job.retry_after) : null;
  if (retryTime && Number.isFinite(retryTime.getTime()) && ["pending", "paused", "queued"].includes(job.status)) {
    return <p role="status">{job.status === "paused" ? "Paused. Resume after " : "Waiting for Finance provider quota. Retry eligible after "}<time dateTime={retryTime.toISOString()}>{retryTime.toLocaleString()}</time>. {job.status === "pending" || job.status === "queued" ? "The worker will retry within this Run’s remaining budget. You can pause or cancel while waiting." : "The Run will stay paused until you resume it."}</p>;
  }
  if (!["queued", "pending", "created", "planning", "running", "repairing", "verifying", "recovering"].includes(job.status) && lifecycle !== "queued" && lifecycle !== "running") return null;
  if (job.worker_active) return <p role="status">A worker holds this Run’s execution lease. Check Plan and Trail for verified progress.</p>;
  const queued = ["queued", "pending", "created"].includes(job.status);
  const state = job.execution_service?.status;
  const message = state === "available" ? "The execution service is reporting; waiting for a worker to claim this Run."
    : state === "missing" ? "The execution service has not reported a heartbeat. Contact your operator if this persists."
    : state === "stale" ? "The execution service heartbeat is stale. Contact your operator if this persists."
    : state === "error" ? "The execution service reported an error. Contact your operator if this persists."
    : "Execution service availability is unknown. Refresh to check again.";
  return <p role="status">{queued ? "Queued. " : "No active execution lease; recovery is pending. "}{message} No completion is claimed.</p>;
}
