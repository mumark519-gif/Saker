import { useEffect, useState } from "react";
import { parseTime, when, workApi, type Project, type Routine } from "./api";

const SCHEDULES = [
  { label: "Every day at 9:00", cron: "0 9 * * *" },
  { label: "Every weekday at 9:00", cron: "0 9 * * 1-5" },
  { label: "Every Monday at 9:00", cron: "0 9 * * 1" },
  { label: "First day of each month", cron: "0 9 1 * *" },
];

// Ready-made, like Claude Duet: one tap and Saker does it on its own every time. They read Gmail and Calendar when
// those are connected, draft but never send, and finish with a short brief (which reaches the phone as a notification).
export const READY = [
  { title: "Morning brief", cron: "0 8 * * *", when: "Every day at 8:00",
    about: "Today's meetings, emails that need you, with replies drafted.",
    objective: "Write my morning brief. Use gmail_search for emails from the last 24 hours that are unread or look important, open the ones that matter with read_email when you have it, "
      + "and calendar_list for today and tomorrow. If Gmail or Calendar isn't connected, say in one line which to connect, "
      + "then do what you can. The brief, short and in this order: 1) Today: each meeting with its time, who's in it, and "
      + "anything to prepare. 2) Needs your reply: who, what they want, and a drafted reply for each (don't send anything). "
      + "3) Worth knowing: one line each. 4) One suggestion to make today easier. Never send emails or change events." },
  { title: "Week ahead", cron: "0 8 * * 1", when: "Every Monday at 8:00",
    about: "The week's meetings, clashes, and what to prepare.",
    objective: "Plan my week. Use calendar_list for the next 7 days and gmail_search for emails from the last 3 days about "
      + "meetings or deadlines. If Calendar isn't connected, say so in one line. Give me: the week day by day (meetings with "
      + "times), clashes or back-to-back days, deadlines, what to prepare and when, and free blocks for focused work. Suggest "
      + "changes but don't change any event or send anything." },
  { title: "Evening inbox tidy", cron: "0 18 * * 1-5", when: "Every weekday at 18:00",
    about: "What came in today, sorted, with replies drafted.",
    objective: "Tidy today's inbox. Use gmail_search (limit 25) for today's emails and read_email, when you have it, for those that may need a reply. Sort them: needs a reply (with a drafted reply each, "
      + "not sent), waiting on someone else, newsletters and notifications to skim, and anything that looks like spam or a "
      + "scam (say why). If Gmail isn't connected, say so in one line. Don't send, delete or archive anything." },
];

type Kind = "scheduled" | "automations";
const COPY: Record<Kind, { title: string; intro: string; create: string; empty: string; nameHint: string; taskHint: string }> = {
  scheduled: {
    title: "Scheduled", create: "Schedule it",
    intro: "Saker runs these on its own, on the schedule you pick.",
    empty: "Nothing scheduled yet. Try a daily news brief or a weekly competitor check.",
    nameHint: "Weekly competitor check",
    taskHint: "Check the pricing pages of our three main competitors and summarize any changes",
  },
  automations: {
    title: "Automations", create: "Save automation",
    intro: "Tasks you run again and again. Save one here and start it with a single click.",
    empty: "No automations yet. Save a task you repeat often.",
    nameHint: "Tidy my week",
    taskHint: "Look at my calendar for this week, flag clashes, and draft replies to anything that needs rescheduling",
  },
};

export default function Routines({ project, kind = "scheduled" }: { project: Project; kind?: Kind }) {
  const copy = COPY[kind];
  const [rows, setRows] = useState<Routine[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [objective, setObjective] = useState("");
  const [cron, setCron] = useState(kind === "scheduled" ? SCHEDULES[1].cron : "");
  const [busy, setBusy] = useState(false);

  const load = () => workApi.routines()
    .then(list => setRows(list.filter(r => kind === "scheduled" ? !!r.schedule_cron : !r.schedule_cron)))
    .catch(e => setError(e instanceof Error ? e.message : "Couldn't load this list. Reload to try again."));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { void load(); }, [kind]);

  async function run(action: () => Promise<unknown>) {
    setBusy(true); setError(null);
    try { await action(); await load(); } catch (e) { setError(e instanceof Error ? e.message : "That didn't work."); }
    finally { setBusy(false); }
  }

  return (
    <div className="fw-page">
      <header className="fw-page-head"><h1>{copy.title}</h1><p>{copy.intro}</p></header>
      <form className="fw-card fw-routine-form" onSubmit={e => {
        e.preventDefault();
        if (title.trim() && objective.trim()) void run(async () => {
          await workApi.createRoutine(project.id, title.trim(), objective.trim(), kind === "scheduled" ? cron : null);
          setTitle(""); setObjective("");
        });
      }}>
        <label>Name<input value={title} maxLength={200} onChange={e => setTitle(e.target.value)} placeholder={copy.nameHint} /></label>
        <label>Task<textarea rows={2} value={objective} onChange={e => setObjective(e.target.value)} placeholder={copy.taskHint} /></label>
        {kind === "scheduled" && <label>When<select value={cron} onChange={e => setCron(e.target.value)}>
          {SCHEDULES.map(s => <option key={s.label} value={s.cron}>{s.label}</option>)}
        </select></label>}
        <button className="fw-btn fw-btn-primary" disabled={busy || !title.trim() || !objective.trim()}>{copy.create}</button>
      </form>
      {kind === "scheduled" && rows !== null && (() => {
        const taken = new Set(rows.filter(r => r.status !== "cancelled").map(r => r.title));
        const offered = READY.filter(t => !taken.has(t.title));
        return offered.length > 0 && (
          <section className="fw-ready" aria-label="Ready to start">
            <h2>Ready to start</h2>
            <div className="fw-ready-grid">
              {offered.map(t => (
                <div key={t.title} className="fw-card fw-ready-card">
                  <strong>{t.title}</strong>
                  <span>{t.about}</span>
                  <small>{t.when}. Uses Gmail and Calendar when connected. Never sends anything.</small>
                  <button type="button" className="fw-btn fw-btn-small fw-btn-primary" disabled={busy}
                          onClick={() => void run(() => workApi.createRoutine(project.id, t.title, t.objective, t.cron))}>Turn on</button>
                </div>
              ))}
            </div>
          </section>
        );
      })()}
      {error && <p className="fw-banner fw-banner-error">{error}</p>}
      {rows === null ? <p className="fw-empty">Loading…</p> : rows.filter(r => r.status !== "cancelled").length === 0
        ? <p className="fw-empty">{copy.empty}</p>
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
