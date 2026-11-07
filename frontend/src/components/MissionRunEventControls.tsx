import type { WorkJob, WorkMission } from "../lib/api";

interface Props {
  mission: WorkMission;
  jobs: WorkJob[];
  sourceId: string;
  busy: boolean;
  onSelect: (id: string) => void;
  onSave: (id: string | null) => void;
}

export default function MissionRunEventControls({ mission, jobs, sourceId, busy, onSelect, onSave }: Props) {
  const sources = jobs.filter(job => job.project_id === mission.project_id && (!job.mission_id || job.mission_id !== mission.id) && !mission.runs.some(run => run.job.id === job.id));
  const savedSource = mission.event_subscription?.source_job_id;
  return <fieldset disabled={busy || mission.status === "cancelled"}>
    <legend>After a specific Run is verified</legend>
    <p>Queue this Mission once for the selected source Run after completed Proof is available. Pause prevents new event dispatch. Revoking does not cancel a Run already queued.</p>
    {savedSource && <p>Saved source: {savedSource} · one follow-up per source Run</p>}
    <label>Source Run in this Hub <select value={sourceId} onChange={event => onSelect(event.target.value)}>
      <option value="">Select a source Run</option>
      {savedSource && !sources.some(job => job.id === savedSource) && <option value={savedSource}>Saved source Run · {savedSource} (not in loaded Runs)</option>}
      {sources.map(job => <option key={job.id} value={job.id}>{job.title || job.goal} · {job.status}</option>)}
    </select></label>
    <button className="soft-button" disabled={!sourceId} onClick={() => onSave(sourceId)}>Save Run event</button>
    {savedSource && <button className="danger-button" onClick={() => onSave(null)}>Revoke Run event</button>}
  </fieldset>;
}
