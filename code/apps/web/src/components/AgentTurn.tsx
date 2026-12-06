import { useEffect, useMemo, useRef, useState } from "react";
import { Check, ChevronRight, ExternalLink, FileCode2, FilePen, FolderSearch, GitPullRequest, Globe, Loader2, Plug, Search, ShieldAlert, Terminal, X } from "lucide-react";
import { api, type Project } from "../lib/api";
import ChatMarkdown from "./ChatMarkdown";
import AnswerActions from "./AnswerActions";
import { SakerMark } from "./SakerMark";
import { friendlyError } from "../lib/friendlyError";

type Step = { id: number; tool: string; args: Record<string, unknown>; ok?: boolean; result?: unknown };
type Todo = { text?: string; title?: string; done?: boolean; status?: string };

const RUNNING = new Set(["queued", "pending", "running", "leased"]);

// One agent run inside a chat: the work folded into a single line you can open, then the answer.
export default function AgentTurn({ taskId, onFinished, onRunning, project }: {
  taskId: string;
  /** The repo this run worked in; when it's on GitHub, finished changes can become a pull request. */
  project?: Project;
  onFinished?: () => void;
  onRunning?: (running: boolean) => void;
}) {
  const [steps, setSteps] = useState<Step[]>([]);
  const [todos, setTodos] = useState<Todo[]>([]);
  const [draft, setDraft] = useState("");
  const [status, setStatus] = useState("queued");
  const [summary, setSummary] = useState("");
  const [error, setError] = useState("");
  const [files, setFiles] = useState<string[]>([]);
  const [approval, setApproval] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [deciding, setDeciding] = useState(false);
  const [reload, setReload] = useState(0);
  const [goal, setGoal] = useState("");
  const finished = useRef(false);

  useEffect(() => {
    let alive = true;
    setSteps([]); setTodos([]); setDraft(""); setFiles([]); setApproval(null);
    let n = 0;
    const es = new EventSource(api.agentEventsStreamUrl(taskId), { withCredentials: true } as EventSourceInit);
    es.onmessage = (msg) => {
      if (!alive) return;
      let data: { type: string; kind?: string; payload?: Record<string, unknown>; status?: string; message?: string };
      try { data = JSON.parse(msg.data); } catch { return; }
      if (data.type === "status" && data.status) setStatus(data.status);
      if (data.type === "error") setError(data.message || "Lost touch with the agent.");
      if (data.type === "done") { es.close(); void settle(); }
      if (data.type !== "event" || !data.kind) return;
      const p = data.payload || {};
      switch (data.kind) {
        case "tool_call":
          setSteps((s) => [...s, { id: n++, tool: String(p.name || ""), args: (p.args as Record<string, unknown>) || {} }]);
          setDraft("");
          break;
        case "tool_result":
          setSteps((s) => {
            const i = [...s].reverse().findIndex((x) => x.tool === p.name && x.ok === undefined);
            if (i < 0) return s;
            const at = s.length - 1 - i;
            const out = p.result as { ok?: boolean } | undefined;
            const next = [...s];
            next[at] = { ...next[at], ok: out?.ok !== false, result: p.result };
            return next;
          });
          break;
        case "assistant_delta":
          setDraft((d) => d + String(p.text || ""));
          break;
        case "todos":
          setTodos(Array.isArray(p.todos) ? (p.todos as Todo[]) : []);
          break;
        case "file_change":
          if (p.path) setFiles((f) => (f.includes(String(p.path)) ? f : [...f, String(p.path)]));
          break;
        case "awaiting_approval":
          setApproval(String(p.command || ""));
          setStatus("awaiting_approval");
          break;
        case "completed":
          setSummary(String(p.summary || ""));
          setStatus("completed");
          break;
        case "failed":
          setError(String(p.error || p.reason || "The agent stopped."));
          setStatus("failed");
          break;
      }
    };
    es.onerror = () => { es.close(); void settle(); };
    async function settle() {
      try {
        const t = await api.agentTask(taskId);
        if (!alive) return;
        setStatus(t.status);
        if (typeof (t as { goal?: unknown }).goal === "string") setGoal((t as { goal: string }).goal);
        const r = (t.result || {}) as { summary?: string; file_changes?: { path?: string }[] };
        if (r.summary) setSummary(r.summary);
        if (Array.isArray(r.file_changes)) setFiles(r.file_changes.map((f) => String(f.path || "")).filter(Boolean));
        if (t.error) setError(t.error);
        if (RUNNING.has(t.status)) window.setTimeout(() => alive && setReload((x) => x + 1), 1500);
      } catch { /* keep what we have */ }
    }
    return () => { alive = false; es.close(); };
  }, [taskId, reload]);

  const running = RUNNING.has(status);
  useEffect(() => { onRunning?.(running); }, [running, onRunning]);
  useEffect(() => {
    if (!running && status !== "awaiting_approval" && !finished.current && (summary || error || status === "cancelled")) {
      finished.current = true;
      onFinished?.();
    }
  }, [running, status, summary, error, onFinished]);

  const label = useMemo(() => describe(steps), [steps]);
  const current = running ? [...steps].reverse().find((s) => s.ok === undefined) : undefined;
  const answer = summary || (!running ? "" : visibleText(draft));

  async function decide(approved: boolean) {
    setDeciding(true);
    try { await api.approveTask(taskId, approved); setApproval(null); setStatus("running"); setReload((x) => x + 1); }
    catch (e) { setError(e instanceof Error ? e.message : "Couldn't send that."); }
    finally { setDeciding(false); }
  }

  return (
    <div className="sk-turn sk-turn-saker">
      {(steps.length > 0 || running) && (
        <div className="sk-worklog" data-open={open || undefined}>
          <button type="button" className="sk-worklog-head" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
            {running ? <Loader2 size={14} className="sk-spin" /> : <Check size={14} className="sk-worklog-done" />}
            <span>{running ? (current ? stepLabel(current, true) : steps.length ? label : "Getting started…") : label || "Finished"}</span>
            {steps.length > 0 && <ChevronRight size={14} className="sk-worklog-chev" />}
          </button>
          {open && (
            <ol className="sk-worklog-list">
              {todos.length > 0 && (
                <li className="sk-step sk-step-todos">
                  {todos.map((t, i) => (
                    <span key={i} data-done={t.done || t.status === "done" || t.status === "completed" || undefined}>
                      {t.done || t.status === "done" || t.status === "completed" ? <Check size={12} /> : <i />}{t.text || t.title}
                    </span>
                  ))}
                </li>
              )}
              {steps.map((s) => {
                const Icon = ICON[s.tool] ?? (s.tool.startsWith("mcp") || s.tool.includes("__") ? Plug : FileCode2);
                return (
                  <li key={s.id} className="sk-step" data-failed={s.ok === false || undefined}>
                    <Icon size={13} /><span>{stepLabel(s, false)}</span>
                    {s.ok === undefined ? <Loader2 size={12} className="sk-spin" /> : s.ok === false ? <X size={12} /> : null}
                    {s.tool === "run_terminal" && s.result != null && (
                      <pre className="sk-step-out">{terminalOut(s.result)}</pre>
                    )}
                  </li>
                );
              })}
            </ol>
          )}
        </div>
      )}

      {approval !== null && (
        <div className="sk-approval">
          <ShieldAlert size={16} />
          <div>
            <strong>Run this command?</strong>
            <code>{approval}</code>
          </div>
          <div className="sk-approval-actions">
            <button type="button" className="sk-btn-quiet" disabled={deciding} onClick={() => void decide(false)}>Don't run</button>
            <button type="button" className="sk-btn-go" disabled={deciding} onClick={() => void decide(true)}>Run it</button>
          </div>
        </div>
      )}

      {answer && <ChatMarkdown text={answer} />}
      {running && !answer && steps.length === 0 && (
        <div className="sk-thinking"><SakerMark size={16} className="sk-thinking-mark" /><span>Thinking…</span></div>
      )}

      {!running && files.length > 0 && (
        <div className="sk-changed">
          <span>Changed {files.length === 1 ? "1 file" : `${files.length} files`}</span>
          {files.slice(0, 8).map((f) => <code key={f}>{f}</code>)}
          {project?.github_repo && status === "completed" && (
            <PublishButton taskId={taskId} projectId={project.id} goal={goal} summary={summary} files={files} />
          )}
        </div>
      )}
      {error && !running && <p className="sk-turn-error" title={error}>{friendlyError(error)}</p>}
      {status === "cancelled" && !error && <p className="sk-turn-note">Stopped.</p>}
      {!running && answer && <AnswerActions text={answer} storageKey={`task:${taskId}`} />}
    </div>
  );
}

