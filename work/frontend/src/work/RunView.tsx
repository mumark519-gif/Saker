import { useCallback, useEffect, useRef, useState } from "react";
import { useConfirm } from "./useConfirm";
import { workRequest } from "../lib/api";
import { BRAND } from "./brand";
import { TERMINAL, statusLabel, tone, when, workApi, type Approval, type Brief, type Job, type Proof, type Step, type WorkMode } from "./api";
import ProofReceipt from "./ProofReceipt";

const KIND_LABEL: Record<string, string> = {
  context: "Gather context", reasoning: "Think it through", tool: "Use a tool", action: "Take an action",
  artifact: "Create a deliverable", verification: "Check the work", synthesis: "Write the result", agent: "Specialist review",
};
const CAPABILITY_LABEL: Record<string, string> = {
  web_search: "Search the web", research: "Research sources", document_search: "Read your documents",
  python: "Run a calculation", browser: "Use a website", files: "Read project files", terminal: "Run a command",
  git: "Check project history", github: "Use GitHub", "booking.search": "Search bookings", "booking.confirm": "Confirm a booking",
  "gmail.search": "Read your email", "gmail.send": "Send an email", "calendar.list": "Check your calendar",
  "calendar.create": "Create a calendar event", "drive.search": "Search your Drive",
};

type Registrar = (value: { mode: WorkMode; set: (m: WorkMode) => void; busy: boolean } | null) => void;

