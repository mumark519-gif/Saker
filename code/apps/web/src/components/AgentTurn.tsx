import { goalText } from "../lib/goalText";
import { useEffect, useMemo, useRef, useState } from "react";
import { Activity, Bot, Check, ChevronRight, CircleStop, ExternalLink, RotateCcw, ScanSearch, FileCode2, FilePen, FolderSearch, GitMerge, GitPullRequest, Globe, Loader2, MonitorSmartphone, Wrench, Plug, Search, Terminal, X } from "lucide-react";
import { api, type Project } from "../lib/api";
import ChatMarkdown from "./ChatMarkdown";
import AnswerActions from "./AnswerActions";
import { SakerGlyph } from "./SakerMark";
import { friendlyError } from "../lib/friendlyError";
import { notify } from "../lib/notify";
import { openComputer, pushComputer } from "../lib/computer";
import { connectorApp } from "../lib/connectors";
import { backgroundLabel, checkJobLabel, previewOf, stopJobLabel } from "../lib/jobSteps";

type Step = { id: number; tool: string; args: Record<string, unknown>; ok?: boolean; result?: unknown };
type Shot = { id: string; url: string; viewport: string; src: string };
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
  const [shots, setShots] = useState<Shot[]>([]);
  const [diffs, setDiffs] = useState<Record<string, string>>({});
  const [openDiff, setOpenDiff] = useState<string | null>(null);
  const [approval, setApproval] = useState<string | null>(null);
  /** When the waiting step is an app action (a tool server), what it would do, shown instead of a command. */
  const [approvalApp, setApprovalApp] = useState<{ server: string; tool: string; args: Record<string, unknown> } | null>(null);
  const [open, setOpen] = useState(false);
  const [deciding, setDeciding] = useState(false);
  const [reload, setReload] = useState(0);
  const [goal, setGoal] = useState("");
  const finished = useRef(false);
  // Approvals already answered: the event stream replays them when it reconnects, so they must not come back.
  const answered = useRef(0);
  const seenApprovals = useRef(0);

  useEffect(() => {
    let alive = true;
    setSteps([]); setTodos([]); setDraft(""); setFiles([]); setDiffs({}); setApproval(null); setShots([]);
    let n = 0;
    let shotN = 0;
    let approvalN = 0;
    // A mirror of the steps for the side panel, updated here (never inside a React state update).
    const mirror: { id: number; tool: string; args: Record<string, unknown>; done?: boolean }[] = [];
    const changeAcc: Record<string, string> = {};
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
      // Anything that happens after a request for OK means it was answered (replayed history included).
      if (["tool_call", "tool_result", "assistant_delta", "verifying", "proof", "completed", "failed"].includes(data.kind)) {
        answered.current = Math.max(answered.current, seenApprovals.current);
        setApproval(null);
      }
      switch (data.kind) {
        case "tool_call": {
          const stepId = n++;
          const args = (p.args as Record<string, unknown>) || {};
          setSteps((s) => [...s, { id: stepId, tool: String(p.name || ""), args }]);
          mirror.push({ id: stepId, tool: String(p.name || ""), args });
          if (p.name === "run_terminal") pushComputer({ id: `${taskId}:${stepId}`, kind: "command", command: String(args.command || ""), output: "", ok: null, running: true });
          setDraft("");
          break;
        }
        case "tool_result": {
          const done = [...mirror].reverse().find((x) => x.tool === p.name && !x.done);
          if (done) {
            done.done = true;
            const res = p.result as { ok?: boolean } | undefined;
            if (done.tool === "run_terminal") pushComputer({ id: `${taskId}:${done.id}`, kind: "command", command: String(done.args.command || ""),
                                                             output: terminalOut(p.result), ok: res?.ok !== false });
          }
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
        }
        case "screenshot": {
          const img = p.image as { media_type?: string; data?: string } | undefined;
          if (img?.data) {
            const shot = { id: `${taskId}:shot:${shotN++}`, url: String(p.url || ""), viewport: String(p.viewport || "desktop"),
                           src: `data:${img.media_type || "image/jpeg"};base64,${img.data}` };
            setShots((all) => [...all.slice(-5), shot]);
            pushComputer({ kind: "shot", ...shot });
          }
          break;
        }
        case "assistant_delta":
          setDraft((d) => d + String(p.text || ""));
          break;
        case "todos":
          setTodos(Array.isArray(p.todos) ? (p.todos as Todo[]) : []);
          break;
        case "file_change":
          if (p.path) {
            const path = String(p.path);
            setFiles((f) => (f.includes(path) ? f : [...f, path]));
            if (p.diff) {
              setDiffs((d) => ({ ...d, [path]: (d[path] ? `${d[path]}\n` : "") + String(p.diff) }));
              changeAcc[path] = (changeAcc[path] ? `${changeAcc[path]}\n` : "") + String(p.diff);
              pushComputer({ id: `${taskId}:${path}`, kind: "change", path, diff: changeAcc[path] });
            }
          }
          break;
        case "awaiting_approval":
          approvalN += 1;
          seenApprovals.current = approvalN;
          if (approvalN <= answered.current) break;
          setApproval(String(p.command || ""));
          setApprovalApp(p.kind === "app" ? { server: String(p.server || ""), tool: String(p.tool || ""),
                                               args: (p.args && typeof p.args === "object" ? p.args : {}) as Record<string, unknown> } : null);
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
        if (typeof (t as { goal?: unknown }).goal === "string") setGoal(goalText((t as { goal: string }).goal));
        const r = (t.result || {}) as { summary?: string; file_changes?: { path?: string }[] };
        if (r.summary) setSummary(r.summary);
        if (Array.isArray(r.file_changes)) {
          const byPath: Record<string, string> = {};
          for (const f of r.file_changes as { path?: string; diff?: string }[]) {
            const path = String(f.path || "");
            if (path) byPath[path] = (byPath[path] ? `${byPath[path]}\n` : "") + String(f.diff || "");
          }
          setFiles(Object.keys(byPath));
          setDiffs(byPath);
        }
        if (t.error) setError(t.error);
        if (RUNNING.has(t.status)) window.setTimeout(() => alive && setReload((x) => x + 1), 1500);
      } catch { window.setTimeout(() => alive && setReload((x) => x + 1), 4000); /* offline for a moment: look again */ }
    }
    return () => { alive = false; es.close(); };
  }, [taskId, reload]);

  const running = RUNNING.has(status);
  useEffect(() => {
    const what = goal ? (goal.length > 60 ? `${goal.slice(0, 57)}…` : goal) : "Your task";
    if (status === "completed") notify(`${taskId}:done`, "Saker finished", what);
    else if (status === "failed") notify(`${taskId}:failed`, "Saker couldn't finish", what);
    else if (status === "awaiting_approval") notify(`${taskId}:ask:${approval || ""}`, "Saker needs your OK", approval ? `Run: ${approval}` : what);
  }, [status, goal, approval, taskId]);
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

  // Auto-run turned on (now or before this run started): answer the waiting question with yes.
  useEffect(() => {
    if (approval === null) return;
    const autoRun = () => { try { return localStorage.getItem("saker_code_permission") === "yolo"; } catch { return false; } };
    if (autoRun()) { void decide(true); return; }
    const onAuto = () => void decide(true);
    window.addEventListener("saker:auto-run", onAuto);
    return () => window.removeEventListener("saker:auto-run", onAuto);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [approval]);

  async function decide(approved: boolean) {
    if (deciding) return;
    setDeciding(true);
    answered.current = seenApprovals.current;
    setApproval(null);
    setApprovalApp(null);
    try { await api.approveTask(taskId, approved); setStatus(approved ? "running" : status); setReload((x) => x + 1); }
    catch (e) {
      const message = e instanceof Error ? e.message : "";
      // Already answered (for example in another tab): nothing to do.
      if (!/not awaiting approval/i.test(message)) setError(message || "Couldn't send that.");
      setReload((x) => x + 1);
    }
    finally { setDeciding(false); }
  }

  return (
    <div className="sk-turn sk-turn-saker">
      {(steps.length > 0 || running) && (
        <div className="sk-worklog" data-open={open || undefined}>
          <button type="button" className="sk-worklog-head" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
            {running ? <Loader2 size={14} className="sk-spin" /> : <Check size={14} className="sk-worklog-done" />}
            <span>{running ? (current ? stepLabel(current, true) : steps.length ? label : "Thinking…") : label || "Finished"}</span>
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
                    {(() => {
                      const preview = previewOf(s.tool, s.result);
                      // One link per server: on the newest step that has it.
                      const newest = preview && !steps.some((o) => o.id > s.id && previewOf(o.tool, o.result)?.url === preview.url);
                      return preview && newest ? (
                        <a className="sk-step-preview" href={preview.url} target="_blank" rel="noopener noreferrer"
                           aria-label={preview.onComputer
                             ? `Open localhost:${preview.port} on your computer in a new tab`
                             : `Open the preview${preview.port ? ` of port ${preview.port}` : ""} in a new tab`}
                           title={preview.onComputer ? "Opens on the computer where this folder is" : undefined}>
                          <ExternalLink size={12} aria-hidden />{preview.onComputer ? `Open localhost:${preview.port}` : "Open preview"}
                        </a>
                      ) : null;
                    })()}
                    {s.tool === "run_terminal" && s.result != null && (
                      <button type="button" className="sk-step-out" onClick={() => openComputer("terminal", `${taskId}:${s.id}`)} title="Open in the terminal panel">
                        <pre>{terminalOut(s.result)}</pre>
                      </button>
                    )}
                  </li>
                );
              })}
            </ol>
          )}
        </div>
      )}

      {approval !== null && approvalApp && (
        <div className="sk-approval" role="group" aria-label={`Saker wants to use ${appName(approvalApp.server)}`}>
          <p className="sk-approval-title"><Plug size={14} aria-hidden />Saker wants to use {appName(approvalApp.server)}: {approvalApp.tool.replace(/_/g, " ")}</p>
          {Object.keys(approvalApp.args).length > 0 && (
            <dl className="sk-approval-args">
              {Object.entries(approvalApp.args).slice(0, 8).map(([key, value]) => (
                <div key={key}><dt>{fieldName(key)}</dt><dd>{argText(value)}</dd></div>
              ))}
            </dl>
          )}
          <p className="sk-approval-note">This can change things in {appName(approvalApp.server)}, so it waits for your OK.</p>
          <div className="sk-approval-actions">
            <button type="button" className="sk-approval-btn" disabled={deciding} onClick={() => void decide(false)}>Don't do it</button>
            <button type="button" className="sk-approval-btn is-primary" disabled={deciding} onClick={() => void decide(true)}>Do it</button>
          </div>
        </div>
      )}

      {approval !== null && !approvalApp && (
        <div className="sk-approval" role="group" aria-label="Saker wants to run a command">
          <p className="sk-approval-title"><Terminal size={14} aria-hidden />Saker wants to run a command</p>
          <pre className="sk-approval-cmd"><span aria-hidden>$ </span>{approval}</pre>
          <div className="sk-approval-actions">
            <button type="button" className="sk-approval-btn" disabled={deciding} onClick={() => void decide(false)}>Don't run</button>
            <button type="button" className="sk-approval-btn" disabled={deciding} title="Run this and every command from now on without asking (Auto-run)"
                    onClick={() => { try { localStorage.setItem("saker_code_permission", "yolo"); } catch { /* not kept */ } window.dispatchEvent(new Event("saker:auto-run-set")); void decide(true); }}>
              Always run
            </button>
            <button type="button" className="sk-approval-btn is-primary" disabled={deciding} onClick={() => void decide(true)}>Run</button>
          </div>
        </div>
      )}

      {shots.length > 0 && (
        <div className="sk-shots" aria-label="What Saker saw in the browser">
          {shots.slice(-2).map((shot) => (
            <button key={shot.id} type="button" className="sk-shot" data-viewport={shot.viewport} onClick={() => openComputer("browser", shot.id)}
                    title="Open in the side panel">
              <span className="sk-shot-bar"><span aria-hidden><i /><i /><i /></span><code>{shot.url.replace(/^https?:\/\//, "")}</code></span>
              <img src={shot.src} alt={`What Saker saw at ${shot.url}`} />
            </button>
          ))}
        </div>
      )}

      {answer && <ChatMarkdown text={answer} />}
      {running && !answer && steps.length === 0 && (
        <div className="sk-thinking"><SakerGlyph size={16} className="sk-thinking-mark" /><span>Thinking…</span></div>
      )}

      {!running && files.length > 0 && (
        <div className="sk-changed">
          <span>Changed {files.length === 1 ? "1 file" : `${files.length} files`}</span>
          {files.slice(0, 12).map((f) => {
            const { add, del } = countLines(diffs[f] || "");
            return (
              <button key={f} type="button" className="sk-file-chip" aria-expanded={openDiff === f} disabled={!diffs[f]}
                      onClick={() => setOpenDiff((o) => (o === f ? null : f))} title={diffs[f] ? "Show the change" : undefined}>
                <code>{f}</code>
                {(add > 0 || del > 0) && <span className="sk-file-counts"><i>+{add}</i><b>−{del}</b></span>}
              </button>
            );
          })}
          {project && (project.github_repo || agentPrUrl(steps)) && status === "completed" && (
            <PublishButton taskId={taskId} projectId={project.id} goal={goal} summary={summary} files={files}
                           opened={agentPrUrl(steps)} />
          )}
        </div>
      )}
      {!running && files.length > 0 && project && (status === "completed" || status === "failed" || status === "cancelled") && (
        <RunActions taskId={taskId} projectId={project.id} files={files} />
      )}
      {openDiff && diffs[openDiff] && <DiffBlock path={openDiff} diff={diffs[openDiff]} onClose={() => setOpenDiff(null)} />}
      {error && !running && <p className="sk-turn-error" title={error}>{friendlyError(error)}</p>}
      {status === "cancelled" && !error && <p className="sk-turn-note">Stopped.</p>}
      {!running && answer && <AnswerActions text={answer} storageKey={`task:${taskId}`} />}
    </div>
  );
}

