import { useEffect, useRef, useState } from "react";
import { listWorkMissionPage, type WorkMissionPage, type WorkMission } from "../lib/api";
import WorkRoutines from "./WorkRoutines";
import MissionScheduleEditor from "./MissionScheduleEditor";

export default function WorkRoutineLibrary(props: {
  busy: boolean; onConfigure: () => void; onOpenRun: (id: string) => void;
  onState: (mission: WorkMission, status: "active" | "paused") => Promise<void>;
  onRegisterLeaveCheck?: (check:(()=>Promise<boolean>)|null)=>void;
}) {
  const [page, setPage] = useState<WorkMissionPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [editing,setEditing]=useState<WorkMission|null>(null);
  const revision = useRef(0);
  const lifecycle = useRef(0);
  const changing = useRef(false);
  const [changingState, setChangingState] = useState(false);
  async function load(offset=0) {
    const request = ++revision.current;
    setLoading(true); setError(null);
    try {
      const result = await listWorkMissionPage(offset);
      if (request === revision.current) setPage(result);
    } catch (failure) {
      if (request === revision.current) setError(failure instanceof Error ? failure.message : "Routines could not be loaded.");
    } finally { if (request === revision.current) setLoading(false); }
  }
  useEffect(() => { lifecycle.current++; void load(); return () => { revision.current++; lifecycle.current++; }; }, []);
  async function change(mission: WorkMission, status: "active" | "paused") {
    if (changing.current || props.busy || loading || error || editing) return;
    changing.current = true; setChangingState(true);
    const request = revision.current;
    const currentLifecycle = lifecycle.current;
    try {
      await props.onState(mission, status);
      if (request === revision.current) await load(page?.offset || 0);
    } catch (failure) {
      if (request === revision.current) setError(failure instanceof Error ? failure.message : "Routine state could not be changed.");
    } finally { changing.current = false; if (currentLifecycle === lifecycle.current) setChangingState(false); }
  }
  const busy = props.busy || changingState || Boolean(editing);
  return <section aria-label="Routine library" aria-busy={loading || changingState}>
    <button type="button" className="soft-button" disabled={busy || loading} onClick={() => void load()}>Refresh Routines</button>
    {error && <div role="alert">{error}<button type="button" disabled={busy || loading} onClick={() => void load(page?.offset || 0)}>Retry Routines</button></div>}
    <WorkRoutines missions={page?.missions || []} loading={loading} available={!error && Boolean(page)} busy={busy}
      onConfigure={props.onConfigure} onOpenRun={props.onOpenRun} onState={(mission,status) => void change(mission,status)} onEditSchedule={mission=>setEditing(mission)} />
    {editing && <MissionScheduleEditor key={editing.id} mission={editing} onRegisterLeaveCheck={props.onRegisterLeaveCheck}
      onClose={()=>setEditing(null)} onSaved={updated=>{setEditing(updated);setPage(current=>current?{...current,missions:current.missions.map(item=>item.id===updated.id?updated:item)}:current);}} />}
    {page && <div className="work-mission-actions">
      <button type="button" disabled={busy || loading || page.offset===0} onClick={() => void load(Math.max(0,page.offset-page.limit))}>Previous Routine batch</button>
      <span>Mission batch {Math.floor(page.offset/page.limit)+1}. {page.has_more ? "More Mission records remain, even if this batch has no Routines." : "No further Mission records in this response."}</span>
      <button type="button" disabled={busy || loading || !page.has_more} onClick={() => void load(page.offset+page.limit)}>Next Routine batch</button>
    </div>}
  </section>;
}
