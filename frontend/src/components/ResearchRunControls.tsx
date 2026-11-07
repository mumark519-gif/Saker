import { useRef, useState } from "react";
import { cancelWorkJob, pauseWorkJob, resumeWorkJob, reviseResearchPlan, type ResearchRun } from "../lib/api";
import { editedResearchQueries } from "../lib/researchProgress";

export default function ResearchRunControls({run, onRefresh}: {run: ResearchRun; onRefresh: () => Promise<void>}) {
  const [draft, setDraft] = useState((run.search_queries || []).join("\n"));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const active = useRef(false);
  if (!run.work_job_id) return null;
  const terminal = ["completed", "cancelled", "needs_attention"].includes(run.status || "");
  const editable = !terminal && run.plan_revision_allowed === true && typeof run.version === "number";
  const pausable = ["queued", "running"].includes(run.status || "") && !run.pause_requested;
  const resumable = ["paused", "failed", "blocked"].includes(run.status || "")
    && !run.worker_active && (!run.pause_requested || run.status === "paused");
  const cancellable = !terminal;
  async function act(action: "pause" | "resume" | "cancel" | "save" | "refresh") {
    if (active.current || !run.work_job_id) return;
    active.current = true; setBusy(true); setError(null);
    try {
      if (action === "pause") await pauseWorkJob(run.work_job_id);
      else if (action === "resume") await resumeWorkJob(run.work_job_id);
      else if (action === "cancel") await cancelWorkJob(run.work_job_id);
      else if (action === "save") {
        const queries = editedResearchQueries(draft);
        if (!queries || !run.id || typeof run.version !== "number") throw new Error("Enter an explicit search plan before saving.");
        await reviseResearchPlan(run.id, queries, run.version);
      }
      await onRefresh();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "The Run could not be updated. Refresh and retry."); }
    finally { active.current = false; setBusy(false); }
  }
  return <div className="research-notes">
    <fieldset disabled={busy}>
      <legend>Research Run controls</legend>
      <button onClick={() => void act("refresh")}>Refresh Run</button>
      <button disabled={!pausable} onClick={() => void act("pause")}>{run.pause_requested && run.status !== "paused" ? "Pause requested…" : "Pause Run"}</button>
      <button disabled={!resumable} onClick={() => void act("resume")}>{["failed", "blocked"].includes(run.status || "") ? "Recover Run" : "Resume Run"}</button>
      <button disabled={!cancellable} onClick={() => {
        if (window.confirm("Cancel this investigation? Its saved history and evidence will remain available.")) void act("cancel");
      }}>Cancel Run</button>
      <label>Revise saved search plan
        <textarea value={draft} disabled={!editable} onChange={event => setDraft(event.target.value)} rows={4} />
      </label>
      <button disabled={!editable || !draft.trim()} onClick={() => void act("save")}>Save revised plan</button>
    </fieldset>
    <p>Pause settles after the current step is recorded. Plans can change only before source collection starts; existing evidence is never overwritten.</p>
    <p>Recovery uses the same Run, saved evidence and remaining budgets; it does not reset attempt or cost limits. Cancellation retains history.</p>
    {busy && <p role="status">Updating persisted Run…</p>}
    {error && <p role="alert">{error}</p>}
  </div>;
}
