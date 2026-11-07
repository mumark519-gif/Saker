import {useCallback, useEffect, useRef, useState} from "react";
import {ApiError, getWorkOverview, type WorkOverview as Overview} from "../lib/api";
import {startWorkPolling} from "../lib/workPolling";

type Destination = "missions"|"runs"|"decisions"|"proof"|"routines"|"artifacts"|"connectors";

/** Account-wide discovery is independent of the parent's recent-Run snapshot. */
export default function WorkOverview({busy,onOpenRun,onNavigate}: {
  busy:boolean; onOpenRun:(id:string)=>void; onNavigate:(surface:Destination)=>void;
}) {
  const [value,setValue]=useState<Overview|null>(null);
  const [loading,setLoading]=useState(true);
  const [error,setError]=useState<string|null>(null);
  const pending=useRef(false);
  const requestedOffset=useRef(0);
  const mounted=useRef(false);
  const refresh=useCallback(async(offset=requestedOffset.current)=>{
    if(pending.current||!mounted.current)return;
    pending.current=true;requestedOffset.current=offset;setLoading(true);
    try{
      const next=await getWorkOverview(undefined,offset);
      if(mounted.current){setValue(next);setError(null);}
    }catch(cause){
      if(mounted.current)setError(cause instanceof ApiError && [401,403].includes(cause.status)
        ? "Work overview access is unavailable. Check your session and permissions before retrying."
        : "Work overview could not be refreshed. Previous records may be stale; retry before relying on them.");
    }finally{pending.current=false;if(mounted.current)setLoading(false);}
  },[]);
  useEffect(()=>{
    mounted.current=true;void refresh();
    const stop=startWorkPolling(refresh,()=>{},()=>{}, {
      schedule:(callback,delay)=>window.setTimeout(callback,delay), cancel:handle=>window.clearTimeout(handle),
    },10000);
    return()=>{mounted.current=false;stop();};
  },[refresh]);
  const disabled=busy||loading||Boolean(error);
  return <section className="work-missions work-command-board work-cowork" aria-label="Account Work overview" aria-busy={loading}>
    <h2>Work</h2>
    <p>Describe the outcome once. Falcon plans, asks when needed, and leaves proof you can reopen — not a status board of half-finished chrome.</p>
    <button type="button" className="soft-button" disabled={loading} onClick={()=>void refresh()}>Refresh account overview</button>
    {loading&&<p role="status">Refreshing persisted account activity…</p>}
    {error&&<p role="alert">{error}</p>}
    {!value&&!loading&&!error&&<p>No account snapshot is available.</p>}
    {value&&<>
      <p>Snapshot as of <time dateTime={value.as_of}>{value.as_of}</time>. This is a read-only view; it does not start or approve work.</p>
      <h3>Recorded Run states</h3>
      {Object.keys(value.run_status_counts).length ? <dl>{Object.entries(value.run_status_counts).map(([status,count])=><div key={status}><dt>{status.replace(/_/g," ")}</dt><dd>{count}</dd></div>)}</dl> : <p>No owned Runs recorded.</p>}
      <h3>Attention-needed Runs · {value.attention_runs.total}</h3>
      <div className="work-mission-runs">{value.attention_runs.items.map(run=><button type="button" key={run.id} disabled={disabled} onClick={()=>onOpenRun(run.id)}><span>{run.title}</span><small>{run.status.replace(/_/g," ")}</small></button>)}</div>
      {!value.attention_runs.total&&<p>No attention-needed Runs in this account snapshot.</p>}
      {value.attention_runs.has_more&&<p>More attention-needed Runs exist. Pending reviews are prioritized; review the Decisions inbox and Run library for other work.</p>}
      <div className="work-mission-actions">
        <button type="button" className="soft-button" disabled={disabled||value.attention_runs.offset===0} onClick={()=>void refresh(Math.max(0,value.attention_runs.offset-value.attention_runs.limit))}>Previous attention Runs</button>
        <button type="button" className="soft-button" disabled={disabled||!value.attention_runs.has_more} onClick={()=>void refresh(value.attention_runs.offset+value.attention_runs.limit)}>Next attention Runs</button>
      </div>
      <button type="button" className="soft-button" disabled={disabled} onClick={()=>onNavigate("decisions")}>Open Decision inbox</button>
      <h3>Active Missions · {value.active_missions.total}</h3>
      {value.active_missions.items.length?<ul>{value.active_missions.items.map(mission=><li key={mission.id}>{mission.title}</li>)}</ul>:<p>No active Missions recorded.</p>}
      {value.active_missions.has_more&&<p>More active Missions exist; open the Mission library.</p>}
      <button type="button" className="soft-button" disabled={disabled} onClick={()=>onNavigate("missions")}>Open Mission library</button>
      <h3>Next persisted evaluations · {value.upcoming_missions.total}</h3>
      <p>Evaluation timestamps are not successful dispatch or completion receipts. Past-due timestamps may need operator attention.</p>
      {value.upcoming_missions.items.length?<ul>{value.upcoming_missions.items.map(mission=><li key={mission.id}>{mission.title} · <time dateTime={mission.next_run_at!}>{mission.next_run_at}</time>{mission.deadline_at&&<> · Admission deadline {mission.deadline_at}</>}</li>)}</ul>:<p>No upcoming evaluations recorded for active Missions.</p>}
      {value.upcoming_missions.has_more&&<p>More scheduled evaluations exist.</p>}
      <button type="button" className="soft-button" disabled={disabled} onClick={()=>onNavigate("routines")}>Open Routine library</button>
      <h3>Recent independently verified work</h3>
      <div className="work-mission-runs">{value.recent_proof.items.map(run=><button type="button" key={run.id} disabled={disabled} onClick={()=>onOpenRun(run.id)}><span>{run.title}</span><small>Completion Proof passed the backend evidence gate</small></button>)}</div>
      {!value.recent_proof.items.length&&<p>No verified completion in the inspected candidate window.</p>}
      <p>{value.recent_proof.inspected} recent completed candidates inspected; {value.recent_proof.withheld} withheld for missing or invalid completion evidence. This is not an account-wide verified total.</p>
      {value.recent_proof.has_more&&<p>More candidates or verified results exist; browse the Proof library.</p>}
      <button type="button" className="soft-button" disabled={disabled} onClick={()=>onNavigate("proof")}>Open Proof library</button>
      <h3>Recent Deliverables · {value.recent_deliverables.total}</h3>
      {value.recent_deliverables.items.length?<ul>{value.recent_deliverables.items.map(item=><li key={item.id}>{item.title} · {item.kind} · version {item.version}</li>)}</ul>:<p>No editable Deliverables recorded.</p>}
      <p>Existence or version does not establish verification. Inspect each Deliverable and its Run evidence.</p>
      {value.recent_deliverables.has_more&&<p>More Deliverables exist.</p>}
      <button type="button" className="soft-button" disabled={disabled} onClick={()=>onNavigate("artifacts")}>Open Deliverable library</button>
      <h3>Connection records · {value.connections.total}</h3>
      {value.connections.items.length?<ul>{value.connections.items.map((item,index)=><li key={`${item.connector_id}-${index}`}>{item.connector_id} · recorded {item.status}</li>)}</ul>:<p>No account Connection installations recorded.</p>}
      <p>Installation status is not a live provider health check or permission grant. No credentials or connection metadata are shown here.</p>
      {value.connections.has_more&&<p>More Connection records exist.</p>}
      <button type="button" className="soft-button" disabled={disabled} onClick={()=>onNavigate("connectors")}>Open Connections</button>
    </>}
  </section>;
}