export default function RunView({ jobId, registerMode, onChange }: { jobId: string; registerMode: Registrar; onChange: () => void }) {
  const { confirm, element: confirmDialog } = useConfirm();
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [proof, setProof] = useState<Proof | null>(null);
  const live = useRef(true);

  const load = useCallback(async () => {
    try {
      const next = await workApi.job(jobId);
      if (live.current) { setJob(next); setError(null); }
      return next;
    } catch (e) {
      if (live.current) setError(e instanceof Error ? e.message : "Could not load this run.");
      return null;
    }
  }, [jobId]);

  useEffect(() => {
    live.current = true;
    let timer = 0;
    const tick = async () => {
      const next = await load();
      if (live.current && (!next || !TERMINAL.has(next.status))) timer = window.setTimeout(tick, 2000);
    };
    void tick();
    return () => { live.current = false; window.clearTimeout(timer); };
  }, [load]);

  useEffect(() => {
    if (job?.proof_available && !proof) workApi.proof(job.id).then(setProof).catch(() => undefined);
  }, [job?.proof_available, job?.id, proof]);

  const act = useCallback(async (label: string, action: () => Promise<unknown>) => {
    setBusy(true); setNotice(null);
    try { await action(); await load(); onChange(); }
    catch (e) { setNotice(`${label} failed: ${e instanceof Error ? e.message : "unknown error"}`); }
    finally { setBusy(false); }
  }, [load, onChange]);

  const setMode = useCallback((mode: WorkMode) => {
    if (!job) return;
    void act("Switching mode", async () => {
      const result = await workApi.setMode(job.id, mode);
      setJob(result.job);
      setNotice(mode === "together"
        ? "You're working together now. Saker will show each step before it runs."
        : result.change.resume ? "Saker took it from here and is continuing on its own." : "Saker will finish the rest on its own.");
    });
  }, [job, act]);

  useEffect(() => {
    if (job && !TERMINAL.has(job.status)) registerMode({ mode: job.mode, set: setMode, busy });
    else registerMode(null);
  }, [job?.mode, job?.status, setMode, busy, registerMode]);
  useEffect(() => () => registerMode(null), [registerMode]);

  if (error && !job) return <div className="fw-page"><p className="fw-banner fw-banner-error">{error}</p><a href="#/runs">Back to runs</a></div>;
  if (!job) return <div className="fw-loading">Loading run…</div>;

  const steps = [...(job.steps ?? [])].sort((a, b) => a.position - b.position);
  const pending = (job.approvals ?? []).find(a => a.status === "pending" && a.step_id === job.current_step_id);
  const done = steps.filter(s => s.status === "completed").length;
  const canPause = ["running", "queued", "pending"].includes(job.status) && !TERMINAL.has(job.status);
  // A run past its time limit can't resume; offer a fresh run of the same task instead.
  const outOfTime = /max_runtime_seconds/.test(job.error || "");
  const canResume = ["paused", "blocked", "failed"].includes(job.status) && !outOfTime;
  const canRunAgain = ["paused", "blocked", "failed", "cancelled"].includes(job.status) && outOfTime;
  const canStart = job.status === "pending" && !job.started_at && !job.worker_active;

  return (
    <div className="fw-run">
      {confirmDialog}
      <header className="fw-run-head">
        <a href="#/runs" className="fw-back">Runs</a>
        <h1>{job.title || job.goal}</h1>
        <div className="fw-run-meta">
          <span className="fw-status" data-tone={tone(job.status)}>{statusLabel(job.status)}</span>
          <span>{BRAND.modes[job.mode].label}</span>
          <span>{done} of {steps.length} steps done</span>
          <span>Started {when(job.started_at || job.created_at)}</span>
        </div>
        <div className="fw-run-actions">
          {canStart && <button className="fw-btn fw-btn-primary" disabled={busy} onClick={() => act("Starting", () => workApi.run(job.id))}>Start</button>}
          {canResume && <button className="fw-btn fw-btn-primary" disabled={busy} onClick={() => act("Resuming", () => workApi.resume(job.id))}>Resume</button>}
          {canRunAgain && <button className="fw-btn fw-btn-primary" disabled={busy} onClick={() => act("Starting again", async () => {
            const fresh = await workApi.create(job.project_id, job.goal, job.mode);
            await workApi.run(fresh.id).catch(() => undefined);
            window.location.hash = `#/run/${fresh.id}`;
          })}>Run again</button>}
          {canPause && !canStart && <button className="fw-btn" disabled={busy} onClick={() => act("Pausing", () => workApi.pause(job.id))}>Pause</button>}
          {!TERMINAL.has(job.status) && <button className="fw-btn fw-btn-quiet" disabled={busy}
            onClick={async () => { if (await confirm("Stop this task?", { body: "Completed steps and their evidence are kept.", confirmLabel: "Stop task", danger: true })) act("Stopping", () => workApi.cancel(job.id)); }}>Stop task</button>}
        </div>
      </header>
      {notice && <p className="fw-banner" role="status">{notice}</p>}
      {job.error && !["completed"].includes(job.status) && <p className="fw-banner fw-banner-error">{outOfTime
        ? "This task ran out of time before it finished. Run it again to start fresh."
        : job.error}</p>}

      <div className="fw-run-grid">
        <section aria-labelledby="plan-title">
          {job.status === "completed" && <ResultCard steps={steps} />}
          <Thinking job={job} steps={steps} />
          <h2 id="plan-title" className="fw-section-title">Plan</h2>
          <ol className="fw-flight">
            {steps.map((step, index) => (
              <StepRow key={step.id} step={step} index={index} current={step.id === job.current_step_id}
                       approval={pending?.step_id === step.id ? pending : undefined} busy={busy} job={job}
                       onApprove={(confirm) => act("Approving", async () => {
                         await workApi.approve(job.id, step.id, pending!.scope_hash, confirm ? pending!.scope_hash : undefined);
                         await workApi.resume(job.id);
                       })}
                       onReject={async () => { if (await confirm("Stop the task here?", { body: "This step won't run.", confirmLabel: "Stop here", danger: true }))
                         act("Stopping", () => workApi.reject(job.id, step.id, pending!.scope_hash)); }} />
            ))}
          </ol>
        </section>

        <aside className="fw-run-side">
          {job.status === "completed" && <OutcomeCard job={job} busy={busy}
            onRespond={(accepted) => act(accepted ? "Accepting" : "Sending", () => workApi.respondToOutcome(job.id, accepted))} />}
          {!TERMINAL.has(job.status) && <Steer job={job} busy={busy} onSteer={text => act("Steering", () => workApi.steer(job.id, text))} />}
          {job.proof_available && proof
            ? <ProofReceipt job={job} proof={proof} steps={steps} />
            : <div className="fw-card fw-proof-pending">
                <h3>Proof</h3>
                <p>{job.status === "needs_attention"
                  ? "Saker finished, but the proof did not pass verification. Treat this result as unconfirmed."
                  : TERMINAL.has(job.status)
                    ? "This run ended without verified proof."
                    : "A receipt appears here when every step has evidence and the result passes an independent check."}</p>
              </div>}
          {job.artifacts.length > 0 && <Deliverables job={job} />}
          <Activity job={job} />
        </aside>
      </div>
    </div>
  );
}

