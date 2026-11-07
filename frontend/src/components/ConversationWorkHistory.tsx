import { useEffect, useRef, useState } from "react";
import { getWorkJob, listConversationWork, type WorkJob } from "../lib/api";
import { startWorkPolling } from "../lib/workPolling";

export default function ConversationWorkHistory({chatId,privateMode,newRun,onOpen,onRunningChange}:{
  chatId:number|null;privateMode:boolean;newRun:WorkJob|null;onOpen:(id:string)=>void;
  onRunningChange?:(state:{chatId:number|null;active:boolean})=>void;
}) {
  const [jobs,setJobs]=useState<WorkJob[]>([]);
  const [nextOffset,setNextOffset]=useState<number|null>(null);
  const [loading,setLoading]=useState(false);
  const [loadingMore,setLoadingMore]=useState(false);
  const [error,setError]=useState<string|null>(null);
  const [retry,setRetry]=useState(0);
  const generation=useRef(0);
  const pageLock=useRef(false);
  const pollCursor=useRef(0);
  const [refreshError,setRefreshError]=useState<string|null>(null);
  const running=jobs.some(job=>job.worker_active||["queued","planning","running","repairing","verifying"].includes(job.status));
  const watched=jobs.filter(job=>!["completed","failed","cancelled","canceled"].includes(job.status));
  const watchKey=watched.map(job=>`${job.id}:${job.status}`).join("|");
  useEffect(()=>{
    onRunningChange?.({chatId,active:!privateMode&&running});
  },[chatId,privateMode,running,onRunningChange]);
  useEffect(()=>{
    if(chatId===null||privateMode||loading||!watched.length)return;
    const current=generation.current;
    return startWorkPolling(async()=>{
      if(document.hidden||navigator.onLine===false)return [];
      // Bounded round-robin reads retain older loaded pages without allowing
      // a long history to fan out unbounded requests. Never execute a Run.
      const batch=Array.from({length:Math.min(5,watched.length)},(_,index)=>watched[(pollCursor.current+index)%watched.length]);
      pollCursor.current=(pollCursor.current+batch.length)%watched.length;
      const results=await Promise.allSettled(batch.map(job=>getWorkJob(job.id)));
      if(current!==generation.current)return [];
      const failure=results.find(result=>result.status==="rejected");
      setRefreshError(failure?.status==="rejected"?(failure.reason instanceof Error?failure.reason.message:"Could not refresh Work status."):null);
      return results.flatMap(result=>result.status==="fulfilled"?[result.value]:[]);
    },updates=>{
      if(current!==generation.current)return;
      setJobs(previous=>previous.map(job=>updates.find(update=>update.id===job.id)||job));
    },cause=>{if(current===generation.current)setRefreshError(cause instanceof Error?cause.message:"Could not refresh Work status.");}, {
      schedule:(callback,delay)=>window.setTimeout(callback,delay),
      cancel:handle=>window.clearTimeout(handle),
    },5000);
  },[chatId,privateMode,loading,watchKey]);
  useEffect(()=>{
    const current=++generation.current;
    pageLock.current=false;pollCursor.current=0;setRefreshError(null);setLoadingMore(false);setJobs([]);setNextOffset(null);setError(null);
    if(chatId===null||privateMode){setLoading(false);return;}
    setLoading(true);
    void listConversationWork(chatId).then(page=>{
      if(current===generation.current){setJobs(page.jobs);setNextOffset(page.next_offset);}
    }).catch(cause=>{if(current===generation.current)setError(cause instanceof Error?cause.message:"Could not load Work tasks.");})
      .finally(()=>{if(current===generation.current)setLoading(false);});
    return()=>{generation.current++;};
  },[chatId,privateMode,retry,newRun?.id]);

  const loadMore=async()=>{
    if(chatId===null||privateMode||nextOffset===null||pageLock.current||loading)return;
    pageLock.current=true;setLoadingMore(true);setError(null);
    const current=generation.current;
    try {
      const page=await listConversationWork(chatId,nextOffset);
      if(current!==generation.current)return;
      setJobs(previous=>[...previous,...page.jobs.filter(job=>!previous.some(item=>item.id===job.id))]);
      setNextOffset(page.next_offset);
    }catch(cause){if(current===generation.current)setError(cause instanceof Error?cause.message:"Could not load more Work tasks.");}
    finally{if(current===generation.current){pageLock.current=false;setLoadingMore(false);}}
  };
  if(privateMode||chatId===null)return null;
  if(!loading&&!error&&!jobs.length&&!newRun)return null;
  return <details className="conversation-work-history">
    <summary>Work tasks from this conversation{jobs.length?` · ${jobs.length}${nextOffset!==null?"+":""}`:""}</summary>
    {loading&&<p role="status">Loading saved Work tasks…</p>}
    {error&&<p role="alert">{error} <button type="button" disabled={loadingMore} onClick={()=>nextOffset!==null?void loadMore():setRetry(value=>value+1)}>Retry</button></p>}
    {refreshError&&<p role="alert">{refreshError} Saved status is retained; refresh will retry.</p>}
    {jobs.map(job=><button className="conversation-work-row" type="button" key={job.id} onClick={()=>onOpen(job.id)}>
      <span>{job.title||job.goal}</span><small>{job.status.replace(/_/g," ")} · Review run →</small>
    </button>)}
    {nextOffset!==null&&<button type="button" disabled={loadingMore} onClick={()=>void loadMore()}>{loadingMore?"Loading…":"Load more Work tasks"}</button>}
  </details>;
}
