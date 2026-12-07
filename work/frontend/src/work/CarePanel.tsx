import { useEffect, useState } from "react";
import { Check, ExternalLink, HeartHandshake, Loader2, RefreshCw, Sparkles, X } from "lucide-react";
import { workApi, type CareIdea, type CarePlan, type Project } from "./api";
import Markdown from "./Markdown";
import { Switch } from "./Settings";

const CADENCES: { id: CarePlan["cadence"]; label: string }[] = [
  { id: "daily", label: "Every day" }, { id: "weekly", label: "Every week" }, { id: "monthly", label: "Every month" },
];

function when(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  const days = Math.round((d.getTime() - Date.now()) / 86400000);
  if (days <= 0) return "soon";
  if (days === 1) return "tomorrow";
  return d.toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" });
}

// Saker Care: Saker keeps looking after this project — researching what's new and what works — and brings ideas to approve.
export default function CarePanel({ project }: { project: Project }) {
  const [plan, setPlan] = useState<CarePlan | null>(null);
  const [ideas, setIdeas] = useState<CareIdea[]>([]);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState({ about: "", goals: "", cadence: "weekly" as CarePlan["cadence"], auto_apply: false });
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showDone, setShowDone] = useState(false);

  const load = () => Promise.all([workApi.carePlan(project.id), workApi.careIdeas(project.id)])
    .then(([p, i]) => { setPlan(p); setIdeas(i); setDraft({ about: p.about, goals: p.goals, cadence: p.cadence, auto_apply: p.auto_apply }); })
    .catch(() => setError("Couldn't load Saker Care."));
  useEffect(() => { void load(); }, [project.id]);

  async function act(key: string, work: () => Promise<unknown>) {
    setBusy(key); setError(null);
    try { await work(); await load(); }
    catch (e) { setError(e instanceof Error ? e.message : "That didn't work. Try again."); }
    finally { setBusy(null); }
  }

  const save = (enabled: boolean) => act("save", async () => {
    await workApi.saveCarePlan(project.id, { enabled, ...draft });
    setEditing(false);
  });

  if (!plan) return null;
  const fresh = ideas.filter(i => i.status === "new");
  const done = ideas.filter(i => i.status !== "new");
  const form = editing || !plan.enabled;

  return (
    <section className="sk-care" aria-labelledby="care-title">
      <header className="sk-care-head">
        <span className="sk-care-mark" aria-hidden><HeartHandshake size={18} /></span>
        <div>
          <h2 id="care-title">Saker Care</h2>
          <p>{plan.enabled
            ? <>Saker is looking after {project.name}. Next check {when(plan.next_run_at)}.</>
            : <>Saker keeps researching for {project.name} (competitors, new features and what works) and brings you ideas with examples. Nothing changes without your OK.</>}</p>
        </div>
        {plan.enabled && !editing && (
          <div className="sk-care-actions">
            <button type="button" className="fw-btn fw-btn-quiet fw-btn-small" disabled={busy !== null}
                    onClick={() => void act("run", async () => { const r = await workApi.runCare(project.id); location.hash = `#/run/${r.job_id}`; })}>
              {busy === "run" ? <Loader2 size={14} className="sk-spin" aria-hidden /> : <RefreshCw size={14} aria-hidden />}Check now
            </button>
            <button type="button" className="fw-btn fw-btn-quiet fw-btn-small" onClick={() => setEditing(true)}>Settings</button>
          </div>
        )}
      </header>

      {form && (
        <form className="sk-care-form" onSubmit={e => { e.preventDefault(); void save(true); }}>
          <label>What is this project?
            <textarea rows={3} maxLength={4000} value={draft.about} onChange={e => setDraft({ ...draft, about: e.target.value })}
                      placeholder="Anything: a website, app, shop, social page, business, channel, job search or goal. e.g. My bakery's site mybakery.com and Instagram @mybakery." />
          </label>
          <label><span>What does better mean to you? <small>Optional</small></span>
            <input maxLength={2000} value={draft.goals} onChange={e => setDraft({ ...draft, goals: e.target.value })}
                   placeholder="More online orders, more followers, less time on admin" />
          </label>
          <fieldset className="sk-care-cadence">
            <legend>How often should Saker check?</legend>
            {CADENCES.map(c => (
              <button key={c.id} type="button" aria-pressed={draft.cadence === c.id} onClick={() => setDraft({ ...draft, cadence: c.id })}>{c.label}</button>
            ))}
          </fieldset>
          <div className="sk-care-auto">
            <div>
              <strong>Do safe improvements automatically</strong>
              <p>Only changes that can be undone and stay inside this project, like drafts and documents. Anything that publishes, posts, sends or spends always waits for you.</p>
            </div>
            <Switch checked={draft.auto_apply} onChange={v => setDraft({ ...draft, auto_apply: v })} label="Do safe improvements automatically" />
          </div>
          <div className="sk-care-buttons">
            {plan.enabled && <button type="button" className="fw-btn fw-btn-quiet" onClick={() => void save(false)} disabled={busy !== null}>Turn off</button>}
            {editing && <button type="button" className="fw-btn fw-btn-quiet" onClick={() => setEditing(false)}>Cancel</button>}
            <button className="fw-btn fw-btn-primary" disabled={busy !== null || draft.about.trim().length < 10}>
              {busy === "save" && <Loader2 size={14} className="sk-spin" aria-hidden />}{plan.enabled ? "Save" : "Turn on Saker Care"}
            </button>
          </div>
        </form>
      )}

      {error && <p className="fw-banner fw-banner-error" role="alert">{error}</p>}

      {plan.enabled && !editing && (
        fresh.length === 0
          ? <p className="sk-care-empty"><Sparkles size={15} aria-hidden />{plan.last_run_at ? "No new ideas waiting. Saker will bring more after its next check." : "Saker is doing its first check. Ideas will show up here, and you'll get a notification."}</p>
          : <ul className="sk-ideas">{fresh.map(i => <IdeaCard key={i.id} idea={i} busy={busy} act={act} />)}</ul>
      )}

      {done.length > 0 && (
        <div className="sk-care-done">
          <button type="button" className="sk-care-toggle" aria-expanded={showDone} onClick={() => setShowDone(!showDone)}>
            {showDone ? "Hide" : "Show"} earlier ideas ({done.length})
          </button>
          {showDone && (
            <ul>{done.map(i => (
              <li key={i.id}>
                <span className={`sk-idea-status is-${i.status}`}>{{ approved: "Approved", auto: "Done automatically", dismissed: "Not now", new: "" }[i.status]}</span>
                {i.job_id ? <a href={`#/run/${i.job_id}`}>{i.title}</a> : <span>{i.title}</span>}
              </li>
            ))}</ul>
          )}
        </div>
      )}
    </section>
  );
}

