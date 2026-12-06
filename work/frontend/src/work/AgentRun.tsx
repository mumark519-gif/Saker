import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowUp, Check, ChevronRight, CircleAlert, Copy, Download, FileText, Image as ImageIcon, Presentation, Sheet, Code2, FolderOpen, Globe, Hand, Loader2, Mail,
  CalendarPlus, MessageCircleQuestion, Search, Square, HardDrive, CalendarDays, Paperclip, PenLine,
} from "lucide-react";
import { TERMINAL, WAITING_ON_YOU, statusLabel, tone, workApi, type AgentEntry, type Job } from "./api";
import { BRAND } from "./brand";
import Markdown from "./Markdown";
import { SakerMark } from "../components/SakerMark";
import BrandIcon from "../components/BrandIcon";
import { connectorApp } from "../lib/connectors";

const TOOL_ICONS: Record<string, typeof Search> = {
  web_search: Search, web_fetch: Globe, list_files: FolderOpen, read_file: FileText, write_file: PenLine,
  create_document: FileText, search_attachments: Paperclip, gmail_search: Mail, calendar_list: CalendarDays,
  drive_search: HardDrive, send_email: Mail, create_calendar_event: CalendarPlus, ask_user: MessageCircleQuestion,
  run_python: Code2,
};
const TOOL_BRANDS: Record<string, string> = {
  gmail_search: "gmail", send_email: "gmail", calendar_list: "calendar", create_calendar_event: "calendar", drive_search: "drive",
};

// A task with Saker's autonomous agent: a conversation where each step shows as it happens.
export default function AgentRun({ jobId, onChange }: { jobId: string; onChange: () => void }) {
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [reply, setReply] = useState("");
  const [pollKey, setPollKey] = useState(0);
  const live = useRef(true);
  const end = useRef<HTMLDivElement>(null);
  const stick = useRef(true);

  const load = useCallback(async () => {
    try {
      const next = await workApi.job(jobId);
      if (live.current) { setJob(next); setError(null); }
      return next;
    } catch (e) {
      if (live.current) setError(e instanceof Error ? e.message : "Couldn't load this task.");
      return null;
    }
  }, [jobId]);

  // Poll quickly while Saker works, slowly while it waits on you.
  useEffect(() => {
    live.current = true;
    let timer = 0;
    const tick = async () => {
      const next = await load();
      if (!live.current) return;
      const working = next && (next.status === "running" || next.status === "pending");
      if (!next || working) timer = window.setTimeout(tick, 600);
      else if (!TERMINAL.has(next.status)) timer = window.setTimeout(tick, 4000);
      if (next && !working) onChange();
    };
    void tick();
    return () => { live.current = false; window.clearTimeout(timer); };
  }, [load, onChange, pollKey]);

  // Follow the reply as it streams, unless you scrolled up to read.
  useEffect(() => {
    const onScroll = () => { stick.current = window.innerHeight + window.scrollY >= document.body.scrollHeight - 160; };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  useEffect(() => { if (stick.current) end.current?.scrollIntoView({ block: "end" }); }, [job?.agent?.draft, job?.agent?.transcript.length]);

  async function act(run: () => Promise<Job>) {
    setBusy(true); setError(null);
    try { setJob(await run()); stick.current = true; setPollKey(k => k + 1); }
    catch (e) { setError(e instanceof Error ? e.message : "That didn't work."); }
    finally { setBusy(false); }
  }

  if (!job) return <div className="fw-loading">{error ?? "Opening the task…"}</div>;
  const agent = job.agent ?? { transcript: [], draft: "", waiting: null };
  const working = job.status === "running" || job.status === "pending";
  const waitingQuestion = job.status === "waiting_input";
  const canReply = !working && job.status !== "waiting_approval";
  const lastAnswer = job.result?.answer || "";

  return (
    <div className="sk-run">
      <header className="sk-run-head">
        <h1 title={job.goal}>{job.title || job.goal}</h1>
        <span className="sk-run-status" data-tone={tone(job.status)}>
          {working ? <Loader2 size={13} className="sk-spin" aria-hidden /> : <span className="fw-dot" data-tone={tone(job.status)} />}
          {statusLabel(job.status)}
        </span>
        {(working || WAITING_ON_YOU.has(job.status)) && (
          <button className="fw-btn fw-btn-quiet sk-run-stop" disabled={busy} onClick={() => void act(() => workApi.cancel(job.id))}>
            <Square size={12} aria-hidden />Stop
          </button>
        )}
      </header>

      <div className="sk-thread" aria-live="polite">
        {agent.transcript.map((entry, index) => (
          <Entry key={entry.id} entry={entry} first={index === 0} waiting={agent.waiting?.entry === entry.id} busy={busy}
                 onDecide={(approve, note) => void act(() => workApi.agentDecide(job.id, approve, note))} />
        ))}
        {working && (agent.draft
          ? <div className="sk-turn sk-turn-saker"><Markdown text={agent.draft} className="sk-streaming" /></div>
          : <div className="sk-thinking"><SakerMark size={16} className="sk-thinking-mark" /><span>{thinkingLabel(agent.transcript)}</span></div>)}
        {job.status === "completed" && lastAnswer && (
          <div className="sk-answer-actions">
            <CopyButton text={lastAnswer} />
          </div>
        )}
        <div ref={end} />
      </div>

      {error && <p className="fw-banner fw-banner-error" role="alert">{error}</p>}

      <form className="sk-reply" onSubmit={e => { e.preventDefault(); const text = reply.trim(); if (text && canReply) { setReply(""); void act(() => workApi.agentReply(job.id, text)); } }}>
        <textarea rows={1} value={reply} onChange={e => setReply(e.target.value)} disabled={!canReply || busy}
                  placeholder={working ? `${BRAND.ai} is working…` : job.status === "waiting_approval" ? "Approve or decline above to continue"
                    : waitingQuestion ? `Answer ${BRAND.ai}…` : `Reply to ${BRAND.ai}…`}
                  aria-label="Reply"
                  onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); (e.currentTarget.form as HTMLFormElement).requestSubmit(); } }} />
        <button type="submit" className="sk-send" disabled={!canReply || busy || !reply.trim()} aria-label="Send reply"><ArrowUp size={17} /></button>
      </form>
    </div>
  );
}

