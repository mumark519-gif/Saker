import type { WorkMission } from "../lib/api";
import MissionRunHistory from "./MissionRunHistory";

export default function WorkRoutines(props: {
  missions: WorkMission[]; loading: boolean; available: boolean; busy: boolean;
  onConfigure: () => void; onOpenRun: (id: string) => void;
  onState: (mission: WorkMission, status: "active" | "paused") => void;
  onEditSchedule?: (mission:WorkMission)=>void;
}) {
  const routines = props.missions.filter(mission => mission.deadline_at || mission.schedule_cron || mission.run_once_at || mission.webhook_enabled || mission.event_subscription || mission.finance_condition);
  return <section className="work-missions" aria-label="Routines" aria-busy={props.loading}>
    <p>Routines are scheduled or event-driven Missions using the same governed Work runtime. This view checks one bounded batch of Mission records, not your complete account history. Next evaluation is not a promise of successful execution.</p>
    <button type="button" className="soft-button" disabled={props.busy || props.loading} onClick={props.onConfigure}>Configure Mission triggers</button>
    {props.loading ? <p role="status">Loading persisted Routines…</p> : !props.available ? <p role="alert">Routine activity is unavailable. Refresh Work activity to retry; previous state is not actionable.</p> : <div className="work-mission-list">
      {!routines.length && <p>No scheduled or event-driven Missions in this snapshot. Configure a Mission with explicit success criteria and bounded triggers.</p>}
      {routines.map(mission => <article key={mission.id}>
        <strong>{mission.title}</strong><p>{mission.objective}</p><small>{mission.status} · {mission.run_count ?? mission.runs.length} recorded Runs</small>
        {mission.runs_has_more&&<p>Only the latest 25 Runs are shown here. Browse Run history for older work.</p>}
        {mission.schedule_cron && <><p>UTC schedule: <code>{mission.schedule_cron}</code> · Next evaluation: {mission.status === "active" ? mission.next_run_at || "Not recorded; review schedule or limit" : "Not scheduled while inactive"} · Scheduled Run cap: {mission.max_scheduled_runs ?? "Not recorded"}</p><p>Legacy Falcon schedule rules: weekdays use Monday=0 through Sunday=6. Day-of-month and weekday must both match. Standard cron weekday numbering and recurring local timezones are not supported yet.</p></>}
        {mission.run_once_at && <p>Run once: <time dateTime={mission.run_once_at}>{mission.run_once_at}</time> · Next evaluation: {mission.status === "active" ? mission.next_run_at || "Not recorded; review schedule" : "Not scheduled while inactive"}. A dispatched timestamp cannot be resumed; edit the time to schedule another Run.</p>}
        {mission.webhook_enabled && <p>Webhook enabled · Run cap: {mission.max_webhook_runs ?? "Not recorded"}. Incoming payloads cannot change the Mission instructions.</p>}
        {mission.event_subscription && <p>Verified Run event · Source Run: <code>{mission.event_subscription.source_job_id}</code> · Run cap: {mission.event_subscription.max_runs}</p>}
        {mission.finance_condition && <p>Finance condition · Alert: <code>{mission.finance_condition.alert_id}</code> · Run cap: {mission.finance_condition.max_runs}</p>}
        {mission.deadline_at && <p>New-Run admission deadline: <time dateTime={mission.deadline_at}>{mission.deadline_at}</time>. {mission.deadline_elapsed ? "Deadline elapsed; review the paused deadline before resuming." : "Existing Runs may continue beyond the cutoff."}</p>}
        <p>Last recorded Run time: {mission.last_run_at || "Not recorded"}</p>
        {mission.schedule_error&&<p role="alert">Scheduled dispatch failed for {mission.schedule_error.due_at}. Last observed: {mission.schedule_error.observed_at}. No new Run is confirmed by this error. {mission.schedule_error.exhausted ? "Automatic dispatch attempts exhausted. Mission is paused; review and edit its schedule before resuming." : `While active, the scheduler may retry${mission.schedule_error.retry_after ? ` after ${mission.schedule_error.retry_after}` : ""}; pause to stop dispatch and review or edit the schedule.`} {mission.schedule_error.attempts !== undefined&&`Failed attempts: ${mission.schedule_error.attempts} / ${mission.schedule_error.attempt_limit}.`} Run completion still requires verification.</p>}
        {mission.status !== "cancelled" && <button type="button" className="soft-button" disabled={props.busy||Boolean(mission.status==="paused"&&(mission.schedule_error?.exhausted||mission.deadline_elapsed))} onClick={() => props.onState(mission, mission.status === "active" ? "paused" : "active")}>{mission.status === "active" ? "Pause Routine" : "Resume Routine"}</button>}
        {props.onEditSchedule && <button type="button" className="soft-button" disabled={props.busy||mission.status!=="paused"} onClick={()=>props.onEditSchedule?.(mission)}>Edit paused schedule</button>}
        <div className="work-mission-runs">{mission.runs.map(run => <button type="button" disabled={props.busy} key={run.job.id} onClick={() => props.onOpenRun(run.job.id)}>
          <span>{run.job.title || run.job.goal}</span><small>{run.job.status} · Criteria: {run.evaluation?.status || "pending"} · {run.job.proof_available ? "Proof available" : "No completion Proof available"}</small>
          {run.job.error && <small>{run.job.error}</small>}
        </button>)}</div>
        <MissionRunHistory key={mission.id} missionId={mission.id} busy={props.busy} onOpenRun={props.onOpenRun}/>
      </article>)}
    </div>}
  </section>;
}