function StepRow({ step, index, current, approval, busy, job, onApprove, onReject }: {
  step: Step; index: number; current: boolean; approval?: Approval; busy: boolean; job: Job;
  onApprove: (confirmed: boolean) => void; onReject: () => void;
}) {
  const [confirmed, setConfirmed] = useState(false);
  const label = (step.capability && CAPABILITY_LABEL[step.capability]) || KIND_LABEL[step.kind] || step.kind;
  const state = step.status === "completed" ? "done" : current ? (approval ? "needs" : "live") : step.status;
  const second = !!approval?.requires_second_confirmation;
  const modeOnly = approval && !step.approval_required && job.mode === "together";
  return (
    <li className="fw-step" data-state={state} aria-current={current ? "step" : undefined}>
      <span className="fw-step-node" aria-hidden>{step.status === "completed" ? "✓" : index + 1}</span>
      <div className="fw-step-body">
        <div className="fw-step-line">
          <strong>{step.title}</strong>
          <span className="fw-step-kind">{label}</span>
        </div>
        <span className="fw-step-status">{stepStatus(step, current)}</span>
        {step.error && step.status !== "completed" && <p className="fw-step-error">{step.error}</p>}
        {approval && (
          <div className="fw-decision" role="group" aria-label="Your decision">
            <p>{modeOnly
              ? "You're working together, so Saker is checking with you before this step."
              : step.risk_level >= 2
                ? "This step acts outside Saker, for example on a website or with your accounts. Saker needs your approval."
                : "Saker needs your approval for this step."}</p>
            <DraftPreview step={step} />
            {second && (
              <label className="fw-check">
                <input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)} />
                I understand this action may not be reversible.
              </label>
            )}
            <div className="fw-decision-actions">
              <button className="fw-btn fw-btn-primary" disabled={busy || (second && !confirmed)} onClick={() => onApprove(second)}>Approve step</button>
              <button className="fw-btn fw-btn-quiet" disabled={busy} onClick={onReject}>Stop here</button>
            </div>
            <p className="fw-decision-foot">To change how this step is done, add guidance with Steer Saker first, then approve.</p>
          </div>
        )}
      </div>
    </li>
  );
}

function stepStatus(step: Step, current: boolean): string {
  if (step.status === "completed") return step.verification?.verified === true ? "Done, evidence checked" : "Done";
  if (step.status === "waiting_approval") return "Waiting for you";
  if (step.status === "running" || (current && step.status === "pending")) return "In progress";
  if (step.status === "failed") return `Failed after ${step.attempts} attempt${step.attempts === 1 ? "" : "s"}`;
  return statusLabel(step.status);
}

function Steer({ job, busy, onSteer }: { job: Job; busy: boolean; onSteer: (text: string) => void }) {
  const [text, setText] = useState("");
  return (
    <form className="fw-card fw-steer" onSubmit={e => { e.preventDefault(); if (text.trim()) { onSteer(text.trim()); setText(""); } }}>
      <h3>Steer Saker</h3>
      <p>Tell Saker what to change. Your note applies to every remaining step.</p>
      {job.guidance.length > 0 && (
        <ul className="fw-guidance">{job.guidance.map((g, i) => <li key={i}>{g.text}<span>{when(g.at)}</span></li>)}</ul>
      )}
      <label htmlFor="fw-steer" className="fw-sr">Guidance</label>
      <textarea id="fw-steer" rows={2} maxLength={2000} value={text} onChange={e => setText(e.target.value)}
                placeholder="For example: use only official sources, keep it under one page" />
      <button className="fw-btn" type="submit" disabled={busy || !text.trim()}>Add guidance</button>
    </form>
  );
}