function thinkingLabel(transcript: AgentEntry[]): string {
  const last = transcript[transcript.length - 1];
  if (last?.type === "tool" && last.status === "running") return `${last.label.replace(/^(Searched|Read|Looked at|Saved|Created|Checked|Asked)/, m => ({
    Searched: "Searching", Read: "Reading", "Looked at": "Looking at", Saved: "Saving", Created: "Creating", Checked: "Checking", Asked: "Asking",
  } as Record<string, string>)[m] ?? m)}…`;
  return "Thinking…";
}

function Entry({ entry, first, waiting, busy, onDecide }: {
  entry: AgentEntry; first: boolean; waiting: boolean; busy: boolean; onDecide: (approve: boolean, note?: string) => void;
}) {
  switch (entry.type) {
    case "user":
      return <div className={`sk-turn sk-turn-you ${first ? "is-first" : ""}`}><p>{entry.text}</p></div>;
    case "text":
      return <div className="sk-turn sk-turn-saker"><Markdown text={entry.text} /></div>;
    case "tool":
      return <ToolRow entry={entry} />;
    case "artifact":
      return (
        <div className="sk-artifact-chip">
          <FileText size={16} aria-hidden />
          <a href="#/artifacts"><strong>{entry.title}</strong><small>Saved to Artifacts</small></a>
          <button type="button" className="sk-icon-btn" title="Download as Word" aria-label={`Download ${entry.title} as Word`}
                  onClick={() => void workApi.downloadArtifact(entry.id, "docx", entry.title)}><Download size={15} /></button>
          <a href="#/artifacts" className="sk-icon-btn" aria-label="Open in Artifacts"><ChevronRight size={15} /></a>
        </div>
      );
    case "file": {
      const Icon = entry.kind === "spreadsheet" ? Sheet : entry.kind === "image" ? ImageIcon : entry.kind === "presentation" ? Presentation : FileText;
      return (
        <button type="button" className="sk-artifact-chip sk-file-chip" onClick={() => void workApi.downloadFile(entry.url, entry.title)}
                title={`Download ${entry.title}`}>
          <Icon size={16} aria-hidden />
          <span><strong>{entry.title}</strong><small>{sizeLabel(entry.size)}, ready to download</small></span>
          <Download size={15} aria-hidden />
        </button>
      );
    }
    case "approval":
      return <ApprovalCard entry={entry} waiting={waiting} busy={busy} onDecide={onDecide} />;
    case "question":
      return (
        <div className="sk-card sk-question" data-status={entry.status}>
          <MessageCircleQuestion size={16} aria-hidden /><p>{entry.text}</p>
        </div>
      );
    case "note":
      return <p className="sk-note">{entry.text}</p>;
    case "error":
      return <p className="sk-note sk-note-error"><CircleAlert size={14} aria-hidden />{entry.text}</p>;
  }
}

