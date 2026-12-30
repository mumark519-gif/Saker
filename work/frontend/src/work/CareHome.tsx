import { useEffect, useState } from "react";
import { Activity, AlertTriangle, CalendarClock, Check, ExternalLink, HeartPulse, Loader2, Pencil, RefreshCw, Sparkles, Undo2, Wrench } from "lucide-react";
import { when, workApi, type CareIdea, type Guardian } from "./api";
import { CareDoneLine } from "./CareDone";
import CareRunNote from "./CareRunNote";
import Markdown from "./Markdown";
import CareNotNow from "./CareNotNow";
import CareChange, { editedExample } from "./CareChange";
import { renewalParts, type Renewals } from "./careRenewals";

type Uptime = { url: string; label?: string; up?: boolean; ms?: number | null; pinged_at?: string | null; down_since?: string | null; why?: string | null; todo?: string | null; renewals?: Renewals;
  /** Saker's task bringing a down site back, if one was started. */
  fix?: { job_id: string; state: "working" | "done" | "failed" | "stopped"; started_at?: string | null } | null };
type Overview = {
  guardians: (Guardian & { project_name: string; uptime: Uptime[] })[];
  waiting: (CareIdea & { project_name: string })[];
  done: (CareIdea & { project_name: string })[];
  summary: { guardians: number; sites: number; down: number; waiting: number; renewals_due?: number };
};

const IMPACT_LABEL: Record<CareIdea["impact"], string> = { high: "Big impact", medium: "Good impact", low: "Small win" };

