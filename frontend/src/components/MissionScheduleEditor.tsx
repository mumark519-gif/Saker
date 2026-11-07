import { useEffect, useRef, useState } from "react";
import { configureWorkMissionSchedule, type WorkMission } from "../lib/api";
import { protectDraftUnload } from "../lib/draftUnload";
import { validRunOnceTime } from "../lib/routineSchedule";
import ConfirmDialog from "./ConfirmDialog";

export default function MissionScheduleEditor({mission,onSaved,onClose,onRegisterLeaveCheck}: {
  mission:WorkMission; onSaved:(mission:WorkMission)=>void; onClose:()=>void;
  onRegisterLeaveCheck?: (check:(()=>Promise<boolean>)|null)=>void;
}) {
  const [baseline,setBaseline]=useState(mission);
  const [schedule,setSchedule]=useState(mission.schedule_cron || "");
  const [cap,setCap]=useState(String(mission.max_scheduled_runs || 1));
  const [once,setOnce]=useState(mission.run_once_at || "");
  const [deadline,setDeadline]=useState(mission.deadline_at || "");
  const [busy,setBusy]=useState(false);
  const saving=useRef(false);
  const mounted=useRef(true);
  const [error,setError]=useState<string|null>(null);
  const [saved,setSaved]=useState(false);
  const [discardOpen,setDiscardOpen]=useState(false);
  const resolver=useRef<((answer:boolean)=>void)|null>(null);
  const deadlineChanged=deadline !== (baseline.deadline_at || "");
  const dirty=deadlineChanged || schedule !== (baseline.schedule_cron || "") || once !== (baseline.run_once_at || "") || Boolean(schedule.trim() && cap !== String(baseline.max_scheduled_runs || 1));
  const valid=!(schedule.trim()&&once.trim()) && validRunOnceTime(once) && validRunOnceTime(deadline) && (!deadline.trim()||!once.trim()||Date.parse(once)<Date.parse(deadline)) && (!schedule.trim() || /^\d+$/.test(cap) && Number(cap)>=1 && Number(cap)<=100);
  async function allowLeave() {
    if(saving.current) return false;
    if(!dirty) return true;
    if(resolver.current) return false;
    setDiscardOpen(true);
    return new Promise<boolean>(resolve=>{resolver.current=resolve;});
  }
  const leave=useRef(allowLeave);leave.current=allowLeave;
  useEffect(()=>{onRegisterLeaveCheck?.(dirty||busy?()=>leave.current():null);return()=>onRegisterLeaveCheck?.(null);},[dirty,busy,onRegisterLeaveCheck]);
  useEffect(()=>{if(dirty||busy)return protectDraftUnload(window);},[dirty,busy]);
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;resolver.current?.(false);resolver.current=null;};},[]);
  function resolveDiscard(answer:boolean){const resolve=resolver.current;resolver.current=null;setDiscardOpen(false);resolve?.(answer);}
  async function save(){
    if(saving.current||baseline.status!=="paused"||!valid||!dirty)return;
    saving.current=true;setBusy(true);setError(null);setSaved(false);
    try{
      const timing: [] | [string|null] | [string|null,string|null] = deadlineChanged ? [once.trim()||null,deadline.trim()||null] : once.trim()||baseline.run_once_at ? [once.trim()||null] : [];
      const updated=await configureWorkMissionSchedule(baseline,schedule.trim()||null,schedule.trim()?Number(cap):null,...timing);
      if(mounted.current){setBaseline(updated);setSchedule(updated.schedule_cron||"");setOnce(updated.run_once_at||"");setDeadline(updated.deadline_at||"");setCap(String(updated.max_scheduled_runs||1));setSaved(true);onSaved(updated);}
    }catch(failure){if(mounted.current)setError(failure instanceof Error?failure.message:"Schedule could not be saved. Your draft is retained.");}
    finally{saving.current=false;if(mounted.current)setBusy(false);}
  }
  return <section className="work-missions" aria-label="Edit Routine schedule" aria-busy={busy}>
    <h3>Edit schedule: {baseline.title}</h3>
    <p>Only paused Missions can be edited. Saving does not resume execution. Choose recurring cron or one-time execution, not both. Leave both blank to disable time-based scheduling; other triggers remain unchanged. The cap includes previously recorded recurring Runs.</p>
    {baseline.status!=="paused"&&<p role="alert">Pause this Mission and reopen the editor before changing its schedule.</p>}
    <fieldset className="work-routine-schedule-fields" disabled={busy||baseline.status!=="paused"}>
      <label>UTC cron schedule<input aria-label="Routine UTC schedule" aria-describedby="routine-cron-help" value={schedule} maxLength={120} onChange={event=>{setSchedule(event.target.value);setSaved(false);}} /></label>
      <p id="routine-cron-help">Legacy Falcon recurring rules use UTC, Monday=0 through Sunday=6, and require both day-of-month and weekday to match. Standard cron weekday numbering and recurring local timezones are not supported yet. Review the next evaluation before resuming.</p>
      <label>Run once later<input aria-label="Routine run once time" value={once} maxLength={64} placeholder="2030-01-01T09:00:00Z" aria-describedby="routine-once-help" onChange={event=>{setOnce(event.target.value);setSaved(false);}} /></label>
      <p id="routine-once-help">Enter a future ISO timestamp with Z (UTC) or an explicit offset, for example 2030-01-01T09:00:00+05:00. One-time execution creates at most one Run for that timestamp, waits for any earlier Run, and then pauses the schedule. Review Run verification separately.</p>
      <label>New-Run admission deadline<input aria-label="Routine Mission deadline" value={deadline} maxLength={64} placeholder="Optional future ISO timestamp with timezone" aria-describedby="routine-deadline-help" onChange={event=>{setDeadline(event.target.value);setSaved(false);}} /></label>
      <p id="routine-deadline-help">Extend, shorten or clear the cutoff for new Runs. A new deadline must be future and later than the first scheduled Run. Clearing removes the cutoff; saving does not resume or cancel existing work. Review this policy change before explicitly resuming.</p>
      {!valid&&<p role="alert">Choose only one schedule. Timestamps must be future with explicit timezones, and a one-time Run must precede the deadline. Recurring scheduling requires a cap from 1 to 100.</p>}
      <label>Cumulative scheduled Run cap<input aria-label="Routine scheduled Run cap" type="number" min={1} max={100} value={cap} onChange={event=>{setCap(event.target.value);setSaved(false);}} /></label>
      <button type="button" className="primary-button" disabled={!valid||!dirty||busy} onClick={()=>void save()}>{busy?"Saving schedule…":"Save paused schedule"}</button>
    </fieldset>
    {error&&<p role="alert">{error} Your draft is retained. If the revision changed, keep this draft or close and reopen after refreshing; Falcon will not silently overwrite the newer schedule.</p>}
    {saved&&<p role="status">Schedule saved. Mission remains paused; resume separately after reviewing the change.</p>}
    <button type="button" className="soft-button" disabled={busy} onClick={()=>void allowLeave().then(allowed=>{if(allowed)onClose();})}>Close schedule editor</button>
    {discardOpen&&<ConfirmDialog title="Discard schedule draft?" description="Your unsaved schedule changes will be lost." cancelLabel="Keep editing" confirmLabel="Discard draft" onCancel={()=>resolveDiscard(false)} onConfirm={()=>resolveDiscard(true)} />}
  </section>;
}
