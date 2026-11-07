import type { WorkJob } from "../lib/api";

export default function WorkRunControls({ job, busy, onResume, onPause, onCancel }: {
  job: WorkJob;
  busy: boolean;
  onResume: () => void;
  onPause: () => void;
  onCancel: () => void;
}) {
  const terminal = ["completed", "cancelled", "needs_attention"].includes(job.status) || (job.kind === "coding_v1" && job.status === "failed");
  const canResume = !terminal && !["pending", "created"].includes(job.status);
  const canPause = !terminal && !["paused", "failed"].includes(job.status);
  return <div>
    {canResume && <button className="soft-button" disabled={busy || job.worker_active || job.status === "waiting_approval" || (job.pause_requested && job.status !== "paused")} onClick={onResume}>{job.status === "paused" ? "Resume" : "Continue"}</button>}
    {canPause && <button className="soft-button" disabled={busy || job.pause_requested} onClick={onPause}>{job.pause_requested ? "Pausing…" : "Pause"}</button>}
    {!terminal && <button className="danger-button" disabled={busy} onClick={onCancel}>Cancel</button>}
  </div>;
}
