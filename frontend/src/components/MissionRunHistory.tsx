import { useEffect, useRef, useState } from "react";
import { listWorkMissionRunPage, type WorkMissionRunPage } from "../lib/api";

export default function MissionRunHistory(props: {missionId:string; busy:boolean; onOpenRun:(id:string)=>void}) {
  const [open,setOpen] = useState(false);
  const [page,setPage] = useState<WorkMissionRunPage|null>(null);
  const [loading,setLoading] = useState(false);
  const [error,setError] = useState("");
  const requestedOffset = useRef(0);
  const generation = useRef(0);
  const inFlight = useRef(false);
  useEffect(()=>{
    generation.current++;
    inFlight.current=false;
    requestedOffset.current=0;
    setOpen(false);setPage(null);setLoading(false);setError("");
    return ()=>{ generation.current++; };
  },[props.missionId]);
  async function load(offset:number) {
    if(inFlight.current || props.busy) return;
    inFlight.current=true;
    requestedOffset.current=offset;
    const revision=++generation.current;
    setLoading(true);setError("");
    try {
      const next=await listWorkMissionRunPage(props.missionId,offset);
      if(revision===generation.current) setPage(next);
    } catch(reason) {
      if(revision===generation.current) setError(reason instanceof Error ? reason.message : "Run history unavailable.");
    } finally {
      if(revision===generation.current) {setLoading(false);inFlight.current=false;}
    }
  }
  return <section aria-label="Mission Run history" aria-busy={loading}>
    <button type="button" className="soft-button" disabled={props.busy||loading} onClick={()=>{
      setOpen(!open); if(!open) void load(0);
    }}>{open ? "Close paged history" : "Browse Run history"}</button>
    {open && <>
      <p>Persisted Run history, one page at a time. Open a Run to inspect its verification and Proof.</p>
      {loading && <p role="status">Loading Run history…</p>}
      {error && <p role="alert">{error} <button type="button" className="soft-button" disabled={loading||props.busy} onClick={()=>void load(requestedOffset.current)}>Retry history</button></p>}
      {!loading&&!error&&page?.runs.length===0&&<p>No Runs on this history page.</p>}
      {!error&&<div className="work-mission-runs">{page?.runs.map(run=><button type="button" key={run.job.id} disabled={props.busy||loading} onClick={()=>props.onOpenRun(run.job.id)}>
        <span>{run.job.title||run.job.goal}</span><small>{run.job.status} · Criteria: {run.evaluation.status} · {run.job.proof_available ? "Proof available" : "No completion Proof available"}</small>
      </button>)}</div>}
      {page&&<nav aria-label="Run history pages">
        <button type="button" className="soft-button" disabled={loading||props.busy||page.offset===0} onClick={()=>void load(Math.max(0,page.offset-page.limit))}>Newer Runs</button>
        <button type="button" className="soft-button" disabled={loading||props.busy||!page.has_more} onClick={()=>void load(page.offset+page.limit)}>Older Runs</button>
        <button type="button" className="soft-button" disabled={loading||props.busy} onClick={()=>void load(0)}>Refresh history</button>
      </nav>}
    </>}
  </section>;
}
