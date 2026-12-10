import { AlertTriangle, Check, CheckCircle2, CircleDot, ExternalLink, FileText, Globe, Hand, Link2, Loader2, Maximize2, Monitor,
  PanelRightOpen, SquareTerminal, X } from "lucide-react";
import type { AgentEntry } from "./api";
import { taskFacts, type TaskState } from "./panelFacts";
export type { TaskState } from "./panelFacts";
import { BRAND } from "./brand";
import type { PanelTab } from "./ComputerPanel";

type Tool = Extract<AgentEntry, { type: "tool" }>;
type Approval = Extract<AgentEntry, { type: "approval" }>;

function stepIcon(t: Tool) {
  if (t.status === "running") return <Loader2 size={14} className="sk-spin" aria-hidden />;
  if (t.status === "error") return <AlertTriangle size={14} aria-hidden />;
  return <Check size={14} aria-hidden />;
}

function stepTab(t: Tool): PanelTab | null {
  if (t.tool === "browser") return "browser";
  if (t.tool === "run_python" || t.tool === "run_command") return "terminal";
  if (t.tool === "computer") return "desktop";
  return null;
}

/** The "Task" tab: the request, where things stand, every step, what's waiting for you, files and sources. */
export function TaskOverview({ transcript, state, onDecide, onShow, deciding }: {
  transcript: AgentEntry[]; state: TaskState; deciding: boolean;
  onDecide: (approve: boolean) => void; onShow: (tab: PanelTab, entry?: string) => void;
}) {
  const f = taskFacts(transcript, state);
  const approval = f.waitingEntry?.type === "approval" ? f.waitingEntry as Approval : null;
  return (
    <div className="sk-overview">
      <section>
        <h3>You asked</h3>
        <p className="sk-ov-request">{f.request || "—"}</p>
        {f.followUps > 0 && <p className="sk-ov-muted">Plus {f.followUps} follow-up{f.followUps === 1 ? "" : "s"} in the chat.</p>}
      </section>

      <section className="sk-ov-status" data-state={state.waiting ? "waiting" : f.working ? "working" : state.status}>
        {f.working && !state.waiting ? <Loader2 size={16} className="sk-spin" aria-hidden />
          : state.waiting ? <Hand size={16} aria-hidden /> : <CheckCircle2 size={16} aria-hidden />}
        <div>
          <strong>{f.headline}</strong>
          <span>{f.done} step{f.done === 1 ? "" : "s"} done{f.sources.length ? ` · ${f.sources.length} source${f.sources.length === 1 ? "" : "s"}` : ""}{f.files.length ? ` · ${f.files.length} file${f.files.length === 1 ? "" : "s"}` : ""}</span>
        </div>
      </section>

      {approval && (
        <section className="sk-ov-approval" role="group" aria-label="Waiting for your approval">
          <h3>Needs your OK</h3>
          <p>{approval.label}</p>
          <div className="sk-ov-actions">
            <button type="button" className="fw-btn fw-btn-primary" disabled={deciding} onClick={() => onDecide(true)}>Approve</button>
            <button type="button" className="fw-btn fw-btn-quiet" disabled={deciding} onClick={() => onDecide(false)}>Don't</button>
          </div>
          <p className="sk-ov-muted">The full details are in the chat.</p>
        </section>
      )}
      {f.waitingEntry && !approval && (
        <section className="sk-ov-approval">
          <h3>{f.waitingEntry.type === "secure_input" ? "Needs you to sign in" : "Has a question for you"}</h3>
          <p>{"text" in f.waitingEntry ? f.waitingEntry.text : ""}</p>
          <p className="sk-ov-muted">Answer in the chat.</p>
        </section>
      )}

      <section>
        <h3>Steps</h3>
        {f.tools.length === 0 ? <p className="sk-ov-muted">{f.working ? `${BRAND.ai} is getting started.` : "No tools were needed."}</p> : (
          <ol className="sk-ov-steps">
            {f.tools.map(t => {
              const tab = stepTab(t);
              const body = <>{stepIcon(t)}<span>{t.label}{t.summary ? <small>{t.summary}</small> : null}</span></>;
              return (
                <li key={t.id} data-status={t.status}>
                  {tab ? <button type="button" onClick={() => onShow(tab, t.id)} title="See this step">{body}</button> : <div>{body}</div>}
                </li>
              );
            })}
          </ol>
        )}
      </section>

      {f.files.length > 0 && (
        <section>
          <h3>Made for you</h3>
          <button type="button" className="sk-ov-link" onClick={() => onShow("files")}><FileText size={14} aria-hidden />
            {f.files.map(x => ("title" in x ? x.title : "")).slice(0, 3).join(", ")}{f.files.length > 3 ? ` and ${f.files.length - 3} more` : ""}</button>
        </section>
      )}

      {f.sources.length > 0 && (
        <section>
          <h3>Sources</h3>
          <ul className="sk-ov-sources">
            {f.sources.slice(0, 12).map(s => (
              <li key={s.url}><a href={s.url} target="_blank" rel="noreferrer noopener"><Link2 size={12} aria-hidden />{s.title || s.url}<ExternalLink size={11} aria-hidden /></a></li>
            ))}
          </ul>
        </section>
      )}

      {f.problems.length > 0 && (
        <section>
          <h3>Problems along the way</h3>
          <ul className="sk-ov-problems">
            {f.problems.map(p => <li key={p.id}><AlertTriangle size={13} aria-hidden />{p.type === "error" ? p.text : `${(p as Tool).label}: ${(p as Tool).summary || "didn't work"}`}</li>)}
          </ul>
          <p className="sk-ov-muted">{BRAND.ai} works around these where it can and says so in its answer.</p>
        </section>
      )}
    </div>
  );
}

