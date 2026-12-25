import { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
import { BookOpenText, Bot, FlaskConical, History, ScanSearch, SquarePen, Trash2, X } from "lucide-react";
import { useNavigate } from "react-router-dom";
import AgentComposer, { type AgentMode, type PermissionMode } from "../components/AgentComposer";
import AgentTurn from "../components/AgentTurn";
import FollowLatest from "../components/FollowLatest";
import YouMessage from "../components/YouMessage";
import { api, type AgentTask, type Project } from "../lib/api";
import { useAuth } from "../lib/auth";
import { friendlyError, friendlyErrorWith } from "../lib/friendlyError";
import { parseSlashInvokes, modeFromSlash } from "../lib/slash";
import { askToNotify } from "../lib/notify";
import { useDraft } from "../lib/drafts";
import { parseAtMentions } from "./fileTree";

type Turn = { text: string; taskId?: string; error?: string };
type Chat = { id: string; title: string; at: number; turns: Turn[] };
export type AgentHandle = { ask: (text: string, opts?: { mode?: AgentMode; send?: boolean }) => void; focus: () => void; newChat: () => void; setMode: (m: AgentMode) => void };

const MODE_PROMPTS: Record<AgentMode, string> = {
  ask: "ASK MODE (read-only). Answer using project context. Do not claim files were edited.",
  plan: "PLAN MODE. Produce a numbered implementation plan only. Do not edit files.",
  agent: "AGENT MODE. Use tools to inspect/edit/test. Only claim success when tools confirm it.",
  debug: "DEBUG MODE. Diagnose failures and apply minimal verified fixes via tools.",
  review: "REVIEW MODE (read-only). Inspect changes and risks. Do not modify files.",
};
const fresh = (): Chat => ({ id: crypto.randomUUID?.() || String(Math.random()), title: "New chat", at: Date.now(), turns: [] });

type Props = {
  project: Project | null;
  projectId: string;
  models: React.ComponentProps<typeof AgentComposer>["models"];
  modelId: string;
  onModel: (id: string) => void;
  openFiles: string[];
  activePath: string | null;
  selection: { text: string; line: number } | null;
  onClearSelection: () => void;
  files: string[];
  /** The agent reads files from disk: save what's open first. */
  beforeRun: () => Promise<boolean>;
  onFinished: (task: AgentTask) => void;
  onBusy: (busy: boolean) => void;
  onError: (m: string) => void;
  onClose: () => void;
};

const AgentPane = forwardRef<AgentHandle, Props>(function AgentPane(p, ref) {
  const nav = useNavigate();
  const { user } = useAuth();
  const key = `saker_ide_chats:${p.projectId}`;
  const [chats, setChats] = useState<Chat[]>(() => { try { const v = JSON.parse(localStorage.getItem(key) || "[]"); return Array.isArray(v) && v.length ? v : [fresh()]; } catch { return [fresh()]; } });
  const [id, setId] = useState(() => chats[0].id);
  // What you've typed stays with each chat on this device until you send it (reloads and chat switches keep it).
  const [prompt, setPrompt] = useDraft(`code-ide:${p.projectId}:${id}`);
  const promptNow = useRef(prompt);
  promptNow.current = prompt;
  const [mode, setMode] = useState<AgentMode>("agent");
  const [permission, setPermission] = useState<PermissionMode>(() => { try { return localStorage.getItem("saker_code_permission") === "yolo" ? "yolo" : "default"; } catch { return "default"; } });
  const [starting, setStarting] = useState(false);
  const [running, setRunning] = useState<Record<string, boolean>>({});
  const [historyOpen, setHistoryOpen] = useState(false);
  const [thread, setThread] = useState<HTMLDivElement | null>(null);
  const [log, setLog] = useState<HTMLDivElement | null>(null);
  const [pin, setPin] = useState(0);
  const [listening, setListening] = useState(false);
  const voice = useRef<{ stop: () => void } | null>(null);
  const chat = chats.find((c) => c.id === id) || chats[0];
  const last = chat.turns.at(-1);
  const live = !!last?.taskId && !!running[last.taskId];

  useEffect(() => { try { localStorage.setItem(key, JSON.stringify(chats.filter((c, i) => c.turns.length || i === 0).slice(0, 30))); } catch { /* not kept */ } }, [chats, key]);
  const anyBusy = starting || Object.values(running).some(Boolean);
  const { onBusy, onFinished } = p;
  useEffect(() => { onBusy(anyBusy); }, [anyBusy, onBusy]);

  const focus = () => window.setTimeout(() => document.querySelector<HTMLTextAreaElement>(".kide-composer textarea")?.focus(), 0);
  const newChat = useCallback(() => {
    setChats((all) => { if (!all[0].turns.length) { setId(all[0].id); return all; } const c = fresh(); setId(c.id); return [c, ...all]; });
    setHistoryOpen(false);
    focus();
  }, []);

  async function send(raw: string, m = modeFromSlash(raw) || mode) {
    const text = raw.trim();
    if (!text || starting) return;
    if (live && last?.taskId) {
      setPrompt("");
      try { await api.steerTask(last.taskId, text); p.onError(""); } catch (e) { setPrompt(promptNow.current.trim() ? `${text}\n\n${promptNow.current}` : text); p.onError(friendlyErrorWith(e, "Your note is back in the box.")); }
      return;
    }
    if (!(await p.beforeRun())) return;
    setStarting(true);
    setPrompt("");
    askToNotify();
    const target = chat.id;
    const patch = (fn: (t: Turn[]) => Turn[]) => setChats((all) => all.map((c) => (c.id === target ? { ...c, at: Date.now(), title: c.turns.length ? c.title : text.slice(0, 60), turns: fn(c.turns) } : c)));
    patch((t) => [...t, { text }]);
    setPin((n) => n + 1);
    try {
      const task = await api.createAgentTask({
        project_id: p.projectId, goal: `${MODE_PROMPTS[m]}\n\nUser request:\n${text}`, model_id: p.modelId, surface: "ide", approve_dangerous: permission === "yolo",
        context: {
          open_files: p.openFiles, selection: p.selection ? `${p.activePath}, from line ${p.selection.line}:\n${p.selection.text}` : "", active_file: p.activePath, mode: m, permission_mode: permission,
          mentions: parseAtMentions(text), skills: parseSlashInvokes(text),
          // Earlier runs in this chat, so "continue" or "fix that" means the work above.
          previous_task_ids: chat.turns.map((t) => t.taskId).filter(Boolean).slice(-12),
        },
      });
      setRunning((r) => ({ ...r, [task.id]: true }));
      patch((t) => t.map((x, i) => (i === t.length - 1 ? { ...x, taskId: task.id } : x)));
      p.onClearSelection();
    } catch (e) { patch((t) => t.map((x, i) => (i === t.length - 1 ? { ...x, error: friendlyError(e) } : x))); }
    finally { setStarting(false); }
  }

  useImperativeHandle(ref, () => ({
    ask: (text, o) => { if (o?.mode) setMode(o.mode); if (o?.send) void send(text, o.mode); else { setPrompt(promptNow.current ? `${promptNow.current}\n${text}` : text); focus(); } },
    focus, newChat, setMode,
  }));

  function toggleVoice() {
    const w = window as unknown as Record<string, new () => any>;
    const SR = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (!SR) { p.onError("Speaking isn't available in this window."); return; }
    if (listening) { voice.current?.stop(); setListening(false); return; }
    const rec = new SR();
    const before = prompt;
    rec.continuous = false; rec.interimResults = true;
    rec.onresult = (ev: any) => setPrompt(`${before}${before ? " " : ""}${Array.from(ev.results as ArrayLike<any>).map((r) => r[0].transcript).join("")}`);
    rec.onend = () => setListening(false);
    voice.current = rec; setListening(true); rec.start();
  }
  const setPermissionMode = (m: PermissionMode) => { setPermission(m); try { localStorage.setItem("saker_code_permission", m); } catch { /* not kept */ } if (m === "yolo") window.dispatchEvent(new Event("saker:auto-run")); };

  const runningSetters = useRef<Map<string, (r: boolean) => void>>(new Map());
  const setterFor = (taskId: string) => {
    if (!runningSetters.current.has(taskId)) runningSetters.current.set(taskId, (r) => setRunning((all) => (all[taskId] === r ? all : { ...all, [taskId]: r })));
    return runningSetters.current.get(taskId)!;
  };
  const done = useRef<Set<string>>(new Set());
  const started = useRef<Set<string>>(new Set());
  Object.entries(running).forEach(([t, r]) => { if (r) started.current.add(t); });
  const finish = (taskId: string) => {
    if (done.current.has(taskId) || !started.current.has(taskId)) return; // an old run shown again
    done.current.add(taskId);
    void api.agentTask(taskId).then(onFinished).catch(() => undefined);
  };

  const starts = useMemo(() => [
    { icon: BookOpenText, label: p.activePath ? "Explain this file" : "Explain this project", mode: "ask" as const, text: p.activePath ? `Explain @${p.activePath}: what it does and how it fits in.` : "Explain how this project is structured and where the main logic lives." },
    { icon: FlaskConical, label: "Write tests", mode: "agent" as const, text: p.activePath ? `Write tests for @${p.activePath} and make sure they pass.` : "Add tests for the most important untested code and make sure they pass." },
    { icon: ScanSearch, label: "Find bugs", mode: "review" as const, text: p.activePath ? `Review @${p.activePath} for bugs and security issues.` : "Review this project for bugs, security issues and missing tests." },
  ], [p.activePath]);

  return (
    <aside className="kide-agent" aria-label="Agent">
      <div className="kide-side-head">
        <span className="kagent-title" title={chat.title}>{chat.turns.length ? chat.title : "Agent"}</span>
        <div className="kide-side-actions">
          <button type="button" className="kicon" title="Earlier chats" aria-label="Earlier chats" aria-expanded={historyOpen} onClick={() => setHistoryOpen((v) => !v)}><History size={14} /></button>
          <button type="button" className="kicon" title="New chat" aria-label="New chat" onClick={newChat}><SquarePen size={14} /></button>
          <button type="button" className="kicon" title="Close agent" aria-label="Close agent" onClick={p.onClose}><X size={14} /></button>
        </div>
      </div>
      {historyOpen && (
        <div className="kagent-history">
          {chats.filter((c) => c.turns.length).length === 0 && <p className="ksc-none">Your chats about this project will be here.</p>}
          {chats.filter((c) => c.turns.length).map((c) => (
            <div key={c.id} className={c.id === chat.id ? "active" : ""}>
              <button type="button" onClick={() => { setId(c.id); setHistoryOpen(false); }}>{c.turns.some((t) => t.taskId && running[t.taskId]) && <span className="sb-pulse" />}<span>{c.title}</span><em>{new Date(c.at).toLocaleDateString()}</em></button>
              <button type="button" className="kicon" aria-label={`Remove ${c.title}`} onClick={() => setChats((all) => { const left = all.filter((x) => x.id !== c.id); const next = left.length ? left : [fresh()]; if (c.id === chat.id) setId(next[0].id); return next; })}><Trash2 size={12} /></button>
            </div>
          ))}
        </div>
      )}
      <div className="kide-agent-thread" ref={setThread}>
        {chat.turns.length ? (
          <div className="kagent-log" ref={setLog}>
            {chat.turns.map((t, i) => (
              <div key={t.taskId || i}>
                <YouMessage text={t.text} />
                {t.taskId ? <AgentTurn taskId={t.taskId} project={p.project || undefined} onRunning={setterFor(t.taskId)} onFinished={() => finish(t.taskId!)} />
                  : t.error ? <div className="kmsg-error" role="alert">{t.error} <button type="button" className="ksc-link" onClick={() => { setChats((all) => all.map((c) => (c.id === chat.id ? { ...c, turns: c.turns.filter((_, n) => n !== i) } : c))); setPrompt(t.text); focus(); }}>Try again</button></div>
                  : <div className="kmsg-note"><span className="sb-pulse" />Starting…</div>}
              </div>
            ))}
          </div>
        ) : (
          <div className="kide-agent-empty">
            <span className="kide-agent-empty-icon"><Bot size={18} aria-hidden /></span>
            <strong>Ask about this project or hand the agent a change.</strong>
            <p className="muted">It plans, edits across files, and runs your tests before it hands the change back. You review every change before it's kept.</p>
            <div className="kide-agent-starts">{starts.map((q) => <button key={q.label} type="button" onClick={() => { setMode(q.mode); setPrompt(q.text); focus(); }}><q.icon size={14} aria-hidden />{q.label}</button>)}</div>
          </div>
        )}
        <FollowLatest scroller={thread} content={log} pin={pin} />
      </div>
      {user?.plan === "free" && (mode === "agent" || mode === "debug") && (
        <p className="kagent-free">On Free, the agent reads and explains your code. <button type="button" className="ksc-link" onClick={() => nav("/pricing")}>Choose a plan</button> to have it make changes.</p>
      )}
      <div className="kide-composer">
        <AgentComposer
          mode={mode} onModeChange={setMode} modes={["ask", "plan", "agent", "debug", "review"]} modelId={p.modelId} onModelChange={p.onModel} models={p.models}
          value={prompt} onChange={setPrompt} onSubmit={() => send(prompt)} busy={starting} running={live} steerable
          onStop={() => { if (last?.taskId) void api.cancelTask(last.taskId).catch((e) => p.onError(friendlyError(e))); }}
          listening={listening} onVoiceToggle={toggleVoice} placeholder="Ask, plan or make a change…" permissionMode={permission} onPermissionModeChange={setPermissionMode}
          onOpenMcp={() => nav("/app/customize/tools")} onOpenSkills={() => nav("/app/customize/skills")} mentionFiles={p.files}
          contextChips={p.selection?.text ? [{ id: "sel", label: `${p.activePath?.split("/").pop()} · ${p.selection.text.split("\n").length} line${p.selection.text.includes("\n") ? "s" : ""}`, onRemove: p.onClearSelection }] : []}
          onAttachFiles={(files) => void (async () => {
            try {
              const uploaded: string[] = [];
              for (const file of Array.from(files)) uploaded.push((await api.uploadFile(file, p.projectId)).path);
              setPrompt(`${promptNow.current}${promptNow.current ? "\n" : ""}Attachments: ${uploaded.join(", ")}`);
            } catch (e) { p.onError(friendlyError(e)); }
          })()}
        />
      </div>
    </aside>
  );
});
export default AgentPane;
