import { useEffect, useState } from "react";
import { Activity, AlertTriangle, Check, ExternalLink, Loader2, Pause, Pencil, Play, Plus, ShieldCheck, Sparkles, Trash2 } from "lucide-react";
import { workApi, type CareIdea, type CarePlan, type Guardian, type Project } from "./api";
import { CareDoneLine } from "./CareDone";
import CareRunNote from "./CareRunNote";
import { useConfirm } from "./useConfirm";
import Markdown from "./Markdown";
import BrandIcon from "../components/BrandIcon";
import { connectorApp } from "../lib/connectors";
import CareNotNow, { notNowReason, notNowWritten } from "./CareNotNow";
import CareChange, { editedExample } from "./CareChange";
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

const KINDS: { id: Guardian["kind"]; name: string; line: string; needsSite: boolean }[] = [
  { id: "website", name: "Website care", line: "Checks your site every day (up, speed, broken links, search basics) and brings fixes.", needsSite: true },
  { id: "growth", name: "Growth care", line: "Finds realistic ways to get more customers, sales or sign-ups.", needsSite: false },
  { id: "social", name: "Social care", line: "Grows your social pages with content that works right now.", needsSite: false },
  { id: "general", name: "Custom", line: "Anything else you want Saker to keep looking after.", needsSite: false },
];

function ago(iso: string | null | undefined): string {
  if (!iso) return "never";
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (minutes < 2) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 48 * 60) return `${Math.round(minutes / 60)} hr ago`;
  return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