function IdeaCard({ idea, busy, act }: { idea: CareIdea; busy: string | null; act: (key: string, work: () => Promise<unknown>) => Promise<void> }) {
  const [open, setOpen] = useState(false);
  const [changing, setChanging] = useState(false);
  const [note, setNote] = useState("");
  const approve = () => act(idea.id, async () => { const r = await workApi.approveIdea(idea.id, note.trim()); if (r.job_id) location.hash = `#/run/${r.job_id}`; });
  return (
    <li className="sk-idea">
      <div className="sk-idea-top">
        <span className={`sk-idea-impact is-${idea.impact}`}>{idea.impact === "high" ? "Big win" : idea.impact === "medium" ? "Worth doing" : "Small win"}</span>
        {idea.effort === "small" && <span className="sk-idea-tag">Quick</span>}
        {!idea.safe && <span className="sk-idea-tag">Needs your OK to publish or send</span>}
      </div>
      <h3>{idea.title}</h3>
      <p className="sk-idea-why">{idea.why}</p>
      {idea.example && (
        <>
          <button type="button" className="sk-care-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide example" : "See the example"}</button>
          {open && <div className="sk-idea-example"><Markdown text={idea.example} /></div>}
        </>
      )}
      {idea.evidence.length > 0 && (
        <ul className="sk-idea-sources">{idea.evidence.map(e => (
          <li key={e.url}><a href={e.url} target="_blank" rel="noreferrer noopener">{e.title}<ExternalLink size={12} aria-hidden /></a></li>
        ))}</ul>
      )}
      {changing && (
        <textarea className="sk-idea-note" rows={2} autoFocus maxLength={2000} value={note} onChange={e => setNote(e.target.value)}
                  placeholder="What should Saker do differently? e.g. Use our brand colors, keep it under 100 words" />
      )}
      <div className="sk-idea-buttons">
        <button type="button" className="fw-btn fw-btn-primary fw-btn-small" disabled={busy !== null} onClick={() => void approve()}>
          {busy === idea.id ? <Loader2 size={14} className="sk-spin" aria-hidden /> : <Check size={14} aria-hidden />}{changing ? "Do it with my changes" : "Do it"}
        </button>
        {!changing && <button type="button" className="fw-btn fw-btn-quiet fw-btn-small" onClick={() => setChanging(true)}>Change it</button>}
        <button type="button" className="fw-btn fw-btn-quiet fw-btn-small" disabled={busy !== null}
                onClick={() => void act(idea.id, () => workApi.dismissIdea(idea.id, note.trim()))}><X size={14} aria-hidden />Not now</button>
      </div>
    </li>
  );
}
