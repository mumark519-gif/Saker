import { inStoreApp } from "../lib/storeApp";
import { useEffect, useMemo, useRef, useState } from "react";
import { EyeOff } from "lucide-react";
import { askToNotify } from "./systemNotify";
import { takeTask } from "../lib/arrival";
import { BRAND } from "./brand";
import Composer, { type Attachment, type SendExtras } from "./Composer";
import { useUsage } from "./UsageMeter";
import { statusLabel, tone, when, workApi, type Decision, type Job, type Project, type WorkMode } from "./api";
import { go } from "./WorkApp";
import { SakerGlyph, SakerMark } from "../components/SakerMark";
import YouMessage from "./YouMessage";
import { draftKey, useDraft } from "./drafts";
import { displayName, greeting } from "./greeting";
import { RecentArtifacts } from "./Artifacts";

const STARTERS = [
  { label: "Research", text: "Research the three best CRM tools for a 10-person sales team and write a comparison with sources" },
  { label: "Write", text: "Write a friendly follow-up email to a client who hasn't replied in two weeks" },
  { label: "Plan", text: "Plan a two-day trip to Lahore next week under $120 a night and shortlist three hotels" },
  { label: "Summarize", text: "Turn my notes in Files into a one-page project brief" },
];

export default function Home({ project, mode, onMode, onStarted, plan, username, name }: {
  project: Project; mode: WorkMode; onMode: (m: WorkMode) => void; onStarted: () => void; plan: string | null; username: string | null; name?: string | null;
}) {
  // Like Claude's incognito chats: not in your history, not used for memory, and deleted after a day.
  const [incognito, setIncognito] = useState(false);
  // What you were writing stays here after a reload or a visit elsewhere (never in a private chat).
  const [arrived] = useState(() => takeTask());
  const [goal, setGoal] = useDraft(draftKey(), !incognito, arrived ?? undefined);
  const [busy, setBusy] = useState(false);
  const [sending, setSending] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [jobs, setJobs] = useState<Job[] | null>(null);
  const [decisions, setDecisions] = useState<Decision[]>([]);
  const input = useRef<HTMLTextAreaElement>(null);
  // Picked once per visit so the line doesn't change while you type.
  const hello = useMemo(() => greeting(displayName(username, name)), [username, name]);

  useEffect(() => {
    let live = true;
    workApi.jobs().then(j => live && setJobs(j)).catch(() => live && setJobs([]));
    workApi.decisions().then(d => live && setDecisions(Array.isArray(d) ? d : [])).catch(() => undefined);
    input.current?.focus();
    return () => { live = false; };
  }, []);

  async function start(attachments: Attachment[] = [], model = "auto:medium", extras: SendExtras = { style: "normal", research: false }) {
    let text = goal.trim();
    if (!text || busy) return;
    askToNotify();
    const fromFiles = attachments.filter(a => a.kind === "project").map(a => a.name);
    if (fromFiles.length) text += `\n\nUse these files from Files: ${fromFiles.join(", ")}.`;
    const docs = attachments.flatMap(a => a.docId ? [a.docId] : []);
    setBusy(true); setError(null); setSending(text);
    try {
      const job = await workApi.create(project.id, text, mode, docs, model, "agent", { ...extras, incognito });
      setGoal("");
      onStarted();
      go(`/run/${job.id}`);
    } catch (e) {
      const message = e instanceof Error ? e.message : "";
      setError(message || "Saker could not start this task.");
      setBusy(false); setSending(null);
      return false; // your text and files stay in the box
    }
  }

  const usage = useUsage(jobs?.length);
  const waiting = decisions[0];

  // The moment you press Start, the conversation is there: your message and Saker thinking.
  if (sending) return (
    <div className="sk-run">
      <header className="sk-run-head">
        <h1>{sending.split("\n")[0].slice(0, 160)}</h1>
      </header>
      <div className="sk-thread">
        <YouMessage text={sending} />
        <div className="sk-thinking"><SakerGlyph size={16} className="sk-thinking-mark" /><span>Thinking…</span></div>
      </div>
    </div>
  );

  return (
    <div className="sk-home">
      <section className="sk-hero">
        <button type="button" className="sk-incognito" aria-pressed={incognito} onClick={() => setIncognito(v => !v)}
                title={incognito ? "Back to a normal chat" : "Private chat: not saved to your history or memory"}>
          <EyeOff size={16} aria-hidden /><span>{incognito ? "Private chat on" : "Private chat"}</span>
        </button>
        {incognito ? (
          <div className="sk-greeting sk-greeting-private">
            <EyeOff size={30} aria-hidden />
            <span>You're in a private chat</span>
            <p>It won't show in your history or be used for memory, and it's deleted after a day.</p>
          </div>
        ) : (
          <h1 className="sk-greeting">
            <SakerMark size={34} className="sk-greeting-mark" />
            <span>{hello}</span>
          </h1>
        )}
        {usage?.blocked && (
          <div className="fw-upgrade" role="note">
            <p><strong>{usage.message}</strong> {inStoreApp() ? "Come back then." : "Upgrade for more, or come back then."}</p>
            {!inStoreApp() && <a className="fw-btn fw-btn-primary" href="#/settings/billing">See plans</a>}
          </div>
        )}
        {waiting && (
          <a className="sk-waiting" href={`#/run/${waiting.job_id}`}>
            <span className="fw-dot" data-tone="needs" />
            <span><strong>Saker needs your OK</strong> on “{waiting.step_title}”{decisions.length > 1 ? ` and ${decisions.length - 1} more` : ""}</span>
          </a>
        )}
        <Composer project={project} value={goal} onChange={setGoal} onSubmit={(a, m, x) => start(a, m, x)} busy={busy}
                  submitLabel="Start" usage={usage} plan={plan} inputRef={input} mode={mode} onMode={onMode}
                  placeholder="What should Saker do?" />
        {error && <p className="fw-banner fw-banner-error" role="alert">{error}</p>}
        <div className="sk-starters" aria-label="Ideas to start with">
          {STARTERS.map(item => (
            <button key={item.label} type="button" title={item.text} onClick={() => { setGoal(item.text); input.current?.focus(); }}>{item.label}</button>
          ))}
        </div>
      </section>
      {!incognito && <RecentArtifacts />}
    </div>
  );
}

export function JobList({ jobs }: { jobs: Job[] }) {
  return (
    <ul className="fw-list">
      {jobs.map(job => (
        <li key={job.id}>
          <a href={`#/run/${job.id}`}>
            <span className="fw-dot" data-tone={tone(job.status)} />
            <span className="fw-list-main">
              <strong>{job.title || job.goal}</strong>
              <span>{statusLabel(job.status)}{job.mode === "together" ? ", asking before each step" : ""}</span>
            </span>
            <span className="fw-list-meta">{when(job.updated_at || job.created_at)}</span>
          </a>
        </li>
      ))}
    </ul>
  );
}