const ICON: Record<string, typeof Search> = {
  read_file: FileCode2, list_files: FolderSearch, glob: FolderSearch, search_code: Search,
  write_file: FilePen, edit_file: FilePen, run_terminal: Terminal, fetch_url: Globe,
};

function stepLabel(s: Step, live: boolean): string {
  const path = String(s.args.path || s.args.pattern || s.args.query || "");
  const cmd = String(s.args.command || s.args.cmd || "");
  const short = (t: string) => (t.length > 60 ? `${t.slice(0, 57)}…` : t);
  switch (s.tool) {
    case "read_file": return `${live ? "Reading" : "Read"} ${short(path)}`;
    case "list_files": return live ? "Looking through the project" : "Looked through the project";
    case "glob": case "search_code": return `${live ? "Searching for" : "Searched for"} ${short(path)}`;
    case "write_file": return `${live ? "Writing" : "Wrote"} ${short(path)}`;
    case "edit_file": return `${live ? "Editing" : "Edited"} ${short(path)}`;
    case "run_terminal": return `${live ? "Running" : "Ran"} ${short(cmd)}`;
    case "update_todos": return live ? "Planning the work" : "Planned the work";
    case "fetch_url": { const u = String(s.args.url || ""); let host = u; try { host = new URL(u).hostname; } catch { /* keep as typed */ }
      return `${live ? "Reading" : "Read"} ${short(host)}`; }
    default: return `${live ? "Using" : "Used"} ${s.tool.replace(/^mcp[_:]*/, "").replace(/__/g, " ")}`;
  }
}