function ToolRow({ entry }: { entry: Extract<AgentEntry, { type: "tool" }> }) {
  const [open, setOpen] = useState(false);
  const Icon = TOOL_ICONS[entry.tool] ?? Search;
  const sources = entry.sources ?? [];
  const brand = TOOL_BRANDS[entry.tool] ?? (entry.app ? connectorApp(entry.app)?.brand : undefined);
  return (
    <div className="sk-tool" data-status={entry.status}>
      <button type="button" className="sk-tool-row" onClick={() => setOpen(v => !v)} aria-expanded={open} disabled={!sources.length && !entry.detail}>
        <span className="sk-tool-icon">{entry.status === "running" ? <Loader2 size={14} className="sk-spin" /> : brand ? <BrandIcon brand={brand} size={14} /> : <Icon size={14} />}</span>
        <span className="sk-tool-label">{entry.label}</span>
        {entry.summary && <span className="sk-tool-summary">{entry.summary}</span>}
        {entry.status === "error" && <CircleAlert size={13} className="sk-tool-err" aria-label="Didn't work" />}
        {sources.length > 0 && <span className="sk-favicons" aria-hidden>{sources.slice(0, 4).map(s => <img key={s.url} src={favicon(s.url)} alt="" width={14} height={14} />)}</span>}
        {(sources.length > 0 || entry.detail) && <ChevronRight size={14} className="sk-tool-caret" aria-hidden />}
      </button>
      {open && (
        <div className="sk-tool-detail">
          {entry.detail && <p>{entry.detail}</p>}
          {sources.length > 0 && <ul>{sources.map(s => (
            <li key={s.url}><a href={s.url} target="_blank" rel="noopener noreferrer"><img src={favicon(s.url)} alt="" width={14} height={14} />
              <span>{s.title || s.url}</span><small>{host(s.url)}</small></a></li>
          ))}</ul>}
        </div>
      )}
    </div>
  );
}

function ApprovalCard({ entry, waiting, busy, onDecide }: {
  entry: Extract<AgentEntry, { type: "approval" }>; waiting: boolean; busy: boolean; onDecide: (approve: boolean, note?: string) => void;
}) {
  const p = entry.params as Record<string, unknown>;
  const list = (v: unknown) => Array.isArray(v) ? v.join(", ") : String(v ?? "");
  const done = { approved: "Approved", declined: "Declined", failed: "Approved, but it didn't go through", cancelled: "Stopped", waiting: "" }[entry.status];
  return (
    <div className="sk-card sk-approval" data-status={entry.status}>
      <p className="sk-approval-title">{entry.app && connectorApp(entry.app) ? <BrandIcon brand={connectorApp(entry.app)!.brand} size={15} /> : <Hand size={15} aria-hidden />}{waiting ? `${BRAND.ai} wants to ${entry.label.toLowerCase()}` : entry.label}</p>
      {entry.tool === "send_email" && (
        <dl className="sk-approval-body">
          <dt>To</dt><dd>{list(p.to)}</dd>
          <dt>Subject</dt><dd>{String(p.subject ?? "")}</dd>
          <dt>Message</dt><dd className="sk-pre">{String(p.body ?? "")}</dd>
        </dl>
      )}
      {entry.tool === "create_calendar_event" && (
        <dl className="sk-approval-body">
          <dt>Event</dt><dd>{String(p.summary ?? "")}</dd>
          <dt>When</dt><dd>{when(String(p.start ?? ""))} to {when(String(p.end ?? ""))}</dd>
          {list(p.attendees) && <><dt>Guests</dt><dd>{list(p.attendees)}</dd></>}
        </dl>
      )}
      {entry.app && (
        <dl className="sk-approval-body">
          {Object.entries(p).slice(0, 12).map(([key, value]) => (
            <Fragment key={key}><dt>{key.replace(/_/g, " ")}</dt><dd className="sk-pre sk-clamp">{typeof value === "string" ? value : JSON.stringify(value, null, 2)}</dd></Fragment>
          ))}
        </dl>
      )}
      {(entry.tool === "write_file" || entry.tool === "create_document") && (
        <dl className="sk-approval-body">
          <dt>{entry.tool === "write_file" ? "File" : "Title"}</dt><dd>{String(p.path ?? p.title ?? "")}</dd>
          <dt>Content</dt><dd className="sk-pre sk-clamp">{String(p.content ?? "")}</dd>
        </dl>
      )}
      {waiting ? (
        <div className="sk-approval-actions">
          <button className="fw-btn fw-btn-primary" disabled={busy} onClick={() => onDecide(true)}><Check size={14} aria-hidden />Approve</button>
          <button className="fw-btn" disabled={busy} onClick={() => onDecide(false)}>Decline</button>
        </div>
      ) : <p className="sk-approval-done">{done}</p>}
    </div>
  );
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button type="button" className="sk-icon-btn" onClick={async () => {
      try { await navigator.clipboard.writeText(text); setCopied(true); window.setTimeout(() => setCopied(false), 1600); } catch { /* clipboard blocked */ }
    }} aria-label={copied ? "Copied" : "Copy answer"} title={copied ? "Copied" : "Copy answer"}>
      {copied ? <Check size={15} /> : <Copy size={15} />}
    </button>
  );
}

function host(url: string) { try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return url; } }
function favicon(url: string) { return `https://icons.duckduckgo.com/ip3/${host(url)}.ico`; }
function when(value: string) {
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? value : d.toLocaleString(undefined, { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

function sizeLabel(bytes: number) {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}