// Saker Care: everything Saker looks after for you after the work is done, in one place. Sites checked every hour,
// ideas waiting for your OK (with why, evidence and an example), and what changed after ideas were applied.
export default function CareHome() {
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [openIdea, setOpenIdea] = useState<string | null>(null);

  const load = () => workApi.careOverview().then(d => setData(d as Overview)).catch(e => setError(e instanceof Error ? e.message : "Couldn't load Care."));
  useEffect(() => { void load(); }, []);

  async function act(key: string, fn: () => Promise<unknown>) {
    setBusy(key); setError(null);
    try { await fn(); await load(); } catch (e) { setError(e instanceof Error ? e.message : "That didn't work."); }
    finally { setBusy(null); }
  }

  if (!data) return <div className="fw-page sk-care-home"><p className="fw-empty">{error ?? "Loading…"}</p></div>;
  const { summary } = data;

  return (
    <div className="fw-page sk-care-home">
      <header className="sk-lib-head">
        <div>
          <h1>Saker Care</h1>
          <p className="fw-muted">Saker keeps looking after your sites, pages and projects after the work is done.</p>
        </div>
        <a className="fw-btn fw-btn-primary" href="#/projects"><HeartPulse size={15} aria-hidden />Add care to a project</a>
      </header>
      {error && <p className="fw-banner fw-banner-error" role="alert">{error}</p>}

      {summary.guardians === 0 ? (
        <section className="sk-care-empty">
          <HeartPulse size={30} aria-hidden />
          <h2>Nothing to look after yet</h2>
          <p>Open a project and add care: give Saker your website, shop or social pages. It checks them on the schedule you pick, tells you
            the moment something breaks, researches what works for businesses like yours and brings you ideas with examples.
            Nothing changes without your OK.</p>
          <a className="fw-btn fw-btn-primary" href="#/projects">Choose a project</a>
        </section>
      ) : (
        <>
          <ul className="sk-care-stats" aria-label="At a glance">
            <li data-tone={summary.down ? "bad" : "good"}><strong>{summary.down ? `${summary.down} down` : "All up"}</strong><span>{summary.sites} site{summary.sites === 1 ? "" : "s"} checked every hour{summary.renewals_due ? ` · ${summary.renewals_due} renewal${summary.renewals_due === 1 ? "" : "s"} due` : ""}</span></li>
            <li data-tone={summary.waiting ? "needs" : undefined}><strong>{summary.waiting}</strong><span>idea{summary.waiting === 1 ? "" : "s"} waiting for your OK</span></li>
            <li><strong>{summary.guardians}</strong><span>{summary.guardians === 1 ? "Care plan" : "Care plans"} running</span></li>
          </ul>

          {data.waiting.length > 0 && (
            <section className="sk-care-sec" aria-labelledby="care-waiting">
              <h2 id="care-waiting">Waiting for your OK</h2>
              <ul className="sk-care-ideas">
                {data.waiting.map(idea => (
                  <WaitingIdea key={idea.id} idea={idea} expanded={openIdea === idea.id} busy={busy} act={act}
                               onToggle={() => setOpenIdea(openIdea === idea.id ? null : idea.id)} />
                ))}
              </ul>
            </section>
          )}

          <section className="sk-care-sec" aria-labelledby="care-watch">
            <h2 id="care-watch">Looking after</h2>
            <ul className="sk-care-guardians">
              {data.guardians.map(g => (
                <li key={g.id} className="sk-care-guardian" data-paused={!g.enabled || undefined}>
                  <div className="sk-care-guardian-head">
                    <strong>{g.name}</strong>
                    <small>{g.project_name}{!g.enabled ? " · paused" : g.last_check_at ? ` · full check ${when(g.last_check_at)}` : ""}</small>
                  </div>
                  {g.uptime.length > 0 ? (
                    <ul className="sk-care-sites">
                      {g.uptime.map(u => (
                        <li key={u.url}>
                          <span className="sk-care-dot" data-up={u.up === false ? "no" : u.up ? "yes" : undefined} aria-label={u.up === false ? "Down" : u.up ? "Up" : "Not checked yet"} />
                          <a href={u.url} target="_blank" rel="noreferrer">{u.label || u.url.replace(/^https?:\/\//, "")}</a>
                          <small>{u.up === false ? `down since ${when(u.down_since || u.pinged_at || "")}` : u.ms ? `${u.ms} ms` : "checking soon"}</small>
                          {u.up === false && u.why && (
                            <p className="sk-care-down" role="status">
                              <span>{u.why[0].toUpperCase() + u.why.slice(1)}.</span>
                              {u.todo && <span><strong>What to do:</strong> {u.todo}</span>}
                              <FixLine fix={u.fix} busy={busy === `fix-${g.id}-${u.url}`} disabled={busy !== null || !g.enabled}
                                       onFix={() => void act(`fix-${g.id}-${u.url}`, async () => {
                                         const r = await workApi.fixSite(g.id, u.url);
                                         window.location.hash = `#/run/${r.job_id}`;
                                       })} />
                            </p>
                          )}
                          {renewalParts(u.renewals).length > 0 && (
                            <p className="sk-care-renew">
                              {renewalParts(u.renewals).map(p => (
                                <span key={p.key} data-warn={p.warn || undefined} role={p.warn ? "status" : undefined}>
                                  {p.warn ? <AlertTriangle size={13} aria-hidden /> : <CalendarClock size={13} aria-hidden />}{p.text}
                                </span>
                              ))}
                            </p>
                          )}
                        </li>
                      ))}
                    </ul>
                  ) : <p className="fw-muted sk-care-about">{g.about || "Researches ideas for this project."}</p>}
                  <CareRunNote run={g.last_run} />
                  <div className="sk-care-guardian-actions">
                    {g.uptime.length > 0 && (
                      <button type="button" className="fw-btn fw-btn-quiet fw-btn-small" disabled={busy !== null || !g.enabled}
                              onClick={() => void act(`check-${g.id}`, () => workApi.checkGuardian(g.id))}>
                        {busy === `check-${g.id}` ? <Loader2 size={14} className="sk-spin" /> : <RefreshCw size={14} aria-hidden />}Check now
                      </button>
                    )}
                    {g.ideas_waiting > 0 && <span className="sk-care-pill">{g.ideas_waiting} new idea{g.ideas_waiting === 1 ? "" : "s"}</span>}
                    <a className="fw-btn fw-btn-quiet fw-btn-small" href="#/projects" onClick={() => { try { sessionStorage.setItem("saker_project_view", g.project_id); } catch { /* fine */ } }}>Open</a>
                  </div>
                </li>
              ))}
            </ul>
          </section>

          {data.done.length > 0 && (
            <section className="sk-care-sec" aria-labelledby="care-done">
              <h2 id="care-done">What Saker did</h2>
              <ul className="sk-care-done">
                {data.done.map(idea => (
                  <li key={idea.id}>
                    <Activity size={15} aria-hidden />
                    <span>
                      <strong>{idea.title}</strong>
                      <small>{idea.project_name} · {idea.status === "auto" ? "applied automatically" : idea.status === "undone" || idea.status === "rolled_back" ? "undone" : "approved"}
                        {idea.result?.verdict ? ` · ${idea.result.verdict}` : idea.status !== "undone" && idea.status !== "rolled_back" && idea.result?.done?.state !== "failed" ? " · results measured at the next check" : ""}</small>
                      <CareDoneLine idea={idea} act={act} busy={busy} />
                    </span>
                    {idea.job_id && <a href={`#/run/${idea.job_id}`} className="sk-care-link">See the task</a>}
                    {(idea.status === "approved" || idea.status === "auto") && idea.safe && (
                      <button type="button" className="fw-btn fw-btn-quiet fw-btn-small" disabled={busy !== null}
                              onClick={() => void act(`undo-${idea.id}`, () => workApi.undoIdea(idea.id))}><Undo2 size={14} aria-hidden />Undo</button>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </div>
  );
}

// One idea waiting for your OK. "Change it" lets you edit the exact draft Saker will use before saying yes.
function WaitingIdea({ idea, expanded, onToggle, busy, act }: {
  idea: Overview["waiting"][number]; expanded: boolean; onToggle: () => void; busy: string | null;
  act: (key: string, fn: () => Promise<unknown>) => Promise<void>;
}) {
  const [changing, setChanging] = useState(false);
  const [draft, setDraft] = useState(idea.example ?? "");
  const [note, setNote] = useState("");
  const emptyDraft = changing && !!idea.example && !draft.trim();
  return (
    <li className="sk-care-idea">
      <button type="button" className="sk-care-idea-top" aria-expanded={expanded || changing} onClick={onToggle}>
        <Sparkles size={16} aria-hidden />
        <span><strong>{idea.title}</strong><small>{idea.project_name} · {IMPACT_LABEL[idea.impact]}{idea.effort ? ` · ${idea.effort}` : ""}{idea.safe ? " · safe to undo" : ""}</small></span>
      </button>
      {(expanded || changing) && (
        <div className="sk-care-idea-body">
          {idea.why && <p><b>Why:</b> {idea.why}</p>}
          {idea.note && <p className="sk-idea-note" role="note">{idea.note}</p>}
          {idea.example && !changing && <div className="sk-idea-example"><b>Example</b><Markdown text={idea.example} /></div>}
          {changing && <CareChange id={idea.id} example={idea.example ?? ""} draft={draft} onDraft={setDraft} note={note} onNote={setNote} />}
          {idea.evidence.length > 0 && (
            <p className="sk-care-evidence"><b>Evidence:</b> {idea.evidence.slice(0, 4).map(e => (e.app !== undefined
              ? <span key={`app-${e.app}-${e.title}`} className="sk-care-app-source">Your {e.app_name}: {e.title}</span>
              : <a key={e.url} href={e.url} target="_blank" rel="noreferrer">{e.title || new URL(e.url).hostname}<ExternalLink size={11} aria-hidden /></a>
            ))}</p>
          )}
        </div>
      )}
      <div className="sk-care-idea-actions">
        <button type="button" className="fw-btn fw-btn-primary fw-btn-small" disabled={busy !== null || emptyDraft}
                title={emptyDraft ? "Write the version Saker should use, or undo your edits" : undefined}
                onClick={() => void act(`ok-${idea.id}`, () => workApi.approveIdea(idea.id, changing ? note.trim() : "",
                                                                                 changing ? editedExample(idea.example ?? "", draft) : undefined))}>
          {busy === `ok-${idea.id}` ? <Loader2 size={14} className="sk-spin" /> : <Check size={14} aria-hidden />}{changing ? "Do it with my changes" : "Do it"}
        </button>
        {changing
          ? <button type="button" className="fw-btn fw-btn-quiet fw-btn-small" onClick={() => { setChanging(false); setDraft(idea.example ?? ""); setNote(""); }}>Cancel</button>
          : <button type="button" className="fw-btn fw-btn-quiet fw-btn-small" aria-label={`Change it: ${idea.title}`} onClick={() => setChanging(true)}>
              <Pencil size={14} aria-hidden />Change it</button>}
        {!changing && <CareNotNow title={idea.title} busy={busy === `no-${idea.id}`} disabled={busy !== null}
                                  onPick={why => void act(`no-${idea.id}`, () => workApi.dismissIdea(idea.id, undefined, why))} />}
      </div>
    </li>
  );
}

// Under a down site: one tap starts a task that finds the cause and fixes it with you (it asks before changing
// anything live); while it runs, a link to follow it; if it ended and the site is still down, what it found and a retry.
function FixLine({ fix, busy, disabled, onFix }: {
  fix?: Uptime["fix"]; busy: boolean; disabled: boolean; onFix: () => void;
}) {
  if (fix?.state === "working") {
    return (
      <span className="sk-care-fix" data-state="working">
        <Loader2 size={13} className="sk-spin" aria-hidden />Saker is fixing it{fix.started_at ? ` · started ${when(fix.started_at)}` : ""}
        <a href={`#/run/${fix.job_id}`}>Follow along</a>
      </span>
    );
  }
  const ended = !!fix;
  return (
    <span className="sk-care-fix">
      {ended && (
        <span className="sk-care-fix-note">
          {fix.state === "stopped" ? "You stopped Saker's fix." : "Saker's fix ended but the site is still down."}{" "}
          <a href={`#/run/${fix.job_id}`}>{fix.state === "stopped" ? "Open the task" : "See what it found"}</a>
        </span>
      )}
      <button type="button" className="fw-btn fw-btn-primary fw-btn-small" disabled={disabled} onClick={onFix}
              aria-label={ended ? "Ask Saker to try fixing the site again" : "Fix it with Saker: find the cause and fix it, asking before any live change"}>
        {busy ? <Loader2 size={14} className="sk-spin" aria-hidden /> : <Wrench size={14} aria-hidden />}
        {ended ? "Try again" : "Fix it with Saker"}
      </button>
      {!ended && <small>Finds the cause and fixes it with you. Nothing live changes without your OK.</small>}
    </span>
  );
}