const ICON: Record<string, typeof Search> = {
  read_file: FileCode2, list_files: FolderSearch, glob: FolderSearch, search_code: Search, find_relevant_code: Search,
  write_file: FilePen, edit_file: FilePen, run_terminal: Terminal, fetch_url: Globe, look_at_page: MonitorSmartphone,
  run_subagent: Bot, web_search: Search, check_job: Activity, stop_job: CircleStop,
};

function stepLabel(s: Step, live: boolean): string {
  const path = String(s.args.path || s.args.pattern || s.args.query || "");
  const cmd = String(s.args.command || s.args.cmd || "");
  const short = (t: string) => (t.length > 60 ? `${t.slice(0, 57)}…` : t);
  switch (s.tool) {
    case "read_file": return `${live ? "Reading" : "Read"} ${short(path)}`;
    case "look_at_page": {
      const where = s.args.port ? `the app${s.args.path && s.args.path !== "/" ? ` at ${String(s.args.path)}` : ""}` : short(String(s.args.url || "a page"));
      return `${live ? "Looking at" : "Looked at"} ${where}${s.args.mobile ? " on a phone" : ""}`;
    }
    case "list_files": return live ? "Looking through the project" : "Looked through the project";
    case "glob": case "search_code": return `${live ? "Searching for" : "Searched for"} ${short(path)}`;
    case "find_relevant_code": return `${live ? "Finding the code for" : "Found the code for"} ${short(path)}`;
    case "write_file": return `${live ? "Writing" : "Wrote"} ${short(path)}`;
    case "edit_file": return `${live ? "Editing" : "Edited"} ${short(path)}`;
    case "run_terminal":
      if (s.args.background) return backgroundLabel(cmd, live ? null : s.result, live);
      return `${live ? "Running" : "Ran"} ${short(cmd)}`;
    case "check_job": return checkJobLabel(s.args, live ? null : s.result, live);
    case "stop_job": return stopJobLabel(live ? null : s.result, live);
    case "update_todos": return live ? "Planning the work" : "Planned the work";
    case "run_subagent": { const who = short(String(s.args.name || s.args.task || "a question"));
      return live ? `Helper exploring: ${who}` : `Helper explored: ${who}`; }
    case "web_search": return `${live ? "Searching the web for" : "Searched the web for"} ${short(path)}`;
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
  const searched = count(["glob", "search_code", "find_relevant_code", "list_files"]);
  const edited = new Set(steps.filter((s) => ["write_file", "edit_file"].includes(s.tool) && s.ok !== false).map((s) => String(s.args.path))).size;
  const ran = count(["run_terminal"]);
  const pages = count(["fetch_url"]);
  const looked = count(["look_at_page"]);
  const helpers = count(["run_subagent"]);
  const apps = steps.filter((s) => !ICON[s.tool] && s.tool !== "update_todos").length;
  if (helpers) parts.push(`sent ${helpers === 1 ? "1 helper" : `${helpers} helpers`} to explore`);
  if (read) parts.push(`read ${read === 1 ? "1 file" : `${read} files`}`);
  if (searched) parts.push("searched the code");
  if (edited) parts.push(`edited ${edited === 1 ? "1 file" : `${edited} files`}`);
  if (ran) parts.push(`ran ${ran === 1 ? "1 command" : `${ran} commands`}`);
  if (looked) parts.push(`checked the app in a browser${looked > 1 ? ` ${looked} times` : ""}`);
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
// Under a finished run: undo everything it changed (back to how the files were before it started), or have Saker review it.
function RunActions({ taskId, projectId, files }: { taskId: string; projectId: string; files: string[] }) {
  const key = `saker_undone:${taskId}`;
  const [undone, setUndone] = useState(() => { try { return localStorage.getItem(key) === "1"; } catch { return false; } });
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  async function undo() {
    setBusy(true);
    setErr("");
    try {
      const r = await api.restoreCheckpoint(projectId, taskId);
      setUndone(true);
      setAsking(false);
      try { localStorage.setItem(key, "1"); } catch { /* storage unavailable */ }
      window.dispatchEvent(new CustomEvent("saker:files-changed", { detail: { projectId, restored: r.restored } }));
    } catch (e) {
      setErr(friendlyError(e).includes("not found") || friendlyError(e).includes("Checkpoint")
        ? "There's nothing saved to undo for this run." : friendlyError(e));
    } finally {
      setBusy(false);
    }
  }
  function review() {
    const list = files.slice(0, 40).map((f) => `- ${f}`).join("\n");
    window.dispatchEvent(new CustomEvent("saker:send", { detail: {
      text: `/review Review the changes from the last run for bugs, security problems, broken flows and missing tests. `
        + `Read each file, say what's wrong with file and line, and how to fix it. Files changed:\n${list}`,
    } }));
  }
  if (undone) {
    return <div className="sk-run-actions"><span className="sk-run-note"><RotateCcw size={13} aria-hidden /> Changes undone. The files are back to how they were before this run.</span></div>;
  }
  return (
    <div className="sk-run-actions">
      {asking ? (
        <>
          <span className="sk-run-note">Put {files.length === 1 ? "this file" : `these ${files.length} files`} back to how they were before this run?</span>
          <button type="button" className="sk-btn-quiet" disabled={busy} onClick={() => setAsking(false)}>Keep</button>
          <button type="button" className="sk-btn-go sk-btn-danger" disabled={busy} onClick={() => void undo()}>
            {busy ? <Loader2 size={13} className="sk-spin" /> : <RotateCcw size={13} />} Undo
          </button>
        </>
      ) : (
        <>
          <button type="button" className="sk-run-btn" onClick={() => setAsking(true)} title="Put the files back to how they were before this run">
            <RotateCcw size={13} aria-hidden /> Undo changes
          </button>
          <button type="button" className="sk-run-btn" onClick={review} title="Saker reads the changes and points out problems">
            <ScanSearch size={13} aria-hidden /> Review changes
          </button>
        </>
      )}
      {err && <span className="sk-form-error" role="alert">{err}</span>}
    </div>
  );
}

function PublishButton({ taskId, projectId, goal, summary, files, opened }: {
  taskId: string; projectId: string; goal: string; summary: string; files: string[]; opened?: string | null;
}) {
  const key = `saker_pr:${taskId}`;
  const [saved, setUrl] = useState<string | null>(() => { try { return localStorage.getItem(key); } catch { return null; } });
  const url = saved || opened || null;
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
      <span className="sk-pr-wrap">
        <a className="sk-pr-btn sk-pr-done" href={url} target="_blank" rel="noreferrer">
          <GitPullRequest size={14} /> View pull request <ExternalLink size={12} />
        </a>
        {url.includes("/pull/") && <PrChecks url={url} projectId={projectId} />}
      </span>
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


function countLines(diff: string): { add: number; del: number } {
  let add = 0, del = 0;
  for (const line of diff.split("\n")) {
    if (line.startsWith("+") && !line.startsWith("+++")) add++;
    else if (line.startsWith("-") && !line.startsWith("---")) del++;
  }
  return { add, del };
}

/** One file's change, like a pull request diff: added lines green, removed lines red. */
function DiffBlock({ path, diff, onClose }: { path: string; diff: string; onClose: () => void }) {
  const lines = diff.split("\n").filter((l) => !l.startsWith("+++") && !l.startsWith("---"));
  return (
    <div className="sk-diff" role="region" aria-label={`Changes to ${path}`}>
      <div className="sk-diff-head">
        <code>{path}</code>
        <button type="button" className="sk-diff-close" onClick={onClose} aria-label="Hide the change"><X size={14} /></button>
      </div>
      <pre className="sk-diff-body">
        {lines.slice(0, 600).map((l, i) => (
          <span key={i} data-kind={l.startsWith("@@") ? "hunk" : l.startsWith("+") ? "add" : l.startsWith("-") ? "del" : undefined}>{l || " "}</span>
        ))}
        {lines.length > 600 && <span data-kind="hunk">… {lines.length - 600} more lines</span>}
      </pre>
    </div>
  );
}


/** The pull request's checks on GitHub, live; when some fail, Saker can fix them on the same branch. */
function PrChecks({ url, projectId }: { url: string; projectId: string }) {
  const [info, setInfo] = useState<{ state: string; failed: number; merged: boolean; checks: { name: string; conclusion: string | null; url: string }[] } | null>(null);
  const [fixing, setFixing] = useState<"no" | "busy" | "started">("no");
  const [merge, setMerge] = useState<"no" | "busy" | "done">("no");
  const [err, setErr] = useState("");
  useEffect(() => {
    let live = true;
    let timer = 0;
    let rounds = 0;
    const load = () => api.prChecks(url).then((r) => {
      if (!live) return;
      setInfo(r);
      rounds += 1;
      if ((r.state === "pending" || (r.state === "none" && rounds < 6)) && !r.merged) timer = window.setTimeout(load, 20000);
    }).catch(() => undefined);
    void load();
    return () => { live = false; window.clearTimeout(timer); };
  }, [url]);
  if (!info || info.state === "none") return null;
  if (info.merged) return <span className="sk-checks" data-state="passing"><Check size={13} /> Merged</span>;
  if (info.state === "pending") return <span className="sk-checks" data-state="pending"><Loader2 size={13} className="sk-spin" /> Checks running</span>;
  if (info.state === "passing") return (
    <span className="sk-checks-wrap">
      <span className="sk-checks" data-state="passing"><Check size={13} /> All checks passed</span>
      {merge === "done" ? <span className="sk-checks" data-state="passing"><GitMerge size={13} /> Merged</span> : (
        <button type="button" className="sk-pr-btn" disabled={merge === "busy"} onClick={() => {
          setMerge("busy"); setErr("");
          void api.mergePr(url).then(() => { setMerge("done"); setInfo({ ...info, merged: true }); })
            .catch((e) => { setMerge("no"); setErr(friendlyError(e)); });
        }}>{merge === "busy" ? <Loader2 size={14} className="sk-spin" /> : <GitMerge size={14} />} Merge pull request</button>
      )}
      {err && <span className="sk-form-error">{err}</span>}
    </span>
  );
  const first = info.checks.find((c) => c.conclusion && c.conclusion !== "success" && c.conclusion !== "skipped" && c.conclusion !== "neutral");
  return (
    <span className="sk-checks-wrap">
      <a className="sk-checks" data-state="failing" href={first?.url || url} target="_blank" rel="noreferrer">
        <X size={13} /> {info.failed === 1 ? "1 check failed" : `${info.failed} checks failed`}
      </a>
      {fixing === "started" ? <span className="sk-checks" data-state="pending"><Loader2 size={13} className="sk-spin" /> Saker is fixing it</span> : (
        <button type="button" className="sk-pr-btn" disabled={fixing === "busy"} onClick={() => {
          setFixing("busy"); setErr("");
          void api.fixChecks(url, projectId).then(() => setFixing("started")).catch((e) => { setFixing("no"); setErr(friendlyError(e)); });
        }}>{fixing === "busy" ? <Loader2 size={14} className="sk-spin" /> : <Wrench size={14} />} Fix failing checks</button>
      )}
      {err && <span className="sk-form-error">{err}</span>}
    </span>
  );
}


/** The pull request the agent opened itself with create_pull_request, if any. */
function agentPrUrl(steps: Step[]): string | null {
  for (const s of [...steps].reverse()) {
    const r = s.result as { ok?: boolean; url?: string } | undefined;
    if (s.tool === "create_pull_request" && r?.ok && typeof r.url === "string") return r.url;
  }
  return null;
}

/** "notion" -> "Notion", "my-crm" -> "My crm": a server's name as people say it. */
function appName(server: string): string {
  const known = connectorApp(server)?.name;
  if (known) return known;
  const words = server.replace(/[-_]+/g, " ").trim();
  return words ? (/[A-Z]/.test(words) ? words : words[0].toUpperCase() + words.slice(1)) : "this app";
}

function fieldName(key: string): string {
  const words = key.replace(/([a-z])([A-Z])/g, "$1 $2").replace(/[-_]+/g, " ").trim().toLowerCase();
  return words ? words[0].toUpperCase() + words.slice(1) : key;
}

function argText(value: unknown): string {
  const plainList = Array.isArray(value) && value.every(v => ["string", "number", "boolean"].includes(typeof v));
  const text = typeof value === "string" ? value : plainList ? (value as unknown[]).join(", ") : JSON.stringify(value);
  return text.length > 240 ? `${text.slice(0, 240)}…` : text;
}
