import {useEffect,useRef,useState} from "react";
import {listNotifications,markNotificationRead,setWorkNotifications,type FalconNotificationPage} from "../lib/api";

export default function NotificationInbox({onReviewMissions,onReviewRun}:{onReviewMissions:()=>void;onReviewRun?:(id:string)=>void}) {
  const [page,setPage]=useState<FalconNotificationPage|null>(null);
  const [loading,setLoading]=useState(true);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState<string|null>(null);
  const mounted=useRef(true);
  const pending=useRef(false);
  const requestVersion=useRef(0);
  const pagePending=useRef(false);
  const requestedOffset=useRef(0);
  async function load(offset=0) {
    if(pagePending.current)return;
    pagePending.current=true;
    requestedOffset.current=offset;
    const version=++requestVersion.current;
    setLoading(true);setError(null);
    try {
      const next=await listNotifications(offset,25);
      if(mounted.current&&version===requestVersion.current)setPage(next);
    } catch {if(mounted.current&&version===requestVersion.current)setError("Notifications could not be loaded. Retry before relying on this snapshot.");}
    finally {if(version===requestVersion.current){pagePending.current=false;if(mounted.current)setLoading(false);}}
  }
  useEffect(()=>{mounted.current=true;void load();return()=>{mounted.current=false;pagePending.current=false;requestVersion.current++;};},[]);
  async function change(action:()=>Promise<unknown>) {
    if(pending.current||loading||error)return;
    pending.current=true;setBusy(true);setError(null);
    try {await action();if(mounted.current)await load(page?.offset||0);}
    catch {if(mounted.current)setError("Notification change was not confirmed. Refresh before retrying; no local success is claimed.");}
    finally {pending.current=false;if(mounted.current)setBusy(false);}
  }
  const disabled=loading||busy||Boolean(error);
  return <section className="settings-list" aria-label="Notification inbox" aria-busy={loading||busy}>
    <p>In-app notices cover Work Decision requests, verified general Work completion, Mission deadline expiry and exhausted scheduled dispatch. Email and push delivery are not connected. Refresh to discover new notices. Older Decision notices do not establish that an approval is still pending or valid.</p>
    <button className="soft-button" disabled={loading||busy} onClick={()=>void load(requestedOffset.current)}>Refresh notifications</button>
    {loading&&<p role="status">Loading persisted notifications…</p>}
    {error&&<p role="alert">{error}</p>}
    {page&&<>
      <label className="settings-row"><span><strong>Work attention notifications</strong><small>Turning this off stops future in-app Work notices. Existing notices remain available.</small></span><input type="checkbox" aria-label="Work attention notifications" checked={page.work_enabled} disabled={disabled} onChange={event=>void change(()=>setWorkNotifications(event.target.checked))}/></label>
      {!loading&&!error&&<p>{page.unread_count} unread notices across your inbox.</p>}
      {page.notifications.map(notice=><article className="research-notes" key={notice.id}>
        <h3>{notice.title}</h3><p>{notice.message}</p>
        <p>{notice.work_job_id?<>Run: <code>{notice.work_job_id}</code></>:<>Mission: <code>{notice.mission_id}</code></>} · Recorded <time dateTime={notice.created_at}>{notice.created_at}</time> · {notice.read_at?"Read":"Unread"}</p>
        {notice.work_job_id&&onReviewRun&&<button className="soft-button" onClick={()=>onReviewRun(notice.work_job_id!)}>Review Run</button>}
        {!notice.read_at&&<button className="soft-button" disabled={disabled} onClick={()=>void change(()=>markNotificationRead(notice.id))}>Mark read</button>}
      </article>)}
      {!loading&&!error&&!page.notifications.length&&<p>No notifications in this page.</p>}
      <div className="work-mission-actions"><button className="soft-button" disabled={disabled||page.offset===0} onClick={()=>void load(Math.max(0,page.offset-page.limit))}>Previous notifications</button><button className="soft-button" disabled={disabled||!page.has_more} onClick={()=>void load(page.offset+page.limit)}>Older notifications</button><button className="soft-button" onClick={onReviewMissions}>Review Missions</button></div>
    </>}
  </section>;
}
