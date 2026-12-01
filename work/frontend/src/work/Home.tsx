import { useEffect, useRef, useState } from "react";
import { BRAND } from "./brand";
import UsageMeter, { useUsage } from "./UsageMeter";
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

  async function start(event?: React.FormEvent) {
    event?.preventDefault();
    const text = goal.trim();
    if (!text || busy) return;
    setBusy(true); setError(null);
    try {
      const job = await workApi.create(project.id, text, mode);
      await workApi.run(job.id).catch(() => undefined); // the run page shows any start problem
      onStarted();
      go(`/run/${job.id}`);
    } catch (e) {
      const message = e instanceof Error ? e.message : "";
      setError(/verified tasks|support/i.test(message) ? message : /paid plan/i.test(message)
        ? "Running tasks needs a paid plan. Open Plan to upgrade, then start this task again."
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
        <p className="fw-ask-mode">
          <strong>{BRAND.modes[mode].label}.</strong> {BRAND.modes[mode].explain}
        </p>
        {plan === "free" && (
          <div className="fw-upgrade" role="note">
            <p><strong>You're on the free plan.</strong> Upgrade to Pro to let {BRAND.ai} run tasks, routines and Cowork sessions.</p>
            <a className="fw-btn fw-btn-primary" href="#/plan">See plans</a>
          </div>
        )}
        <form className="fw-composer" onSubmit={start}>
          <label htmlFor="fw-goal" className="fw-sr">Describe the task</label>
          <textarea id="fw-goal" ref={input} value={goal} rows={3} maxLength={20000}
                    placeholder="Describe the outcome you want. Saker will plan it, do it, and prove it's done."
                    onChange={e => setGoal(e.target.value)}
                    onKeyDown={e => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) void start(); }} />
          <div className="fw-composer-bar">
            <span className="fw-hint">Ctrl + Enter to start</span>
            <button type="submit" className="fw-btn fw-btn-primary" disabled={!goal.trim() || busy}>
              {busy ? "Starting…" : mode === "together" ? "Plan it with me" : "Start task"}
            </button>
          </div>
        </form>
        {error && <p className="fw-banner fw-banner-error" role="alert">{error}</p>}
        {plan !== "free" && <UsageMeter usage={usage} />}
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
