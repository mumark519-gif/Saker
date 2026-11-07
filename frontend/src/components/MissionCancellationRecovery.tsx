import type { WorkMission } from "../lib/api";

export default function MissionCancellationRecovery({ mission, busy, onRetry }: {
  mission: WorkMission; busy: boolean; onRetry: () => void;
}) {
  const outstanding = mission.runs.filter(({ job }) =>
    !["completed", "cancelled", "needs_attention"].includes(job.status));
  const outstandingCount = mission.outstanding_run_count ?? outstanding.length;
  if (mission.status !== "cancelled" || outstandingCount === 0) return null;
  return <div className="research-error" role="alert">
    <p>This Mission is cancelled, but {outstandingCount} linked Run(s) still need to be stopped.
      Retry cancellation to reconcile them. Completed work and external actions are not undone.</p>
    <button className="danger-button" type="button" disabled={busy} onClick={onRetry}>Retry cancellation</button>
  </div>;
}