/** Mini mode: a small card that keeps showing what Saker is doing, out of the way of the chat. */
export function MiniPanel({ transcript, state, deciding, onDecide, onNormal, onExpand, onClose }: {
  transcript: AgentEntry[]; state: TaskState; deciding: boolean; onDecide: (approve: boolean) => void;
  onNormal: () => void; onExpand: () => void; onClose: () => void;
}) {
  const f = taskFacts(transcript, state);
  const approval = f.waitingEntry?.type === "approval" ? f.waitingEntry as Approval : null;
  const Icon = f.running?.tool === "browser" ? Globe : (f.running?.tool === "run_python" || f.running?.tool === "run_command") ? SquareTerminal : Monitor;
  return (
    <aside className="sk-panel-mini" aria-label={`${BRAND.ai}'s computer, small`} data-waiting={state.waiting ? true : undefined}>
      <div className="sk-mini-head">
        <span className="sk-mini-status" data-working={f.working && !state.waiting ? true : undefined}>
          {f.working && !state.waiting ? <Icon size={14} aria-hidden /> : state.waiting ? <Hand size={14} aria-hidden /> : <CircleDot size={14} aria-hidden />}
        </span>
        <div className="sk-mini-text">
          <strong>{f.headline}</strong>
          <span>{f.done} step{f.done === 1 ? "" : "s"} done{f.files.length ? ` · ${f.files.length} file${f.files.length === 1 ? "" : "s"}` : ""}</span>
        </div>
        <button type="button" className="sk-icon-btn" onClick={onNormal} aria-label="Open the side panel" title="Open the side panel"><PanelRightOpen size={15} /></button>
        <button type="button" className="sk-icon-btn" onClick={onExpand} aria-label="Full screen" title="Full screen"><Maximize2 size={14} /></button>
        <button type="button" className="sk-icon-btn" onClick={onClose} aria-label="Hide" title="Hide"><X size={15} /></button>
      </div>
      {approval && (
        <div className="sk-mini-approval">
          <p>{approval.label}</p>
          <div className="sk-ov-actions">
            <button type="button" className="fw-btn fw-btn-primary" disabled={deciding} onClick={() => onDecide(true)}>Approve</button>
            <button type="button" className="fw-btn fw-btn-quiet" disabled={deciding} onClick={() => onDecide(false)}>Don't</button>
          </div>
        </div>
      )}
    </aside>
  );
}
