import { useEffect, useRef, useState } from "react";
import { BRAND } from "./brand";
import Composer, { type Attachment } from "./Composer";
import { useUsage } from "./UsageMeter";
import { statusLabel, tone, when, workApi, type Decision, type Job, type Project, type WorkMode } from "./api";
import { go } from "./WorkApp";

const STARTERS = [
  "Research the three best CRM tools for a 10-person sales team and write a comparison report",
  "Turn my notes in Files into a one-page project brief",
  "Find hotels in Lahore for two nights next week under $120 and shortlist three",
  "Draft a slide deck that explains our onboarding process",
];

export default function Home({ project, mode, onStarted, plan }: { project: Project; mode: WorkMode; onStarted: () => void; plan: string | null }) {
  const [goal, setGoal] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [jobs, setJobs] = useState<Job[] | null>(null);
  const [decisions, setDecisions] = useState<Decision[]>([]);
  const input = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    let live = true;
    workApi.jobs().then(j => live && setJobs(j)).catch(() => live && setJobs([]));
    workApi.decisions().then(d => live && setDecisions(d)).catch(() => undefined);
    input.current?.focus();
    return () => { live = false; };
  }, []);

  async function start(attachments: Attachment[] = [], model = "auto") {
    let text = goal.trim();
    if (!text || busy) return;
    const fromFiles = attachments.filter(a => a.kind === "project").map(a => a.name);
    if (fromFiles.length) text += `\n\nUse these files from Files: ${fromFiles.join(", ")}.`;
    const docs = attachments.flatMap(a => a.docId ? [a.docId] : []);
    setBusy(true); setError(null);
    try {
      const job = await workApi.create(project.id, text, mode, docs, model);
      await workApi.run(job.id).catch(() => undefined); // the run page shows any start problem
      onStarted();
      go(`/run/${job.id}`);
    } catch (e) {
      const message = e instanceof Error ? e.message : "";
      setError(/verified tasks|support/i.test(message) ? message : /paid plan/i.test(message)
        ? "Running tasks needs a paid plan. Open Plan and billing to upgrade, then start this task again."
        : message || "Saker could not create this task.");
      setBusy(false);
    }
  }

  const usage = useUsage(jobs?.length);
  const running = (jobs ?? []).filter(j => ["running", "queued", "pending", "paused"].includes(j.status)).slice(0, 4);
  const proven = (jobs ?? []).filter(j => j.status === "completed").slice(0, 4);

  return (
    <div className="fw-home">
      <section className="fw-ask">
        <h1>What should Saker get done?</h1>
        {plan === "free" && (
          <div className="fw-upgrade" role="note">
            <p><strong>You're on the free plan.</strong> Upgrade to let {BRAND.ai} run tasks, routines and Cowork sessions.</p>
            <a className="fw-btn fw-btn-primary" href="#/settings/billing">See plans</a>
          </div>
        )}
        <Composer project={project} value={goal} onChange={setGoal} onSubmit={(a, m) => void start(a, m)} busy={busy}
                  submitLabel={mode === "together" ? "Plan it with me" : "Start task"} usage={usage} plan={plan} inputRef={input} />
        {error && <p className="fw-banner fw-banner-error" role="alert">{error}</p>}
        <div className="fw-starters" aria-label="Example tasks">
          {STARTERS.map(item => (
            <button key={item} type="button" onClick={() => { setGoal(item); input.current?.focus(); }}>{item}</button>
          ))}
        </div>
      </section>

      <div className="fw-home-grid">
        <section className="fw-panel" aria-labelledby="needs-you">
          <h2 id="needs-you">Needs you</h2>
          {decisions.length === 0
            ? <p className="fw-empty">Nothing is waiting on you. Saker will ask here before any step that needs your decision.</p>
            : <ul className="fw-list">{decisions.slice(0, 5).map(d => (
                <li key={d.decision.id}>
                  <a href={`#/run/${d.job_id}`}>
                    <span className="fw-dot" data-tone="needs" />
                    <span className="fw-list-main"><strong>{d.step_title}</strong><span>{d.job_title}</span></span>
                    <span className="fw-list-meta">{when(d.decision.requested_at)}</span>
                  </a>
                </li>))}
              </ul>}
        </section>
        <section className="fw-panel" aria-labelledby="in-flight">
          <h2 id="in-flight">In progress</h2>
          {jobs === null ? <p className="fw-empty">Loading…</p> : running.length === 0
            ? <p className="fw-empty">No tasks are running. Start one above.</p>
            : <JobList jobs={running} />}
        </section>
        <section className="fw-panel" aria-labelledby="recently-proven">
          <h2 id="recently-proven">Recently proven</h2>
          {jobs !== null && proven.length === 0
            ? <p className="fw-empty">Finished tasks appear here once their proof passes verification.</p>
            : <JobList jobs={proven} />}
        </section>
      </div>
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
              <span>{statusLabel(job.status)}{job.mode === "together" ? ", working with you" : ""}</span>
            </span>
            <span className="fw-list-meta">{when(job.updated_at || job.created_at)}</span>
          </a>
        </li>
      ))}
    </ul>
  );
}