function Deliverables({ job }: { job: Job }) {
  const download = async (url: string, title: string) => {
    const path = url.replace(/^\/api\/v1/, "");
    const response = await workRequest(path);
    const blob = await response.blob();
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = title;
    link.click();
    URL.revokeObjectURL(link.href);
  };
  return (
    <div className="fw-card">
      <h3>Deliverables</h3>
      <ul className="fw-deliverables">
        {[...job.artifacts].sort((a, b) => Number(!!a.superseded) - Number(!!b.superseded)).map(a => (
          <li key={a.id} data-superseded={a.superseded || undefined}>
            <span><strong>{a.title}</strong><span>{a.superseded ? "Earlier draft, replaced after review" : `${a.kind}${a.version ? `, version ${a.version}` : ""}`}</span></span>
            <button className="fw-btn fw-btn-small" onClick={() => void download(a.url, a.title)}>Download</button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Activity({ job }: { job: Job }) {
  // Internal bookkeeping (checkpoints) is not activity the owner needs to read.
  const events = [...(job.events ?? [])].filter(e => !/CHECKPOINT/.test(e.type)).reverse().slice(0, 10);
  if (!events.length) return null;
  return (
    <div className="fw-card">
      <h3>Activity</h3>
      <ul className="fw-activity">
        {events.map(e => <li key={e.id}><span>{e.message}</span><time>{when(e.created_at)}</time></li>)}
      </ul>
    </div>
  );
}

// Shows exactly what will be sent or created, so approval means approving this text.
function DraftPreview({ step }: { step: Step }) {
  const terms = (step.input?.material_terms ?? null) as Record<string, unknown> | null;
  if (!terms) return null;
  if (step.capability === "gmail.send") {
    return (
      <dl className="fw-draft" aria-label="Email that will be sent">
        <div><dt>To</dt><dd>{(terms.to as string[]).join(", ")}</dd></div>
        <div><dt>Subject</dt><dd>{String(terms.subject)}</dd></div>
        <div className="fw-draft-body"><dt>Message</dt><dd>{String(terms.body)}</dd></div>
      </dl>
    );
  }
  if (step.capability === "calendar.create") {
    const fmt = (v: unknown) => new Date(String(v)).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
    const guests = (terms.attendees as string[]) ?? [];
    return (
      <dl className="fw-draft" aria-label="Event that will be created">
        <div><dt>Event</dt><dd>{String(terms.summary)}</dd></div>
        <div><dt>When</dt><dd>{fmt(terms.start)} to {fmt(terms.end)}</dd></div>
        <div><dt>Guests</dt><dd>{guests.length ? guests.join(", ") : "Only you"}</dd></div>
      </dl>
    );
  }
  return null;
}


// Did the result do what was asked? An independent reviewer checks, and the person has the last word.
function OutcomeCard({ job, busy, onRespond }: { job: Job; busy: boolean; onRespond: (accepted: boolean) => void }) {
  const review = job.criterion?.outcome_review;
  const person = job.criterion?.user_review?.verdict;
  const completed = job.completed_at ? new Date(job.completed_at).getTime() : 0;
  const open = !person && completed > 0 && Date.now() - completed < 3 * 24 * 3600 * 1000;
  const headline = person === "accepted" ? "You accepted this result"
    : person === "rejected" ? "You marked this as not what you asked. It isn't charged."
    : review?.status === "passed" ? "Independent review: does what you asked"
    : review?.status === "gaps" ? "Independent review found gaps. Not charged unless you accept it."
    : "The review couldn't run, so this task isn't charged";
  return (
    <div className="fw-card fw-outcome" data-tone={person === "rejected" || review?.status === "gaps" ? "warn" : "ok"}>
      <h3>Result check</h3>
      <p>{headline}</p>
      {review?.summary && !person && <p className="fw-outcome-summary">{review.summary}</p>}
      {review?.status === "gaps" && review.missing.length > 0 && (
        <ul className="fw-outcome-missing">{review.missing.map((m) => <li key={m}>{m}</li>)}</ul>
      )}
      {open && (
        <div className="fw-run-actions">
          <button className="fw-btn fw-btn-primary" disabled={busy} onClick={() => onRespond(true)}>Accept</button>
          <button className="fw-btn" disabled={busy} onClick={() => onRespond(false)}>Not what I asked</button>
        </div>
      )}
    </div>
  );
}


// Saker thinks the request through before acting and shows it: what it understood, the checklist
// every step works from, and its assumptions. After the review, each item is ticked or crossed.
function Thinking({ job, steps }: { job: Job; steps: Step[] }) {
  const reasoning = steps.find(s => s.kind === "reasoning");
  const brief = (reasoning?.result as { brief?: Brief } | undefined)?.brief;
  if (!brief) return null;
  const checked = job.criterion?.outcome_review?.requirements;
  const state = (item: string) => {
    const found = checked?.find(c => c.text === item);
    return found === undefined ? "pending" : found.met ? "met" : "missed";
  };
  return (
    <div className="fw-card fw-thinking">
      <h3>How Saker understood this</h3>
      {brief.understanding && <p>{brief.understanding}</p>}
      <h4>The result must</h4>
      <ul className="fw-checklist">
        {brief.requirements.map(item => {
          const s = state(item);
          return (
            <li key={item} data-state={s}>
              <span aria-hidden>{s === "met" ? "✓" : s === "missed" ? "✗" : "○"}</span>
              <span>{item}<span className="fw-sr">{s === "met" ? " (done)" : s === "missed" ? " (missing)" : " (not checked yet)"}</span></span>
            </li>
          );
        })}
      </ul>
      {brief.assumptions.length > 0 && (
        <>
          <h4>Assumptions</h4>
          <ul className="fw-thinking-list">{brief.assumptions.map(a => <li key={a}>{a}</li>)}</ul>
        </>
      )}
      {brief.approach && <p className="fw-thinking-approach"><strong>Approach:</strong> {brief.approach}</p>}
      {!TERMINAL.has(job.status) && brief.assumptions.length > 0 && (
        <p className="fw-thinking-hint">Wrong assumption? Use Steer to correct it and the remaining steps follow your note.</p>
      )}
    </div>
  );
}

// The answer the person asked for: the completion report's answer, or the last specialist analysis.
export function finalAnswer(steps: Step[]): string {
  const read = (value: unknown, key: string) =>
    value && typeof value === "object" ? String((value as Record<string, unknown>)[key] ?? "").trim() : "";
  const synthesis = steps.find(step => step.kind === "synthesis");
  const fromReport = read(synthesis?.result, "answer");
  if (fromReport) return fromReport;
  const agents = steps.filter(step => step.kind === "agent" && step.status === "completed");
  for (let i = agents.length - 1; i >= 0; i -= 1) {
    const text = read(agents[i].result, "analysis");
    if (text) return text;
  }
  return "";
}

function ResultCard({ steps }: { steps: Step[] }) {
  const answer = finalAnswer(steps);
  const [copied, setCopied] = useState(false);
  if (!answer) return null;
  return (
    <section className="fw-card fw-result" aria-labelledby="result-title">
      <div className="fw-result-head">
        <h2 id="result-title" className="fw-section-title">Result</h2>
        <button className="fw-btn fw-btn-quiet" onClick={async () => {
          try { await navigator.clipboard.writeText(answer); setCopied(true); setTimeout(() => setCopied(false), 2000); } catch { /* clipboard blocked */ }
        }}>{copied ? "Copied" : "Copy"}</button>
      </div>
      <div className="fw-result-body">{answer}</div>
    </section>
  );
}
