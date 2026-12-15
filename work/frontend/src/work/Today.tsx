import { useEffect, useState } from "react";
import { ArrowRight, CheckCircle2, Hand, Loader2, MessageCircleQuestion, Play, Sun, Sunrise } from "lucide-react";
import { parseTime, statusLabel, TERMINAL, WAITING_ON_YOU, when, workApi, type Job, type Project, type Routine } from "./api";
import { READY } from "./Routines";
import { BRAND } from "./brand";

const BRIEF = READY[0];
const DAY = 24 * 60 * 60 * 1000;

function greeting(now = new Date()): string {
  const h = now.getHours();
  return h < 5 ? "Good evening" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

function briefCron(time: string): string {
  const [h, m] = time.split(":").map(Number);
  return `${m || 0} ${h || 8} * * *`;
}

function cronTime(cron?: string | null): string {
  const [m, h] = String(cron || "").split(" ");
  if (!/^\d+$/.test(m || "") || !/^\d+$/.test(h || "")) return "";
  return `${h.padStart(2, "0")}:${m.padStart(2, "0")}`;
}

/** Today, like Claude Duet's home: what needs you, what Saker is doing, what it finished, and your morning brief. */
export default function Today({ project }: { project: Project }) {
  const [jobs, setJobs] = useState<Job[] | null>(null);
  const [routines, setRoutines] = useState<Routine[]>([]);
  const [time, setTime] = useState("08:00");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  function load() {
    workApi.jobs().then(setJobs).catch(() => setJobs([]));
    workApi.routines().then(setRoutines).catch(() => setRoutines([]));
  }
  useEffect(() => {
    load();
    const timer = window.setInterval(load, 20_000);
    const onFocus = () => load();
    window.addEventListener("focus", onFocus);
    return () => { window.clearInterval(timer); window.removeEventListener("focus", onFocus); };
  }, []);

  const brief = routines.find(r => r.title === BRIEF.title && r.status !== "cancelled");
  const all = jobs ?? [];
  const needsYou = all.filter(j => WAITING_ON_YOU.has(j.status));
  const working = all.filter(j => !TERMINAL.has(j.status) && !WAITING_ON_YOU.has(j.status));
  const done = all.filter(j => j.status === "completed" && j.completed_at && Date.now() - parseTime(j.completed_at).getTime() < DAY).slice(0, 6);
  const lastBrief = all.find(j => (j.title || j.goal || "").startsWith("Write my morning brief") || j.goal === BRIEF.objective);

  async function startBrief() {
    setBusy(true); setError("");
    try {
      if (brief && brief.status === "paused") await workApi.setRoutineState(brief.id, "active");
      else if (!brief) await workApi.createRoutine(project.id, BRIEF.title, BRIEF.objective, briefCron(time));
      load();
    } catch (e) { setError(e instanceof Error ? e.message : "Couldn't set that up."); }
    finally { setBusy(false); }
  }
  async function runBriefNow() {
    if (!brief) return;
    setBusy(true); setError("");
    try { await workApi.runRoutine(brief.id); window.setTimeout(load, 1500); }
    catch (e) { setError(e instanceof Error ? e.message : "Couldn't start it."); }
    finally { setBusy(false); }
  }

  const today = new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
  return (
    <div className="sk-today">
      <header className="sk-today-head">
        <p className="sk-today-date">{today}</p>
        <h1>{greeting()}</h1>
        <p className="sk-today-sub">
          {jobs === null ? "Checking your tasks…"
            : needsYou.length ? `${needsYou.length === 1 ? "One thing needs" : `${needsYou.length} things need`} you. ${BRAND.ai} is waiting on ${needsYou.length === 1 ? "it" : "them"}.`
            : working.length ? `Nothing needs you. ${BRAND.ai} is working on ${working.length === 1 ? "one task" : `${working.length} tasks`}.`
            : "Nothing needs you right now."}
        </p>
      </header>

      <section className="sk-today-brief" aria-label="Morning brief">
        <span className="sk-today-brief-icon" aria-hidden><Sunrise size={20} /></span>
        <div className="sk-today-brief-text">
          <strong>Morning brief</strong>
          <span>{brief && brief.status === "active"
            ? `Every day at ${cronTime(brief.schedule_cron) || "8:00"}. ${BRIEF.about}`
            : `${BRIEF.about} It never sends, pays or deletes anything without asking you.`}</span>
        </div>
        <div className="sk-today-brief-actions">
          {brief && brief.status === "active" ? (
            <>
              {lastBrief && <a className="fw-btn fw-btn-small" href={`#/run/${lastBrief.id}`}>Open latest</a>}
              <button type="button" className="fw-btn fw-btn-small" disabled={busy} onClick={() => void runBriefNow()}>
                {busy ? <Loader2 size={13} className="sk-spin" /> : <Play size={13} />} Run now
              </button>
            </>
          ) : (
            <>
              <label className="sk-today-time"><span className="sr-only">Time</span>
                <input type="time" value={time} onChange={e => setTime(e.target.value || "08:00")} />
              </label>
              <button type="button" className="fw-btn fw-btn-primary fw-btn-small" disabled={busy} onClick={() => void startBrief()}>
                {busy ? <Loader2 size={13} className="sk-spin" /> : <Sun size={13} />} Turn on
              </button>
            </>
          )}
        </div>
        {error && <p className="sk-form-error" role="alert">{error}</p>}
      </section>

      <TodayList title="Needs you" empty="Nothing is waiting on you." jobs={needsYou} loading={jobs === null}
                 icon={j => j.status === "waiting_input" ? <MessageCircleQuestion size={15} /> : <Hand size={15} />}
                 note={j => j.status === "waiting_input" ? "Has a question for you" : "Needs your OK to continue"} accent />
      {working.length > 0 && (
        <TodayList title="Working on it" jobs={working} icon={() => <Loader2 size={15} className="sk-spin" />}
                   note={j => `${statusLabel(j.status)} · started ${when(j.started_at || j.created_at)}`} />
      )}
      {done.length > 0 && (
        <TodayList title="Done today" jobs={done} icon={() => <CheckCircle2 size={15} />} note={j => `Finished ${when(j.completed_at)}`} />
      )}
    </div>
  );
}

function TodayList({ title, jobs, icon, note, empty, loading, accent }: {
  title: string; jobs: Job[]; icon: (j: Job) => React.ReactNode; note: (j: Job) => string; empty?: string; loading?: boolean; accent?: boolean;
}) {
  return (
    <section className={`sk-today-list ${accent ? "is-accent" : ""}`} aria-label={title}>
      <h2>{title}{jobs.length > 0 && <span className="sk-today-count">{jobs.length}</span>}</h2>
      {loading ? <p className="sk-today-empty">Loading…</p>
        : jobs.length === 0 ? <p className="sk-today-empty">{empty}</p>
        : (
          <ul>
            {jobs.map(j => (
              <li key={j.id}>
                <a href={`#/run/${j.id}`} className="sk-today-row">
                  <span className="sk-today-row-icon" aria-hidden>{icon(j)}</span>
                  <span className="sk-today-row-text"><strong>{j.title || j.goal}</strong><span>{note(j)}</span></span>
                  <ArrowRight size={15} className="sk-today-row-go" aria-hidden />
                </a>
              </li>
            ))}
          </ul>
        )}
    </section>
  );
}