// Guardians: Saker keeps looking after what matters to you, checking it for real every day, researching what works,
// bringing ideas to approve, and measuring what changed after each one. Nothing changes without your OK.
export default function CarePanel({ project }: { project: Project }) {
  const [guardians, setGuardians] = useState<Guardian[] | null>(null);
  const [ideas, setIdeas] = useState<CareIdea[]>([]);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { confirm, element: confirmDialog } = useConfirm();

  const load = () => Promise.all([workApi.guardians(project.id), workApi.careIdeas(project.id)])
    .then(([g, i]) => { setGuardians(g.guardians); setIdeas(i); })
    .catch(() => setError("Couldn't load Saker Care for this project."));
  useEffect(() => { void load(); }, [project.id]);

  async function act(key: string, work: () => Promise<unknown>) {
    setBusy(key); setError(null);
    try { await work(); await load(); }
    catch (e) { setError(e instanceof Error ? e.message : "That didn't work. Try again."); }
    finally { setBusy(null); }
  }

  if (!guardians) return null;
  const empty = guardians.length === 0;
  return (
    <section className="sk-care" aria-labelledby="care-title">
      {confirmDialog}
      <header className="sk-care-head">
        <span className="sk-care-mark" aria-hidden><ShieldCheck size={18} /></span>
        <div>
          <h2 id="care-title">Saker Care</h2>
          <p>{empty
            ? <>Give Saker something to look after for {project.name}. It checks it for real, researches what works, brings you ideas with examples and measures what changed. Nothing changes without your OK.</>
            : <>Looking after {project.name}. {guardians.filter(g => g.enabled).length} active.</>}</p>
        </div>
        {!adding && (
          <div className="sk-care-actions">
            <button type="button" className="fw-btn fw-btn-quiet fw-btn-small" onClick={() => setAdding(true)}><Plus size={14} aria-hidden />Add care</button>
          </div>
        )}
      </header>

      {error && <p className="fw-banner fw-banner-error" role="alert">{error}</p>}
      {adding && <GuardianForm busy={busy} onCancel={() => setAdding(false)}
                               onSave={body => act("add", async () => { await workApi.createGuardian(project.id, body as never); setAdding(false); })} />}

      <ul className="sk-guardians">
        {guardians.map(g => (
          <li key={g.id} className="sk-guardian" data-paused={!g.enabled || undefined}>
            {editing === g.id ? (
              <GuardianForm guardian={g} busy={busy} onCancel={() => setEditing(null)}
                            onSave={body => act(`edit-${g.id}`, async () => { await workApi.updateGuardian(g.id, body); setEditing(null); })} />
            ) : (
              <GuardianCard g={g} busy={busy} ideas={ideas.filter(i => (i.plan_id ?? g.id) === g.id || (!i.plan_id && guardians.length === 1))}
                            act={act} onEdit={() => setEditing(g.id)}
                            onUndo={i => void (async () => {
                              if (await confirm(`Undo "${i.title}"?`, { body: "Saker starts a task that puts back exactly what this change did. Nothing else is touched.", confirmLabel: "Undo change" }))
                                await act(`undo-${i.id}`, async () => { const r = await workApi.undoIdea(i.id); if (r.job_id) location.hash = `#/run/${r.job_id}`; });
                            })()}
                            onRemove={async () => {
                              if (await confirm(`Remove ${g.name}?`, { body: "It stops checking and researching. Ideas you already approved keep their tasks.", confirmLabel: "Remove", danger: true }))
                                await act(`del-${g.id}`, () => workApi.deleteGuardian(g.id));
                            }} />
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

function Trend({ checks }: { checks: Guardian["checks"] }) {
  if (checks.length < 2) return null;
  const top = Math.max(1, ...checks.map(c => c.issues + c.down * 3));
  return (
    <div className="sk-trend" role="img" aria-label={`Problems found over the last ${checks.length} checks: ${checks.map(c => c.issues).join(", ")}`}>
      {checks.map((c, i) => <i key={i} data-down={c.down ? true : undefined} style={{ height: `${Math.max(8, ((c.issues + c.down * 3) / top) * 100)}%` }} title={`${new Date(c.at).toLocaleDateString()}: ${c.issues} problem${c.issues === 1 ? "" : "s"}`} />)}
    </div>
  );
}

function GuardianCard({ g, ideas, busy, act, onEdit, onRemove, onUndo }: {
  g: Guardian; ideas: CareIdea[]; busy: string | null; onEdit: () => void; onRemove: () => void; onUndo: (idea: CareIdea) => void;
  act: (key: string, work: () => Promise<unknown>) => Promise<void>;
}) {
  const [showIssues, setShowIssues] = useState(false);
  const [showDone, setShowDone] = useState(false);
  const fresh = ideas.filter(i => i.status === "new");
  const done = ideas.filter(i => i.status !== "new");
  const sites = g.last_check?.sites ?? [];
  const own = g.assets.filter(a => a.role !== "competitor");
  const rivals = g.assets.filter(a => a.role === "competitor");
  const watched = g.last_check?.competitors ?? [];
  const moves = g.competitor_moves ?? [];
  const issues = sites.flatMap(s => s.issues.map(text => ({ site: s.url, text })));
  return (
    <>
      <div className="sk-guardian-head">
        <div>
          <h3>{g.name}{!g.enabled && <span className="sk-idea-tag">Paused</span>}</h3>
          <p>{g.goals || g.about}</p>
          <CareRunNote run={g.last_run} />
        </div>
        <div className="sk-care-actions">
          {g.assets.length > 0 && (
            <button type="button" className="fw-btn fw-btn-quiet fw-btn-small" disabled={busy !== null}
                    onClick={() => void act(`check-${g.id}`, () => workApi.checkGuardian(g.id))}>
              {busy === `check-${g.id}` ? <Loader2 size={14} className="sk-spin" aria-hidden /> : <Activity size={14} aria-hidden />}Check now
            </button>
          )}
          <button type="button" className="fw-btn fw-btn-quiet fw-btn-small" disabled={busy !== null || !g.enabled}
                  onClick={() => void act(`run-${g.id}`, async () => { const r = await workApi.runGuardian(g.id); location.hash = `#/run/${r.job_id}`; })}>
            {busy === `run-${g.id}` ? <Loader2 size={14} className="sk-spin" aria-hidden /> : <Sparkles size={14} aria-hidden />}Look for ideas
          </button>
          <button type="button" className="fw-btn fw-btn-quiet fw-btn-small" disabled={busy !== null}
                  onClick={() => void act(`pause-${g.id}`, () => workApi.updateGuardian(g.id, { enabled: !g.enabled }))}>
            {g.enabled ? <><Pause size={14} aria-hidden />Pause</> : <><Play size={14} aria-hidden />Resume</>}
          </button>
          <button type="button" className="sk-icon-btn" onClick={onEdit} aria-label={`Edit ${g.name}`} title="Edit"><Pencil size={14} /></button>
          <button type="button" className="sk-icon-btn" onClick={() => void onRemove()} aria-label={`Remove ${g.name}`} title="Remove"><Trash2 size={14} /></button>
        </div>
      </div>

      {own.length > 0 && (
        <div className="sk-guardian-sites">
          {own.map(a => {
            const s = sites.find(x => x.url === a.url);
            const state = !s ? "unknown" : !s.up ? "down" : s.issues.length ? "issues" : "ok";
            return (
              <a key={a.url} href={a.url} target="_blank" rel="noreferrer noopener" className="sk-site" data-state={state}>
                <i aria-hidden />{a.label || a.url.replace(/^https?:\/\//, "").replace(/\/$/, "")}
                <span>{!s ? "Not checked yet" : !s.up ? "Down" : `${s.ms ? `${(s.ms / 1000).toFixed(1)}s` : "Up"}${s.issues.length ? ` · ${s.issues.length} to fix` : " · All good"}`}</span>
              </a>
            );
          })}
          {own.map(a => {
            const lh = sites.find(x => x.url === a.url)?.lighthouse;
            if (!lh) return null;
            const ring = (label: string, value?: number) => value == null ? null : (
              <span className="sk-lh" data-level={value >= 90 ? "good" : value >= 50 ? "ok" : "poor"} title={`${label}: ${value}/100`}>
                <b>{value}</b><small>{label}</small>
              </span>);
            return (
              <div key={`lh-${a.url}`} className="sk-lh-row" aria-label={`Lighthouse on phones for ${a.label || a.url}`}>
                {ring("Speed", lh.performance)}{ring("Accessibility", lh.accessibility)}{ring("Best practices", lh.best_practices)}{ring("SEO", lh.seo)}
                {lh.lcp_ms != null && <span className="sk-lh-vital">Main content shows in {(lh.lcp_ms / 1000).toFixed(1)} s</span>}
                {lh.top_fixes && lh.top_fixes.length > 0 && <span className="sk-lh-vital">Biggest win: {lh.top_fixes[0]}</span>}
              </div>
            );
          })}
          <span className="sk-guardian-meta">Checked {ago(g.last_check_at)} · checks every day, Lighthouse every week</span>
          <Trend checks={g.checks} />
        </div>
      )}
      {rivals.length > 0 && (
        <div className="sk-guardian-rivals">
          <h4>Competitors it watches</h4>
          <ul>
            {rivals.map(a => {
              const r = watched.find(x => x.url === a.url);
              const last = r?.changes?.length ? r.changes.join(" ") : r ? (r.up ? "No changes since the last look." : "Couldn't open it today.") : "Not checked yet.";
              return (
                <li key={a.url}>
                  <a href={a.url} target="_blank" rel="noreferrer noopener">{a.label || host(a.url)}</a>
                  <span data-changed={r?.changes?.length ? true : undefined}>{last}</span>
                  {r?.prices && r.prices.length > 0 && <small>Prices on the page: {r.prices.slice(0, 4).join(", ")}</small>}
                </li>
              );
            })}
          </ul>
          {moves.length > 0 && (
            <details>
              <summary>Recent moves ({moves.length})</summary>
              <ul>{moves.slice(-10).reverse().map((m, i) => <li key={i}><time>{m.at.slice(0, 10)}</time> {m.who}: {m.text}</li>)}</ul>
            </details>
          )}
        </div>
      )}
      {issues.length > 0 && (
        <div className="sk-guardian-issues">
          <button type="button" className="sk-care-toggle" aria-expanded={showIssues} onClick={() => setShowIssues(!showIssues)}>
            {showIssues ? "Hide" : "Show"} what it found ({issues.length})
          </button>
          {showIssues && <ul>{issues.map((x, i) => <li key={i}><AlertTriangle size={13} aria-hidden />{x.text}</li>)}</ul>}
        </div>
      )}

      {g.enabled && (fresh.length === 0
        ? <p className="sk-care-empty"><Sparkles size={15} aria-hidden />{g.last_run_at ? `No ideas waiting. Next research ${when(g.next_run_at)}.` : "Saker is doing its first research. Ideas show up here, and you'll get a notification."}</p>
        : <ul className="sk-ideas">{fresh.map(i => <IdeaCard key={i.id} idea={i} busy={busy} act={act} />)}</ul>)}

      {done.length > 0 && (
        <div className="sk-care-done">
          <button type="button" className="sk-care-toggle" aria-expanded={showDone} onClick={() => setShowDone(!showDone)}>
            {showDone ? "Hide" : "Show"} earlier ideas and results ({done.length})
          </button>
          {showDone && (
            <ul>{done.map(i => (
              <li key={i.id}>
                <span className={`sk-idea-status is-${i.status}`}>{notNowReason(i) ?? { approved: "Approved", auto: "Done automatically", dismissed: "Not now", later: "Maybe later", new: "", undone: "Undone", rolled_back: "Undone automatically" }[i.status]}</span>
                {i.job_id ? <a href={`#/run/${i.job_id}`}>{i.title}</a> : <span>{i.title}</span>}
                <CareDoneLine idea={i} act={act} busy={busy} />
                {i.result?.verdict && (
                  <span className="sk-idea-result" data-better={(i.result.changes ?? []).length > 0 && (i.result.changes ?? []).every(c => c.better) || undefined}>
                    {i.result.verdict}{(i.result.changes ?? []).length > 0 && ` (${(i.result.changes ?? []).map(c => `${c.what} ${c.before} → ${c.after}`).join(", ")})`}
                  </span>
                )}
                {i.result?.app && (
                  <span className="sk-idea-result" data-better={i.result.app.outcome === "better" || undefined} data-worse={i.result.app.outcome === "worse" || undefined}>
                    Your {i.result.app.app_name}: {i.result.app.verdict.toLowerCase()}{i.result.app.changes.length > 0 && ` (${i.result.app.changes.map(c => `${c.what} ${c.before} → ${c.after}`).join(", ")})`}
                  </span>
                )}
                {(i.status === "dismissed" || i.status === "later") && notNowWritten(i) && <span className="sk-idea-result">{notNowWritten(i)}</span>}
                {i.result?.undo_job_id && <a className="sk-idea-result" href={`#/run/${i.result.undo_job_id}`}>See what was put back</a>}
                {(i.status === "dismissed" || i.status === "later") && (
                  <button type="button" className="fw-btn fw-btn-small" disabled={busy !== null}
                          onClick={() => void act(i.id, async () => { const r = await workApi.approveIdea(i.id); if (r.job_id) location.hash = `#/run/${r.job_id}`; })}>
                    {busy === i.id ? <Loader2 size={14} className="sk-spin" aria-hidden /> : <Check size={14} aria-hidden />}Do it now
                  </button>
                )}
                {(i.status === "approved" || i.status === "auto") && i.job_id && !i.result?.undo_job_id && (
                  <button type="button" className="fw-btn fw-btn-small" disabled={busy !== null} onClick={() => onUndo(i)}>Undo change</button>
                )}
                {(i.status === "approved" || i.status === "auto") && !i.result?.verdict && !i.result?.undo_job_id && i.result?.done?.state !== "failed" && (() => {
                  const app = i.evidence.find(e => e.app !== undefined);
                  if (app && app.app !== undefined && !i.result?.app) return <span className="sk-idea-result">Measured with your {app.app_name} numbers a week after it's done.</span>;
                  return g.assets.length > 0 ? <span className="sk-idea-result">Results are measured at the next check after it's done.</span> : null;
                })()}
              </li>
            ))}</ul>
          )}
        </div>
      )}
    </>
  );
}

function GuardianForm({ guardian, busy, onSave, onCancel }: {
  guardian?: Guardian; busy: string | null; onCancel: () => void;
  onSave: (body: { kind?: Guardian["kind"]; name?: string; about: string; goals: string; assets: { url: string; role?: "mine" | "competitor" }[]; cadence: Guardian["cadence"]; auto_apply: boolean }) => Promise<void>;
}) {
  const [kind, setKind] = useState<Guardian["kind"]>(guardian?.kind ?? "website");
  const [about, setAbout] = useState(guardian?.about ?? "");
  const [goals, setGoals] = useState(guardian?.goals ?? "");
  const [sites, setSites] = useState(guardian ? guardian.assets.filter(a => a.role !== "competitor").map(a => a.url).join("\n") : "");
  const [rivals, setRivals] = useState(guardian ? guardian.assets.filter(a => a.role === "competitor").map(a => a.url).join("\n") : "");
  const [cadence, setCadence] = useState<Guardian["cadence"]>(guardian?.cadence ?? "weekly");
  const [auto, setAuto] = useState(guardian?.auto_apply ?? false);
  const pick = KINDS.find(k => k.id === kind)!;
  const split = (text: string) => text.split(/[\s,]+/).map(x => x.trim()).filter(Boolean);
  const mine = split(sites).map(url => ({ url, role: "mine" as const }));
  const assets = [...mine, ...split(rivals).map(url => ({ url, role: "competitor" as const }))].slice(0, 10);
  const ready = pick.needsSite ? mine.length > 0 : about.trim().length >= 10 || assets.length > 0;
  return (
    <form className="sk-care-form" onSubmit={e => { e.preventDefault(); void onSave({ ...(guardian ? {} : { kind }), about, goals, assets, cadence, auto_apply: auto }); }}>
      {!guardian && (
        <fieldset className="sk-guardian-kinds">
          <legend>What should it look after?</legend>
          {KINDS.map(k => (
            <button key={k.id} type="button" aria-pressed={kind === k.id} onClick={() => setKind(k.id)}>
              <strong>{k.name}</strong><span>{k.line}</span>
            </button>
          ))}
        </fieldset>
      )}
      <label><span>Sites and pages {pick.needsSite ? "" : <small>Optional</small>}</span>
        <textarea rows={2} value={sites} onChange={e => setSites(e.target.value)} placeholder="mybakery.com, mybakery.com/menu (one per line)" />
      </label>
      <label><span>Competitors to watch <small>Optional</small></span>
        <textarea rows={2} value={rivals} onChange={e => setRivals(e.target.value)} placeholder="rivalbakery.com/prices (one per line)" />
        <small className="sk-care-hint">Saker looks at these pages every day and tells you when prices, sections or the page change. Up to 10 sites in total.</small>
      </label>
      <label><span>What is it? {pick.needsSite ? <small>Optional</small> : ""}</span>
        <textarea rows={2} maxLength={4000} value={about} onChange={e => setAbout(e.target.value)}
                  placeholder="e.g. My bakery's site and Instagram @mybakery. We sell to cafes and families in Lahore." />
      </label>
      <label><span>What does better mean to you? <small>Optional</small></span>
        <input maxLength={2000} value={goals} onChange={e => setGoals(e.target.value)} placeholder="More online orders, faster site, more followers" />
      </label>
      <fieldset className="sk-care-cadence">
        <legend>How often should it research ideas? (Sites are checked every day.)</legend>
        {CADENCES.map(c => <button key={c.id} type="button" aria-pressed={cadence === c.id} onClick={() => setCadence(c.id)}>{c.label}</button>)}
      </fieldset>
      <div className="sk-care-auto">
        <div>
          <strong>Do safe improvements automatically</strong>
          <p>Only changes that can be undone and stay inside this project, like drafts and documents. Anything that publishes, posts, sends or spends always waits for you.</p>
        </div>
        <Switch checked={auto} onChange={setAuto} label="Do safe improvements automatically" />
      </div>
      <div className="sk-care-buttons">
        <button type="button" className="fw-btn fw-btn-quiet" onClick={onCancel}>Cancel</button>
        <button className="fw-btn fw-btn-primary" disabled={busy !== null || !ready}>
          {(busy === "add" || busy?.startsWith("edit-")) && <Loader2 size={14} className="sk-spin" aria-hidden />}{guardian ? "Save" : `Start ${pick.name}`}
        </button>
      </div>
    </form>
  );
}

function IdeaCard({ idea, busy, act }: { idea: CareIdea; busy: string | null; act: (key: string, work: () => Promise<unknown>) => Promise<void> }) {
  const [open, setOpen] = useState(false);
  const [changing, setChanging] = useState(false);
  const [note, setNote] = useState("");
  const [draft, setDraft] = useState(idea.example ?? "");
  const [reading, setReading] = useState<number | null>(null);
  const emptyDraft = changing && !!idea.example && !draft.trim();
  const approve = () => act(idea.id, async () => {
    const r = await workApi.approveIdea(idea.id, changing ? note.trim() : "", changing ? editedExample(idea.example ?? "", draft) : undefined);
    if (r.job_id) location.hash = `#/run/${r.job_id}`;
  });
  return (
    <li className="sk-idea">
      <div className="sk-idea-top">
        <span className={`sk-idea-impact is-${idea.impact}`}>{idea.impact === "high" ? "Big win" : idea.impact === "medium" ? "Worth doing" : "Small win"}</span>
        {idea.effort === "small" && <span className="sk-idea-tag">Quick</span>}
        {!idea.safe && <span className="sk-idea-tag">Needs your OK to publish or send</span>}
      </div>
      <h3>{idea.title}</h3>
      <p className="sk-idea-why">{idea.why}</p>
      {idea.status === "new" && idea.note && <p className="sk-idea-note" role="note">{idea.note}</p>}
      {idea.example && !changing && (
        <>
          <button type="button" className="sk-care-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide example" : "See the example"}</button>
          {open && <div className="sk-idea-example"><Markdown text={idea.example} /></div>}
        </>
      )}
      {idea.evidence.length > 0 && (
        <>
          <ul className="sk-idea-sources" aria-label="Why it works">{idea.evidence.map((e, n) => (e.app !== undefined
            ? <li key={`app-${e.app}-${e.title}`}>{e.excerpt
                ? <button type="button" className="sk-idea-app-source" aria-expanded={reading === n} onClick={() => setReading(reading === n ? null : n)}
                          title={`What Saker read in your ${e.app_name}`}>
                    <BrandIcon brand={connectorApp(e.app)?.brand ?? ""} size={12} />Your {e.app_name}: {e.title}</button>
                : <span className="sk-idea-app-source" title={`Read from your ${e.app_name} in this check`}>
                    <BrandIcon brand={connectorApp(e.app)?.brand ?? ""} size={12} />Your {e.app_name}: {e.title}</span>}</li>
            : <li key={e.url}><a href={e.url} target="_blank" rel="noreferrer noopener">{e.title}<ExternalLink size={12} aria-hidden /></a></li>
          ))}</ul>
          {reading !== null && idea.evidence[reading]?.app !== undefined && (
            <blockquote className="sk-idea-reading" aria-label={`What Saker read in your ${(idea.evidence[reading] as { app_name: string }).app_name}`}>
              {(idea.evidence[reading] as { excerpt?: string }).excerpt}
            </blockquote>
          )}
        </>
      )}
      {changing && <CareChange id={idea.id} example={idea.example ?? ""} draft={draft} onDraft={setDraft} note={note} onNote={setNote} />}
      <div className="sk-idea-buttons">
        <button type="button" className="fw-btn fw-btn-primary fw-btn-small" disabled={busy !== null || emptyDraft} onClick={() => void approve()}
                title={emptyDraft ? "Write the version Saker should use, or undo your edits" : undefined}>
          {busy === idea.id ? <Loader2 size={14} className="sk-spin" aria-hidden /> : <Check size={14} aria-hidden />}{changing ? "Do it with my changes" : "Do it"}
        </button>
        {changing
          ? <button type="button" className="fw-btn fw-btn-quiet fw-btn-small" onClick={() => { setChanging(false); setDraft(idea.example ?? ""); setNote(""); }}>Cancel</button>
          : <button type="button" className="fw-btn fw-btn-quiet fw-btn-small" aria-label={`Change it: ${idea.title}`} onClick={() => setChanging(true)}><Pencil size={14} aria-hidden />Change it</button>}
        <CareNotNow title={idea.title} busy={busy === `no-${idea.id}`} disabled={busy !== null}
                    onPick={why => void act(`no-${idea.id}`, () => workApi.dismissIdea(idea.id, note.trim(), why))} />
      </div>
    </li>
  );
}

function host(url: string) { return url.replace(/^https?:\/\//, "").replace(/\/$/, ""); }
