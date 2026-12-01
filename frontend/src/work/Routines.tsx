import { useEffect, useState } from "react";
import { parseTime, when, workApi, type Project, type Routine } from "./api";

const SCHEDULES = [
  { label: "Only when I run it", cron: "" },
  { label: "Every weekday at 9:00", cron: "0 9 * * 1-5" },
  { label: "Every Monday at 9:00", cron: "0 9 * * 1" },
  { label: "First day of each month", cron: "0 9 1 * *" },
];

export default function Routines({ project }: { project: Project }) {
  const [rows, setRows] = useState<Routine[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [objective, setObjective] = useState("");
  const [cron, setCron] = useState("");
  const [busy, setBusy] = useState(false);

  const load = () => workApi.routines().then(setRows).catch(e => setError(e instanceof Error ? e.message : "Could not load routines."));
  useEffect(() => { void load(); }, []);

  async function run(action: () => Promise<unknown>) {
    setBusy(true); setError(null);
    try { await action(); await load(); } catch (e) { setError(e instanceof Error ? e.message : "That didn't work."); }
    finally { setBusy(false); }
  }

  return (
    <div className="fw-page">
      <header className="fw-page-head"><h1>Routines</h1></header>
      <form className="fw-card fw-routine-form" onSubmit={e => {
        e.preventDefault();
        if (title.trim() && objective.trim()) void run(async () => {
          await workApi.createRoutine(project.id, title.trim(), objective.trim(), cron || null);
          setTitle(""); setObjective("");
        });
      }}>
        <h2>Create a routine</h2>
        <p>A routine runs the same task on a schedule. Each run gets its own proof.</p>
        <label>Name<input value={title} maxLength={200} onChange={e => setTitle(e.target.value)} placeholder="Weekly competitor check" /></label>
        <label>Task<textarea rows={2} value={objective} onChange={e => setObjective(e.target.value)}
          placeholder="Check the pricing pages of our three main competitors and summarize any changes" /></label>
        <label>When<select value={cron} onChange={e => setCron(e.target.value)}>
          {SCHEDULES.map(s => <option key={s.label} value={s.cron}>{s.label}</option>)}
        </select></label>
        <button className="fw-btn fw-btn-primary" disabled={busy || !title.trim() || !objective.trim()}>Create routine</button>
      </form>
      {error && <p className="fw-banner fw-banner-error">{error}</p>}
      {rows === null ? <p className="fw-empty">Loading routines…</p> : rows.length === 0
        ? <p className="fw-empty">No routines yet.</p>
        : <div className="fw-panel fw-panel-flush"><ul className="fw-list">{rows.filter(r => r.status !== "cancelled").map(r => (
            <li key={r.id} className="fw-routine">
              <span className="fw-dot" data-tone={r.status === "active" ? "live" : "idle"} />
              <span className="fw-list-main"><strong>{r.title}</strong>
                <span>{r.status === "paused" ? "Paused" : r.next_run_at ? `Next run ${parseTime(r.next_run_at).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" })}` : "Runs when you start it"}
                  {r.last_run_at ? `, last ran ${when(r.last_run_at)}` : ""}</span></span>
              <span className="fw-row-actions">
                <button className="fw-btn fw-btn-small" disabled={busy || r.status !== "active"} onClick={() => void run(() => workApi.runRoutine(r.id))}>Run now</button>
                <button className="fw-btn fw-btn-small fw-btn-quiet" disabled={busy}
                  onClick={() => void run(() => workApi.setRoutineState(r.id, r.status === "active" ? "paused" : "active"))}>
                  {r.status === "active" ? "Pause" : "Resume"}</button>
              </span>
            </li>))}
          </ul></div>}
    </div>
  );
}