// "Read 3 files, edited 2 files, ran 2 commands"
function describe(steps: Step[]): string {
  const count = (tools: string[]) => steps.filter((s) => tools.includes(s.tool)).length;
  const parts: string[] = [];
  const read = count(["read_file"]);
  const searched = count(["glob", "search_code", "list_files"]);
  const edited = new Set(steps.filter((s) => ["write_file", "edit_file"].includes(s.tool)).map((s) => String(s.args.path))).size;
  const ran = count(["run_terminal"]);
  const pages = count(["fetch_url"]);
  const apps = steps.filter((s) => !ICON[s.tool] && s.tool !== "update_todos").length;
  if (read) parts.push(`read ${read === 1 ? "1 file" : `${read} files`}`);
  if (searched) parts.push("searched the code");
  if (edited) parts.push(`edited ${edited === 1 ? "1 file" : `${edited} files`}`);
  if (ran) parts.push(`ran ${ran === 1 ? "1 command" : `${ran} commands`}`);
  if (pages) parts.push(`read ${pages === 1 ? "1 web page" : `${pages} web pages`}`);
  if (apps) parts.push(`used ${apps === 1 ? "1 app" : `${apps} apps`}`);
  const text = parts.join(", ");
  return text ? text[0].toUpperCase() + text.slice(1) : "";
}

// The model's live text without the raw tool-call blocks.
function visibleText(text: string): string {
  return text.replace(/```(tool|plan)[\s\S]*?(```|$)/g, "").trim();
}

function terminalOut(result: unknown): string {
  const r = (result || {}) as { stdout?: string; stderr?: string; output?: string; exit_code?: number };
  const out = [r.output, r.stdout, r.stderr].filter(Boolean).join("\n").trim();
  return (out.length > 1500 ? `…${out.slice(-1500)}` : out) || (r.exit_code != null ? `Exit code ${r.exit_code}` : "(no output)");
}


/** Turn a finished run into a GitHub pull request: new branch, one commit, push, open the PR. */
function PublishButton({ taskId, projectId, goal, summary, files }: {
  taskId: string; projectId: string; goal: string; summary: string; files: string[];
}) {
  const key = `saker_pr:${taskId}`;
  const [url, setUrl] = useState<string | null>(() => { try { return localStorage.getItem(key); } catch { return null; } });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  async function publish() {
    setBusy(true);
    setErr("");
    const firstLine = (goal || "Changes from Saker").replace(/^DEBUG MODE\. Diagnose carefully\.\n/, "").split("\n")[0].trim();
    const title = firstLine.length > 72 ? `${firstLine.slice(0, 69)}…` : firstLine;
    const body = [summary.trim(), files.length ? `**Files changed**\n${files.map((f) => `- \`${f}\``).join("\n")}` : "", "_Opened with Saker._"]
      .filter(Boolean).join("\n\n");
    try {
      const r = await api.githubPublish(projectId, title || "Changes from Saker", body);
      setUrl(r.url);
      try { localStorage.setItem(key, r.url); } catch { /* storage unavailable */ }
    } catch (e) {
      setErr(friendlyError(e));
    } finally {
      setBusy(false);
    }
  }
  if (url) {
    return (
      <a className="sk-pr-btn sk-pr-done" href={url} target="_blank" rel="noreferrer">
        <GitPullRequest size={14} /> View pull request <ExternalLink size={12} />
      </a>
    );
  }
  return (
    <span className="sk-pr-wrap">
      <button type="button" className="sk-pr-btn" disabled={busy} onClick={() => void publish()}>
        {busy ? <Loader2 size={14} className="sk-spin" /> : <GitPullRequest size={14} />} {busy ? "Opening pull request…" : "Create pull request"}
      </button>
      {err && <span className="sk-form-error" role="alert">{err}</span>}
    </span>
  );
}
