import "../ide/monacoSetup";
import Editor, { DiffEditor } from "@monaco-editor/react";
import type { editor as MonacoEditor } from "monaco-editor";
import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  Bug,
  ChevronDown,
  Files,
  GitBranch,
  Package,
  Plus,
  RefreshCw,
  Search,
  Settings as SettingsIcon,
  Moon,
  Sun,
  Bot,
  FlaskConical,
  ScanSearch,
  BookOpenText,
} from "lucide-react";
import AgentActivity, { type ActivityEvent } from "../components/AgentActivity";
import AgentComposer, { type PermissionMode } from "../components/AgentComposer";
import ChatMarkdown from "../components/ChatMarkdown";
import ProjectPicker from "../components/ProjectPicker";
import { api, type AgentTask, type Project } from "../lib/api";
import { parseSlashInvokes } from "../lib/slash";
import CommandPalette, { type PaletteAction } from "../ide/CommandPalette";
import FileTreeView from "../ide/FileTreeView";
import { buildFileTree, parseAtMentions } from "../ide/fileTree";
import {
  applyThemeContributions,
  fetchExtensionCatalog,
  fetchInstalledExtensions,
  installExtension,
  setExtensionEnabled,
  type SakerExtension,
} from "../ide/extensions";
import ProblemsPanel, { type IdeProblem } from "../ide/ProblemsPanel";
import DebugPanel from "../ide/DebugPanel";
import TerminalPanel from "../ide/TerminalPanel";
import { sharedLspBridge } from "../ide/lspBridge";
import { useResizable } from "../ide/useResizable";
import { desktopListWorkspace, desktopSetWorkspaceRoot, isDesktopShell } from "../lib/desktop";
import { useTheme } from "../lib/theme";
import "../styles/ide.css";

type Tab = { path: string; content: string; dirty?: boolean };
type Activity = "files" | "search" | "git" | "repos" | "extensions" | "settings" | "diff";
type AgentMode = "ask" | "plan" | "agent" | "debug" | "review";
type BottomTab = "terminal" | "problems" | "output" | "debug";
type Environment = "this-pc" | "cloud";
type FileChange = {
  path: string;
  diff: string;
  tool?: string;
  ok?: boolean;
  checkpoint_task_id?: string;
  before?: string;
  after?: string;
  hunks?: Array<{ index: number; tag: string; before: string; after: string }>;
  rejectedHunks?: number[];
};

const MODE_PROMPTS: Record<AgentMode, string> = {
  ask: "ASK MODE (read-only). Answer using project context. Do not claim files were edited.",
  plan: "PLAN MODE. Produce a numbered implementation plan only. Do not edit files.",
  agent: "AGENT MODE. Use tools to inspect/edit/test. Only claim success when tools confirm it.",
  debug: "DEBUG MODE. Diagnose failures and apply minimal verified fixes via tools.",
  review: "REVIEW MODE (read-only). Inspect changes and risks. Do not modify files.",
};

const ACTIVITY_LABEL: Record<string, string> = { files: "Files", search: "Search", git: "Source control", repos: "Repositories", extensions: "Extensions", settings: "Settings", diff: "Changes" };
const MOD = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘" : "Ctrl";

export default function IdeWorkspace() {
  const { projectId = "" } = useParams();
  const nav = useNavigate();
  const { theme, toggle } = useTheme();
  const sidebar = useResizable("sidebar", 260, 180, 420);
  const agentPane = useResizable("agent", 360, 280, 560);
  const bottomPane = useResizable("bottom", 148, 96, 240);

  const [project, setProject] = useState<Project | null>(null);
  const [entries, setEntries] = useState<{ path: string; type: string }[]>([]);
  const [tabs, setTabs] = useState<Tab[]>([]);
  const [activePath, setActivePath] = useState<string | null>(null);
  const [activity, setActivity] = useState<Activity>("files");
  const [agentMode, setAgentMode] = useState<AgentMode>("agent");
  const [permissionMode, setPermissionMode] = useState<PermissionMode>("default");
  const [bottomTab, setBottomTab] = useState<BottomTab>("terminal");
  const [environment, setEnvironment] = useState<Environment>("this-pc");
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [agentOpen, setAgentOpen] = useState(true);
  const [bottomOpen, setBottomOpen] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [inlineOpen, setInlineOpen] = useState(false);
  const [inlineInstruction, setInlineInstruction] = useState("");
  const [fileChanges, setFileChanges] = useState<FileChange[]>([]);
  const [checkpoints, setCheckpoints] = useState<{ task_id: string; files?: string[]; updated_at?: string }[]>([]);
  const [cursor, setCursor] = useState({ line: 1, col: 1 });

  const [search, setSearch] = useState("");
  const [searchHits, setSearchHits] = useState<{ path: string; line: number; snippet: string }[]>([]);
  const [newPath, setNewPath] = useState("");
  const [createKind, setCreateKind] = useState<"file" | "folder" | null>(null);
  const [terminalOut, setTerminalOut] = useState("One-shot sandbox execute log\n");
  const [fleetSandboxId, setFleetSandboxId] = useState<string | null>(null);
  const [termCmd, setTermCmd] = useState("");
  const [pendingApproveCmd, setPendingApproveCmd] = useState<string | null>(null);
  const [pendingApproveTaskId, setPendingApproveTaskId] = useState<string | null>(null);
  const [problems, setProblems] = useState<IdeProblem[]>([
    { path: "", line: 1, severity: "info", message: "No problems detected." },
  ]);
  const [outputLog, setOutputLog] = useState("Ready.\n");
  const [debugLog, setDebugLog] = useState("Debug console ready.\n");
  const [modelId, setModelId] = useState("xai:grok-4.7");
  const [models, setModels] = useState<{ id: string; configured: boolean; name: string; popular?: boolean; tier?: string }[]>([]);
  const [prompt, setPrompt] = useState("");
  const [agentLog, setAgentLog] = useState("");
  const [selection, setSelection] = useState("");
  const [listening, setListening] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [extCatalog, setExtCatalog] = useState<SakerExtension[]>([]);
  const [extInstalled, setExtInstalled] = useState<SakerExtension[]>([]);
  const [gh, setGh] = useState<Record<string, unknown> | null>(null);
  const [repos, setRepos] = useState<{ full_name: string; default_branch: string; private: boolean }[]>([]);
  const [menuOpen, setMenuOpen] = useState<string | null>(null);
  const [agentStats, setAgentStats] = useState({ queued: 0, running: 0 });
  const [activityEvents, setActivityEvents] = useState<ActivityEvent[]>([]);
  const [gitStatus, setGitStatus] = useState<{
    is_repo: boolean;
    branch: string | null;
    staged: string[];
    unstaged: string[];
    untracked: string[];
    clean: boolean;
  } | null>(null);
  const [gitDiffText, setGitDiffText] = useState("");
  const [commitMsg, setCommitMsg] = useState("");
  const [gitLog, setGitLog] = useState<{ sha: string; author: string; when: string; subject: string }[]>([]);
  const [ghBranches, setGhBranches] = useState<{ name: string; sha?: string }[]>([]);
  const [ghIssues, setGhIssues] = useState<{ number: number; title: string; state: string; url?: string }[]>([]);
  const [lspStatus, setLspStatus] = useState("LSP idle");
  const [monacoReady, setMonacoReady] = useState(0);
  const [breakpoints, setBreakpoints] = useState<Record<string, number[]>>({});
  const [activeCheckpointId, setActiveCheckpointId] = useState<string | null>(null);
  const editorRef = useRef<MonacoEditor.IStandaloneCodeEditor | null>(null);
  const monacoRef = useRef<typeof import("monaco-editor") | null>(null);
  const bpDecorations = useRef<string[]>([]);
  const recognitionRef = useRef<{ stop: () => void } | null>(null);
  const changeTimer = useRef<number | null>(null);

  async function refreshGit() {
    try {
      const s = await api.gitStatus(projectId);
      setGitStatus(s);
      if (s.is_repo) {
        const d = await api.gitDiff(projectId, false);
        setGitDiffText(d.diff || "");
        const log = await api.gitLog(projectId);
        setGitLog(log.commits || []);
      } else {
        setGitDiffText("");
        setGitLog([]);
      }
    } catch (e) {
      setGitStatus(null);
      setError(e instanceof Error ? e.message : "Git status failed");
    }
  }

  const activeTab = useMemo(() => tabs.find((t) => t.path === activePath) || null, [tabs, activePath]);
  const tree = useMemo(() => buildFileTree(entries), [entries]);
  const mentions = useMemo(() => parseAtMentions(prompt), [prompt]);

  const layoutStyle = {
    ["--kide-sidebar" as string]: sidebarOpen ? `${sidebar.size}px` : "0px",
    ["--kide-agent" as string]: agentOpen ? `${agentPane.size}px` : "0px",
    ["--kide-bottom" as string]: bottomOpen ? `${bottomPane.size}px` : "0px",
  } as React.CSSProperties;

  async function loadTree() {
    const res = await api.fileTree(projectId);
    setEntries(res.entries);
  }

  async function refreshCheckpoints() {
    try {
      const res = await api.checkpoints(projectId);
      setCheckpoints(res.checkpoints);
    } catch {
      setCheckpoints([]);
    }
  }

  useEffect(() => {
    void api.project(projectId).then(setProject).catch((e) => setError(e.message));
    void loadTree().catch((e) => setError(e.message));
    void api.models().then((m) => {
      setModels(m.models);
      const preferred = m.models.find((x) => x.popular && x.configured) || m.models.find((x) => x.configured);
      if (preferred) setModelId(preferred.id);
    });
    void api.cloudStatus().then((c) => setAgentStats({ queued: 0, running: c.running_tasks })).catch(() => undefined);
    void api.githubStatus().then(setGh).catch(() => setGh(null));
    void refreshCheckpoints();
    void api.sandbox().then((s) => setTerminalOut((t) => t + `[sandbox] ${String(s.message || "")}\n`));
    void (async () => {
      try {
        const [catalog, installed] = await Promise.all([fetchExtensionCatalog(), fetchInstalledExtensions()]);
        setExtCatalog(catalog);
        setExtInstalled(installed.extensions);
        applyThemeContributions(installed.runtime);
      } catch {
        /* extension host optional at boot */
      }
    })();
    return () => {
      void sharedLspBridge.stop();
    };
  }, [projectId]);

  useEffect(() => {
    const monaco = monacoRef.current;
    const tab = tabs.find((t) => t.path === activePath);
    if (!monaco || !tab || !projectId) return;
    void sharedLspBridge
      .start(projectId, tab.path, tab.content, monaco, setProblems)
      .then((lang) => setLspStatus(`LSP ${lang}`))
      .catch((err) => setLspStatus(err instanceof Error ? err.message : "LSP unavailable"));
  }, [activePath, projectId, monacoReady]);

  useEffect(() => {
    const monaco = monacoRef.current;
    if (!monaco || !projectId || !monacoReady) return;
    let timer: number | undefined;
    let lastPrefix = "";
    const disposable = monaco.languages.registerInlineCompletionsProvider({ pattern: "**/*" }, {
      disposeInlineCompletions: () => undefined,
      provideInlineCompletions: async (model, position) => {
        const offset = model.getOffsetAt(position);
        const full = model.getValue();
        const prefix = full.slice(Math.max(0, offset - 4000), offset);
        const suffix = full.slice(offset, offset + 2000);
        if (prefix.trim().length < 8) return { items: [] };
        if (prefix === lastPrefix) return { items: [] };
        lastPrefix = prefix;
        const path = model.uri.path.replace(/^\//, "") || activePath || "file";
        try {
          const res = await new Promise<{ insert: string } | null>((resolve) => {
            if (timer) window.clearTimeout(timer);
            timer = window.setTimeout(() => {
              void api
                .inlineComplete({ project_id: projectId, path, prefix, suffix, model_id: modelId })
                .then((r) => resolve(r))
                .catch(() => resolve(null));
            }, 450);
          });
          const insert = (res?.insert || "").trimEnd();
          if (!insert) return { items: [] };
          return {
            items: [
              {
                insertText: insert,
                range: {
                  startLineNumber: position.lineNumber,
                  startColumn: position.column,
                  endLineNumber: position.lineNumber,
                  endColumn: position.column,
                },
              },
            ],
          };
        } catch {
          return { items: [] };
        }
      },
    });
    return () => {
      if (timer) window.clearTimeout(timer);
      disposable.dispose();
    };
  }, [projectId, monacoReady, modelId, activePath]);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const meta = e.ctrlKey || e.metaKey;
      if (meta && e.key.toLowerCase() === "s") {
        e.preventDefault();
        void save();
      }
      if (meta && e.key.toLowerCase() === "p") {
        e.preventDefault();
        setPaletteOpen(true);
      }
      if (meta && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setInlineOpen(true);
      }
      if (meta && e.key.toLowerCase() === "b") {
        e.preventDefault();
        setSidebarOpen((v) => !v);
      }
      if (meta && e.key.toLowerCase() === "j") {
        e.preventDefault();
        setBottomOpen((v) => !v);
      }
      if (meta && e.key.toLowerCase() === "l") {
        e.preventDefault();
        setAgentOpen(true);
        window.setTimeout(() => document.querySelector<HTMLTextAreaElement>(".kide-composer textarea")?.focus(), 0);
      }
      if (e.key === "Escape") {
        setPaletteOpen(false);
        setInlineOpen(false);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  async function openFile(path: string) {
    const file = await api.readFile(projectId, path);
    setTabs((prev) => (prev.some((t) => t.path === path) ? prev : [...prev, { path, content: file.content }]));
    setActivePath(path);
  }

  function closeTab(path: string) {
    setTabs((prev) => {
      const next = prev.filter((t) => t.path !== path);
      if (activePath === path) setActivePath(next.at(-1)?.path || null);
      return next;
    });
  }

  async function save() {
    if (!activeTab) return;
    await api.writeFile(projectId, activeTab.path, activeTab.content);
    setTabs((prev) => prev.map((t) => (t.path === activeTab.path ? { ...t, dirty: false } : t)));
    sharedLspBridge.didSave(activeTab.path, activeTab.content);
    setProblems((d) =>
      [{ path: activeTab.path, line: 1, severity: "info", message: `Saved ${activeTab.path}` }, ...d].slice(0, 40),
    );
  }

  async function createEntry(e: FormEvent) {
    e.preventDefault();
    if (!createKind || !newPath.trim()) return;
    const path = newPath.trim().replace(/\\/g, "/");
    if (createKind === "folder") await api.mkdir(projectId, path);
    else await api.writeFile(projectId, path, "");
    setCreateKind(null);
    setNewPath("");
    await loadTree();
    if (createKind === "file") await openFile(path);
  }

  async function runTerminal(command: string, approved = false) {
    setTerminalOut((t) => t + `\n$ ${command}\n`);
    if (environment === "cloud" && !fleetSandboxId) {
      try {
        const s = await api.provisionSandbox(projectId);
        setFleetSandboxId(s.id);
        setTerminalOut((t) => t + `[fleet] provisioned ${s.id} (${s.status})\n`);
      } catch (e) {
        setTerminalOut(
          (t) =>
            t +
            `[blocked] Cloud sandbox unavailable: ${e instanceof Error ? e.message : String(e)}. Use the Terminal PTY tab or switch to This PC.\n`,
        );
        return;
      }
    }
    const res = await api.execute(projectId, command, approved);
    if (res.blocked) {
      setTerminalOut((t) => t + `[blocked] ${res.reason}\n`);
      if ((res.reason || "").toLowerCase().includes("approval")) {
        setPendingApproveTaskId(null);
        setPendingApproveCmd(command);
      }
      return;
    }
    setPendingApproveCmd(null);
    setPendingApproveTaskId(null);
    setTerminalOut((t) => t + (res.stdout || "") + (res.stderr || "") + `\n[exit ${res.exit_code}]\n`);
  }

  function markAwaitingApproval(taskId: string, pendingCommand?: string) {
    setPendingApproveTaskId(taskId);
    if (pendingCommand) setPendingApproveCmd(pendingCommand);
    setBottomTab("terminal");
  }

  async function approvePending() {
    if (pendingApproveTaskId) {
      const tid = pendingApproveTaskId;
      const cmd = pendingApproveCmd;
      setPendingApproveCmd(null);
      setPendingApproveTaskId(null);
      setBusy(true);
      try {
        await api.approveTask(tid, true);
        setAgentLog((l) => l + `[approval] resumed cloud task ${tid}${cmd ? ` (${cmd})` : ""}\n`);
        for (let i = 0; i < 90; i++) {
          await new Promise((r) => setTimeout(r, 1000));
          const latest = await api.agentTask(tid);
          const ev = await api.agentEvents(tid);
          setActivityEvents(ev);
          collectChanges(latest);
          if (latest.status === "awaiting_approval") {
            const pending = String((latest.result as { pending_command?: string })?.pending_command || "");
            markAwaitingApproval(tid, pending || undefined);
            break;
          }
          if (["completed", "failed", "cancelled", "paused"].includes(latest.status)) {
            setAgentLog((l) => l + JSON.stringify(latest.result || { error: latest.error }, null, 2).slice(0, 2500) + "\n");
            break;
          }
        }
        await loadTree();
        await refreshCheckpoints();
        if (activePath) await openFile(activePath);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Approval failed");
      } finally {
        setBusy(false);
      }
      return;
    }
    if (pendingApproveCmd) void runTerminal(pendingApproveCmd, true);
  }

  async function rejectPending() {
    if (!pendingApproveTaskId) {
      setPendingApproveCmd(null);
      return;
    }
    const tid = pendingApproveTaskId;
    setPendingApproveCmd(null);
    setPendingApproveTaskId(null);
    try {
      await api.approveTask(tid, false, "rejected");
      setAgentLog((l) => l + `[approval] rejected cloud task ${tid}\n`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reject failed");
    }
  }

  function collectChanges(task: AgentTask) {
    const checkpointId = String((task.result as { checkpoint_task_id?: string } | undefined)?.checkpoint_task_id || task.id);
    const raw = (task.result?.file_changes as FileChange[] | undefined) || [];
    const changes = raw.map((c) => ({
      ...c,
      checkpoint_task_id: c.checkpoint_task_id || checkpointId,
      rejectedHunks: c.rejectedHunks || [],
    }));
    if (changes.length) {
      setActiveCheckpointId(checkpointId);
      setFileChanges(changes);
      setActivity("diff");
      setSidebarOpen(true);
    }
  }

  async function runIdeAgent() {
    if (!prompt.trim()) return;
    setBusy(true);
    setError("");
    const userText = prompt.trim();
    const stamped = `${MODE_PROMPTS[agentMode]}\n\nUser request:\n${userText}`;
    setAgentLog((l) => l + `\n[${agentMode}] ${userText}\n`);
    try {
      // Shared agent engine for all IDE modes (no weaker sidebar chatbot).
      const task = await api.createAgentTask({
        project_id: projectId,
        goal: stamped,
        model_id: modelId,
        surface: "ide",
        approve_dangerous: permissionMode === "yolo",
        context: {
          open_files: tabs.map((t) => t.path),
          selection,
          active_file: activePath,
          mode: agentMode,
          permission_mode: permissionMode,
          environment,
          mentions: mentions.length ? mentions : parseAtMentions(userText),
          skills: parseSlashInvokes(userText),
        },
      });
      setAgentLog((l) => l + `queued cloud task ${task.id} (status=${task.status}). Continues if you close this tab.\n`);
      setAgentStats((s) => ({ ...s, queued: s.queued + 1 }));
      let usedSse = false;
      try {
        usedSse = await new Promise<boolean>((resolve) => {
          const es = new EventSource(api.agentEventsStreamUrl(task.id), { withCredentials: true } as EventSourceInit);
          let saw = false;
          const timer = window.setTimeout(() => { es.close(); resolve(saw); }, 90_000);
          es.onmessage = (msg) => {
            saw = true;
            try {
              const data = JSON.parse(msg.data) as { type: string; kind?: string; payload?: Record<string, unknown>; status?: string; id?: string; created_at?: string };
              if (data.type === "event" && data.kind) {
                setActivityEvents((prev) => [...prev, { id: data.id, kind: data.kind!, payload: data.payload || {}, created_at: data.created_at }]);
                if (data.kind === "assistant_delta" && data.payload?.text) {
                  setAgentLog((l) => l + String(data.payload?.text || ""));
                } else if (data.kind === "file_change" && data.payload) {
                  const path = String(data.payload.path || "");
                  const diff = String(data.payload.diff || "");
                  const before = data.payload.before != null ? String(data.payload.before) : undefined;
                  const after = data.payload.after != null ? String(data.payload.after) : undefined;
                  const hunks = Array.isArray(data.payload.hunks)
                    ? (data.payload.hunks as FileChange["hunks"])
                    : undefined;
                  if (path) {
                    setFileChanges((prev) => [
                      ...prev.slice(-40),
                      { path, diff, before, after, hunks, checkpoint_task_id: String(data.payload?.checkpoint_task_id || task.id), rejectedHunks: [] },
                    ]);
                    setActivity("diff");
                    setSidebarOpen(true);
                  }
                } else if (data.kind === "awaiting_approval") {
                  const cmd = String(data.payload?.command || "");
                  markAwaitingApproval(task.id, cmd || undefined);
                  setAgentLog((l) => l + `[awaiting_approval] ${cmd || "command"}\n`);
                } else {
                  setAgentLog((l) => l + `[event] ${data.kind}\n`);
                }
              }
              if (data.type === "status" && data.status) {
                setAgentLog((l) => l + `[status] ${data.status}\n`);
                if (data.status === "awaiting_approval") markAwaitingApproval(task.id);
              }
              if (data.type === "done") {
                window.clearTimeout(timer);
                es.close();
                resolve(true);
              }
            } catch {
              /* ignore */
            }
          };
          es.onerror = () => { window.clearTimeout(timer); es.close(); resolve(saw); };
        });
      } catch {
        usedSse = false;
      }
      if (!usedSse) {
        for (let i = 0; i < 90; i++) {
          await new Promise((r) => setTimeout(r, 1000));
          const latest = await api.agentTask(task.id);
          const ev = await api.agentEvents(task.id);
          setActivityEvents(ev);
          const last = ev[ev.length - 1];
          if (last) setAgentLog((l) => l + `[${latest.status}] ${last.kind}\n`);
          collectChanges(latest);
          if (latest.status === "awaiting_approval") {
            const pending = String((latest.result as { pending_command?: string })?.pending_command || "");
            markAwaitingApproval(task.id, pending || undefined);
            break;
          }
          if (["completed", "failed", "cancelled", "paused"].includes(latest.status)) {
            setAgentLog((l) => l + JSON.stringify(latest.result || { error: latest.error }, null, 2).slice(0, 2500) + "\n");
            break;
          }
        }
      } else {
        const latest = await api.agentTask(task.id);
        collectChanges(latest);
        if (latest.status === "awaiting_approval") {
          const pending = String((latest.result as { pending_command?: string })?.pending_command || "");
          markAwaitingApproval(task.id, pending || undefined);
        }
        setAgentLog((l) => l + JSON.stringify(latest.result || { error: latest.error, status: latest.status }, null, 2).slice(0, 2500) + "\n");
      }
      await loadTree();
      await refreshCheckpoints();
      if (activePath) await openFile(activePath);
      setPrompt("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Agent failed");
    } finally {
      setBusy(false);
    }
  }

  async function runInlineEdit(apply: boolean) {
    if (!activePath || !inlineInstruction.trim()) return;
    setBusy(true);
    try {
      const res = await api.inlineEdit({
        project_id: projectId,
        path: activePath,
        instruction: inlineInstruction,
        selection: selection || undefined,
        model_id: modelId,
        apply,
      });
      setFileChanges([
        {
          path: res.path,
          diff: res.diff,
          tool: "inline_edit",
          ok: true,
          before: res.before,
          after: res.after,
          checkpoint_task_id: res.checkpoint_task_id || undefined,
          hunks: res.hunks,
          rejectedHunks: [],
        },
      ]);
      if (res.checkpoint_task_id) setActiveCheckpointId(res.checkpoint_task_id);
      setActivity("diff");
      setSidebarOpen(true);
      setAgentLog((l) => l + `\n[inline] ${apply ? "applied" : "proposed"} ${res.path}\n${res.diff.slice(0, 1200)}\n`);
      if (apply) {
        await openFile(activePath);
        setInlineOpen(false);
        setInlineInstruction("");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Inline edit failed");
    } finally {
      setBusy(false);
    }
  }

  function toggleVoice() {
    const w = window as unknown as {
      SpeechRecognition?: new () => SpeechRec;
      webkitSpeechRecognition?: new () => SpeechRec;
    };
    const SR = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (!SR) {
      setError("Voice unavailable in this browser");
      return;
    }
    if (listening && recognitionRef.current) {
      recognitionRef.current.stop();
      setListening(false);
      return;
    }
    const rec = new SR();
    rec.continuous = false;
    rec.interimResults = true;
    rec.onresult = (ev) => {
      let text = "";
      for (let i = ev.resultIndex; i < ev.results.length; i++) text += ev.results[i][0].transcript;
      setPrompt((p) => (p ? `${p} ${text}` : text));
    };
    rec.onend = () => setListening(false);
    recognitionRef.current = rec;
    setListening(true);
    rec.start();
  }

  const paletteActions: PaletteAction[] = [
    { id: "save", label: "File: Save", hint: "Ctrl/Cmd+S", run: () => void save() },
    { id: "new-file", label: "File: New File", run: () => { setActivity("files"); setCreateKind("file"); setSidebarOpen(true); } },
    { id: "new-folder", label: "File: New Folder", run: () => { setActivity("files"); setCreateKind("folder"); setSidebarOpen(true); } },
    {
      id: "format",
      label: "Edit: Format Document",
      hint: "LSP",
      run: () => {
        const ed = editorRef.current;
        if (!ed) return;
        void ed.getAction("editor.action.formatDocument")?.run();
      },
    },
    {
      id: "rename-symbol",
      label: "Edit: Rename Symbol",
      hint: "F2 / LSP",
      run: () => {
        const ed = editorRef.current;
        if (!ed) return;
        void ed.getAction("editor.action.rename")?.run();
      },
    },
    {
      id: "open-local-folder",
      label: "File: Open Local Folder (Desktop)",
      run: () => {
        if (!isDesktopShell()) {
          setError("Open Local Folder requires Saker Code Desktop");
          return;
        }
        const path = window.prompt("Absolute workspace folder path");
        if (!path) return;
        void desktopSetWorkspaceRoot(path)
          .then(() => desktopListWorkspace())
          .then((entries) => {
            setEntries(entries.map((e) => ({ path: e.path, type: e.entry_type === "dir" ? "dir" : "file" })));
            setEnvironment("this-pc");
            setOutputLog((o) => o + `Opened local folder ${path}\n`);
          })
          .catch((e) => setError(e instanceof Error ? e.message : String(e)));
      },
    },
    { id: "inline", label: "AI: Inline Edit", hint: "Ctrl/Cmd+K", run: () => setInlineOpen(true) },
    { id: "toggle-sidebar", label: "View: Toggle Sidebar", run: () => setSidebarOpen((v) => !v) },
    { id: "toggle-agent", label: "View: Toggle Agent", run: () => setAgentOpen((v) => !v) },
    { id: "toggle-panel", label: "View: Toggle Bottom Panel", run: () => setBottomOpen((v) => !v) },
    { id: "theme", label: "Preferences: Toggle Theme", run: () => toggle() },
    { id: "diff", label: "Review: Open Diffs", run: () => { setActivity("diff"); setSidebarOpen(true); } },
    { id: "agent-mode", label: "Agent: Switch to Agent Mode", run: () => { setAgentMode("agent"); setAgentOpen(true); } },
    { id: "ask-mode", label: "Agent: Switch to Ask Mode", run: () => { setAgentMode("ask"); setAgentOpen(true); } },
    { id: "plan-mode", label: "Agent: Switch to Plan Mode", run: () => { setAgentMode("plan"); setAgentOpen(true); } },
    { id: "debug-mode", label: "Agent: Switch to Debug Mode", run: () => { setAgentMode("debug"); setAgentOpen(true); } },
    ...filesQuickActions(),
  ];

  function filesQuickActions(): PaletteAction[] {
    return entries
      .filter((e) => e.type === "file")
      .slice(0, 40)
      .map((f) => ({ id: `open:${f.path}`, label: `Open: ${f.path}`, run: () => void openFile(f.path) }));
  }

  const menuItems: { id: string; label: string; actions: { label: string; run: () => void }[] }[] = [
    {
      id: "file",
      label: "File",
      actions: [
        { label: "Open Project…", run: () => { setBottomOpen(false); setPickerOpen(true); } },
        {
          label: "Open Local Folder…",
          run: () => {
            if (!isDesktopShell()) {
              setError("Requires Saker Code Desktop");
              return;
            }
            const path = window.prompt("Absolute workspace folder path");
            if (!path) return;
            void desktopSetWorkspaceRoot(path)
              .then(() => desktopListWorkspace())
              .then((entries) => {
                setEntries(entries.map((e) => ({ path: e.path, type: e.entry_type === "dir" ? "dir" : "file" })));
                setEnvironment("this-pc");
              })
              .catch((e) => setError(e instanceof Error ? e.message : String(e)));
          },
        },
        { label: "New File", run: () => { setBottomOpen(false); setCreateKind("file"); setActivity("files"); setSidebarOpen(true); } },
        { label: "New Folder", run: () => { setBottomOpen(false); setCreateKind("folder"); setActivity("files"); setSidebarOpen(true); } },
        { label: "Save", run: () => void save() },
      ],
    },
    {
      id: "edit",
      label: "Edit",
      actions: [
        { label: "Inline Edit…", run: () => { setBottomOpen(false); setInlineOpen(true); } },
        { label: "Format Document", run: () => void editorRef.current?.getAction("editor.action.formatDocument")?.run() },
        { label: "Rename Symbol", run: () => void editorRef.current?.getAction("editor.action.rename")?.run() },
        { label: "Toggle Theme", run: () => toggle() },
      ],
    },
    {
      id: "selection",
      label: "Selection",
      actions: [
        { label: "Add to Agent", run: () => { setPrompt((p) => p + (selection ? `\n\nSelected:\n${selection}` : "")); setAgentOpen(true); } },
      ],
    },
    {
      id: "view",
      label: "View",
      actions: [
        { label: "Toggle Sidebar", run: () => setSidebarOpen((v) => !v) },
        { label: "Toggle Agent", run: () => setAgentOpen((v) => !v) },
        { label: "Toggle Panel", run: () => setBottomOpen((v) => !v) },
      ],
    },
    {
      id: "go",
      label: "Go",
      actions: [
        { label: "Go to File…", run: () => setPaletteOpen(true) },
        { label: "Agents Window", run: () => nav("/app") },
      ],
    },
    {
      id: "run",
      label: "Run",
      actions: [
        { label: "Focus Terminal", run: () => { bottomPane.setSize(148); setBottomTab("terminal"); setBottomOpen(true); } },
        { label: "Queue Agent", run: () => { setAgentMode("agent"); setAgentOpen(true); } },
      ],
    },
    {
      id: "terminal",
      label: "Terminal",
      actions: [
        {
          label: "Toggle Terminal",
          run: () => {
            if (bottomOpen && bottomTab === "terminal") setBottomOpen(false);
            else {
              bottomPane.setSize(148);
              setBottomTab("terminal");
              setBottomOpen(true);
            }
          },
        },
        {
          label: "New Terminal",
          run: () => {
            bottomPane.setSize(148);
            setBottomTab("terminal");
            setBottomOpen(true);
            setTerminalOut("Saker Code IDE Terminal\n— new session —\n");
          },
        },
      ],
    },
    {
      id: "help",
      label: "Help",
      actions: [
        { label: "Documentation", run: () => { window.location.href = "/documentation"; } },
        { label: "Command Palette", run: () => setPaletteOpen(true) },
      ],
    },
  ];

  return (
    <div className="kide" style={layoutStyle}>
      <div className="kide-titlebar">
        <Link className="kide-brand" to="/app" title="Agents Window">
          Saker Code
        </Link>
        <button type="button" className="kide-agents-btn" onClick={() => nav("/app")} title="Open Agents Window">
          Agents
        </button>
        <button type="button" className="kide-project-btn" onClick={() => setPickerOpen(true)} title="Switch project / repo">
          <span>{project?.name || "Select project"}</span>
          <ChevronDown size={12} />
        </button>
        <nav className="kide-menubar" onMouseLeave={() => setMenuOpen(null)}>
          {menuItems.map((m) => (
            <div key={m.id} className="kide-menu">
              <button
                type="button"
                className={menuOpen === m.id ? "active" : ""}
                onClick={() => setMenuOpen(menuOpen === m.id ? null : m.id)}
                onMouseEnter={() => {
                  if (menuOpen) setMenuOpen(m.id);
                }}
              >
                {m.label}
              </button>
              {menuOpen === m.id && (
                <div className="kide-menu-drop">
                  {m.actions.map((a) => (
                    <button
                      key={a.label}
                      type="button"
                      onClick={() => {
                        setMenuOpen(null);
                        a.run();
                      }}
                    >
                      {a.label}
                    </button>
                  ))}
                </div>
              )}
            </div>
          ))}
        </nav>
        <div className="kide-env">
          <button
            type="button"
            className="icon-btn"
            title="New file"
            onClick={() => {
              setCreateKind("file");
              setActivity("files");
              setSidebarOpen(true);
              setBottomOpen(false);
            }}
          >
            <Plus size={14} />
          </button>
          <button type="button" className="icon-btn" onClick={toggle} title={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
                  aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}>
            {theme === "dark" ? <Sun size={14} /> : <Moon size={14} />}
          </button>
        </div>
      </div>

      <ProjectPicker
        open={pickerOpen}
        onClose={() => setPickerOpen(false)}
        title="Open project or repo"
        onSelect={(p) => nav(`/app/ide/${p.id}`)}
      />

      <div className="kide-body">
      <nav className="kide-activity">
        {(
          [
            ["files", Files],
            ["search", Search],
            ["git", GitBranch],
            ["extensions", Package],
          ] as [Activity, typeof Files][]
        ).map(([id, Icon]) => (
          <button
            key={id}
            className={activity === id ? "active" : ""}
            title={id}
            onClick={() => {
              setActivity(id);
              setSidebarOpen(true);
              if (id === "git") void refreshGit();
            }}
          >
            <Icon size={16} />
          </button>
        ))}
        <div className="spacer" />
        <button
          className={activity === "settings" ? "active" : ""}
          title="settings"
          onClick={() => {
            setActivity("settings");
            setSidebarOpen(true);
          }}
        >
          <SettingsIcon size={16} />
        </button>
      </nav>

      {sidebarOpen && (
        <>
          <aside className="kide-sidebar">
            <div className="kide-side-head">
              <span>{ACTIVITY_LABEL[activity] ?? activity}</span>
              {activity === "files" && (
                <div className="kide-side-actions">
                  <button type="button" title="New file" onClick={() => setCreateKind("file")}><Plus size={14} /></button>
                  <button type="button" title="New folder" onClick={() => setCreateKind("folder")}><Files size={14} /></button>
                  <button onClick={() => void loadTree()}>↻</button>
                </div>
              )}
            </div>
            {createKind && activity === "files" && (
              <form className="kide-inline-form" onSubmit={createEntry}>
                <input autoFocus placeholder={createKind === "folder" ? "folder/path" : "file/path.ts"} value={newPath} onChange={(e) => setNewPath(e.target.value)} />
                <button className="primary" type="submit">Create {createKind}</button>
              </form>
            )}
            {error && <div className="kide-error">{error}</div>}
            <div className="kide-side-body">
              {activity === "files" && (
                <>
                  <div className="kide-tree-dir">{project?.name || "Project"}</div>
                  <FileTreeView
                    nodes={tree}
                    activePath={activePath}
                    onOpen={(p) => void openFile(p)}
                    onRename={(path) => {
                      const next = window.prompt("Rename to", path);
                      if (!next || next === path) return;
                      void api
                        .renamePath(projectId, path, next)
                        .then(async () => {
                          await loadTree();
                          setTabs((prev) => prev.map((t) => (t.path === path ? { ...t, path: next } : t)));
                          if (activePath === path) setActivePath(next);
                        })
                        .catch((e) => setError(e.message));
                    }}
                    onDelete={(path) => {
                      if (!window.confirm(`Delete ${path}?`)) return;
                      void api
                        .deletePath(projectId, path)
                        .then(async () => {
                          await loadTree();
                          setTabs((prev) => prev.filter((t) => t.path !== path));
                          if (activePath === path) setActivePath(null);
                        })
                        .catch((e) => setError(e.message));
                    }}
                  />
                </>
              )}
              {activity === "search" && (
                <>
                  <form className="kide-inline-form" onSubmit={(e) => { e.preventDefault(); void api.searchFiles(projectId, search).then((r) => setSearchHits(r.hits)); }}>
                    <input placeholder="Search" value={search} onChange={(e) => setSearch(e.target.value)} />
                    <button className="primary" type="submit">Search</button>
                  </form>
                  {searchHits.map((h, i) => (
                    <button key={`${h.path}-${i}`} className="kide-tree-item" onClick={() => void openFile(h.path)}>{h.path}:{h.line}</button>
                  ))}
                </>
              )}
              {activity === "git" && (
                <div className="kide-card-list">
                  <div className="kide-card">
                    <div className="cta-row" style={{ marginTop: 0 }}>
                      <h4 style={{ margin: 0, flex: 1 }}>Source control</h4>
                      <button type="button" onClick={() => void refreshGit()}>Refresh</button>
                    </div>
                    {!gitStatus?.is_repo ? (
                      <>
                        <p className="muted">No git repo in this workspace yet.</p>
                        <button className="primary" type="button" onClick={() => void api.gitInit(projectId).then(refreshGit).catch((e) => setError(e.message))}>Initialize repository</button>
                      </>
                    ) : (
                      <>
                        <p className="muted">Branch · {gitStatus.branch}{gitStatus.clean ? " · clean" : ""}</p>
                        <h4>Staged</h4>
                        {gitStatus.staged.length === 0 && <p className="muted">None</p>}
                        {gitStatus.staged.map((f) => <div key={`s-${f}`}>{f}</div>)}
                        <h4>Unstaged</h4>
                        {gitStatus.unstaged.length === 0 && <p className="muted">None</p>}
                        {gitStatus.unstaged.map((f) => <div key={`u-${f}`}>{f}</div>)}
                        <h4>Untracked</h4>
                        {gitStatus.untracked.length === 0 && <p className="muted">None</p>}
                        {gitStatus.untracked.map((f) => <div key={`t-${f}`}>{f}</div>)}
                        <div className="cta-row">
                          <button className="primary" type="button" onClick={() => void api.gitAdd(projectId).then(refreshGit).catch((e) => setError(e.message))}>Stage all</button>
                          <button type="button" onClick={() => void api.gitDiff(projectId, true).then((d) => setGitDiffText(d.diff)).catch((e) => setError(e.message))}>Staged diff</button>
                        </div>
                        <textarea rows={2} placeholder="Commit message" value={commitMsg} onChange={(e) => setCommitMsg(e.target.value)} />
                        <button
                          className="primary"
                          type="button"
                          disabled={!commitMsg.trim()}
                          onClick={() => void api.gitCommit(projectId, commitMsg).then(() => { setCommitMsg(""); return refreshGit(); }).catch((e) => setError(e.message))}
                        >
                          Commit
                        </button>
                        {gitDiffText && <pre className="kide-diff">{gitDiffText.slice(0, 4000)}</pre>}
                      </>
                    )}
                  </div>
                  <div className="kide-card">
                    <h4>GitHub remote</h4>
                    <p className="muted">{project?.github_repo || "Not linked — import a repo from Repos"}</p>
                    {project?.github_repo && (
                      <>
                        <div className="cta-row">
                          <button
                            className="primary"
                            type="button"
                            disabled={!commitMsg.trim()}
                            onClick={() =>
                              void api
                                .githubCommit(projectId, commitMsg || "Update from Saker Code IDE")
                                .then((r) => {
                                  setOutputLog((o) => o + `pushed ${r.sha.slice(0, 7)} → ${r.branch}\n${r.url}\n`);
                                  setCommitMsg("");
                                })
                                .catch((e) => setError(e.message))
                            }
                          >
                            Commit &amp; push
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              void api
                                .githubBranches(projectId)
                                .then((r) => setGhBranches(r.branches || []))
                                .catch((e) => setError(e.message))
                            }
                          >
                            Branches
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              void api
                                .githubIssues(projectId)
                                .then((r) => setGhIssues(r.issues || []))
                                .catch((e) => setError(e.message))
                            }
                          >
                            Issues
                          </button>
                        </div>
                        {ghBranches.length > 0 && (
                          <ul style={{ margin: "0.5rem 0", paddingLeft: "1.1rem", fontSize: 12 }}>
                            {ghBranches.slice(0, 12).map((b) => (
                              <li key={b.name}>{b.name}{b.sha ? ` · ${b.sha.slice(0, 7)}` : ""}</li>
                            ))}
                          </ul>
                        )}
                        {ghIssues.length > 0 && (
                          <ul style={{ margin: "0.5rem 0", paddingLeft: "1.1rem", fontSize: 12 }}>
                            {ghIssues.slice(0, 12).map((iss) => (
                              <li key={iss.number}>
                                #{iss.number} {iss.title} ({iss.state})
                              </li>
                            ))}
                          </ul>
                        )}
                        <div className="cta-row" style={{ marginTop: 8 }}>
                          <button
                            type="button"
                            onClick={() => {
                              const name = window.prompt("New branch name");
                              if (!name) return;
                              void api
                                .githubCreateBranch(projectId, name)
                                .then((r) => setOutputLog((o) => o + `branch ${r.name} created\n`))
                                .catch((e) => setError(e.message));
                            }}
                          >
                            New branch
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              const title = window.prompt("Issue title");
                              if (!title) return;
                              void api
                                .githubCreateIssue(projectId, title)
                                .then((r) => setOutputLog((o) => o + `issue #${r.number} ${r.url || ""}\n`))
                                .catch((e) => setError(e.message));
                            }}
                          >
                            New issue
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              const title = window.prompt("PR title", "Saker Code changes");
                              if (!title) return;
                              const head = window.prompt("Head branch", project?.github_branch || "main");
                              void api
                                .githubCreatePr(projectId, title, "", head || undefined)
                                .then((r) => setOutputLog((o) => o + `PR #${r.number} ${r.url || ""}\n`))
                                .catch((e) => setError(e.message));
                            }}
                          >
                            Create PR
                          </button>
                        </div>
                      </>
                    )}
                  </div>
                  <div className="kide-card">
                    <h4>Unsaved editor buffers</h4>
                    {tabs.filter((t) => t.dirty).map((t) => <div key={t.path}>M {t.path}</div>)}
                    {!tabs.some((t) => t.dirty) && <p className="muted">No unsaved edits</p>}
                  </div>
                  <div className="kide-card">
                    <h4>History</h4>
                    {gitLog.slice(0, 8).map((c) => (
                      <div key={c.sha} className="muted" style={{ marginBottom: "0.35rem" }}>
                        <strong style={{ color: "var(--text)" }}>{c.subject}</strong>
                        <div>{c.sha.slice(0, 7)} · {c.author} · {c.when}</div>
                      </div>
                    ))}
                    {gitLog.length === 0 && <p className="muted">No commits yet</p>}
                  </div>
                  <div className="kide-card">
                    <h4>Checkpoints</h4>
                    {checkpoints.slice(0, 8).map((c) => (
                      <div key={c.task_id} style={{ marginBottom: "0.4rem" }}>
                        <div className="muted">{c.task_id.slice(0, 8)} · {(c.files || []).length} files</div>
                        <button onClick={() => void api.restoreCheckpoint(projectId, c.task_id).then(async () => { await loadTree(); if (activePath) await openFile(activePath); setOutputLog((o) => o + `restored checkpoint ${c.task_id}\n`); })}>Restore</button>
                      </div>
                    ))}
                  </div>
                </div>
              )}
              {activity === "diff" && (
                <div className="kide-card-list">
                  {fileChanges.length === 0 && <p className="muted" style={{ padding: "0.75rem" }}>No pending diffs. Run Agent/Debug or Inline Edit.</p>}
                  {fileChanges.length > 0 && (
                    <div className="kide-card">
                      <div className="cta-row">
                        <button
                          type="button"
                          className="primary"
                          onClick={() =>
                            void (async () => {
                              for (const c of fileChanges) {
                                const taskId = c.checkpoint_task_id || activeCheckpointId;
                                if (!taskId) continue;
                                try {
                                  await api.acceptCheckpoint(projectId, taskId, c.path);
                                } catch {
                                  /* continue */
                                }
                              }
                              setFileChanges([]);
                            })()
                          }
                        >
                          Keep all
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            void (async () => {
                              for (const c of fileChanges) {
                                const taskId = c.checkpoint_task_id || activeCheckpointId;
                                if (!taskId) continue;
                                try {
                                  await api.restoreCheckpoint(projectId, taskId, c.path);
                                } catch {
                                  /* continue */
                                }
                              }
                              setFileChanges([]);
                              await loadTree();
                              if (activePath) await openFile(activePath);
                            })()
                          }
                        >
                          Reject all
                        </button>
                      </div>
                    </div>
                  )}
                  {fileChanges.map((c, i) => {
                    const taskId = c.checkpoint_task_id || activeCheckpointId;
                    const original = typeof c.before === "string" ? c.before : "";
                    const modified =
                      typeof c.after === "string" ? c.after : tabs.find((t) => t.path === c.path)?.content || "";
                    return (
                      <div className="kide-card" key={`${c.path}-${i}`}>
                        <h4>{c.path}</h4>
                        {typeof c.before === "string" && typeof c.after === "string" ? (
                          <div style={{ height: 220, border: "1px solid var(--border, #333)" }}>
                            <DiffEditor
                              height="220px"
                              theme={theme === "dark" ? "vs-dark" : "light"}
                              original={original}
                              modified={modified}
                              options={{ readOnly: true, renderSideBySide: true, minimap: { enabled: false } }}
                            />
                          </div>
                        ) : (
                          <pre className="kide-diff">{c.diff || "(no diff)"}</pre>
                        )}
                        <div className="cta-row">
                          <button className="primary" onClick={() => void openFile(c.path)}>Open</button>
                          <button
                            type="button"
                            className="primary"
                            onClick={() => {
                              if (!taskId) {
                                setError("No checkpoint for this change — Keep requires a real agent checkpoint.");
                                return;
                              }
                              void api
                                .acceptCheckpoint(projectId, taskId, c.path)
                                .then(() => setFileChanges((prev) => prev.filter((_, idx) => idx !== i)))
                                .catch((e) => setError(e.message));
                            }}
                          >
                            Keep
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              if (!taskId) {
                                setError("No checkpoint for this change — Reject requires a real agent checkpoint.");
                                return;
                              }
                              void api
                                .restoreCheckpoint(projectId, taskId, c.path)
                                .then(async () => {
                                  await loadTree();
                                  await openFile(c.path);
                                  setFileChanges((prev) => prev.filter((_, idx) => idx !== i));
                                  setOutputLog((o) => o + `rejected ${c.path}\n`);
                                })
                                .catch((e) => setError(e.message));
                            }}
                          >
                            Reject
                          </button>
                        </div>
                        {c.hunks && c.hunks.length > 0 && typeof c.before === "string" && typeof c.after === "string" ? (
                          <div>
                            {(c.hunks || [])
                              .filter((h) => !(c.rejectedHunks || []).includes(h.index))
                              .map((h) => (
                                <div key={h.index} style={{ marginTop: "0.5rem" }}>
                                  <div className="muted micro">hunk #{h.index} · {h.tag}</div>
                                  <pre className="kide-diff">{(h.after || h.before || "").slice(0, 360)}</pre>
                                  <div className="cta-row">
                                    <button
                                      type="button"
                                      className="primary"
                                      onClick={() =>
                                        void api
                                          .applyHunk(projectId, {
                                            path: c.path,
                                            before: c.before!,
                                            after: c.after!,
                                            hunk_index: h.index,
                                            action: "keep",
                                            checkpoint_task_id: taskId || undefined,
                                          })
                                          .then(async (res) => {
                                            setFileChanges((prev) =>
                                              prev.map((fc, idx) =>
                                                idx === i
                                                  ? {
                                                      ...fc,
                                                      before: res.before,
                                                      after: res.content,
                                                      diff: res.diff,
                                                      rejectedHunks: [],
                                                      hunks: (res.remaining_hunks || []).map((rh) => ({
                                                        index: rh.index,
                                                        tag: rh.tag,
                                                        before: rh.before,
                                                        after: rh.after,
                                                      })),
                                                    }
                                                  : fc,
                                              ),
                                            );
                                            await openFile(c.path);
                                          })
                                          .catch((e) => setError(e.message))
                                      }
                                    >
                                      Keep hunk
                                    </button>
                                    <button
                                      type="button"
                                      onClick={() =>
                                        void api
                                          .applyHunk(projectId, {
                                            path: c.path,
                                            before: c.before!,
                                            after: c.after!,
                                            hunk_index: h.index,
                                            action: "reject",
                                            checkpoint_task_id: taskId || undefined,
                                          })
                                          .then(async (res) => {
                                            setFileChanges((prev) =>
                                              prev.map((fc, idx) =>
                                                idx === i
                                                  ? {
                                                      ...fc,
                                                      before: res.before ?? fc.before,
                                                      after: res.content,
                                                      diff: res.diff,
                                                      rejectedHunks: [],
                                                      hunks: (res.remaining_hunks || []).map((rh) => ({
                                                        index: rh.index,
                                                        tag: rh.tag,
                                                        before: rh.before,
                                                        after: rh.after,
                                                      })),
                                                    }
                                                  : fc,
                                              ),
                                            );
                                            await openFile(c.path);
                                          })
                                          .catch((e) => setError(e.message))
                                      }
                                    >
                                      Reject hunk
                                    </button>
                                  </div>
                                </div>
                              ))}
                          </div>
                        ) : null}
                      </div>
                    );
                  })}
                </div>
              )}
              {activity === "repos" && (
                <div className="kide-card-list">
                  <div className="kide-card">
                    <p className="muted">{gh ? JSON.stringify(gh) : "…"}</p>
                    <button className="primary" onClick={() => void api.githubConnect().then((r) => { window.location.href = r.authorize_url; }).catch((e) => setError(e.message))}>Connect GitHub</button>
                    <button onClick={() => void api.githubRepos().then((r) => setRepos(r.repos)).catch((e) => setError(e.message))}>List repos</button>
                  </div>
                  {repos.map((r) => (
                    <div className="kide-card" key={r.full_name}>
                      <h4>{r.full_name}</h4>
                      <button onClick={() => void api.githubImport(r.full_name, r.default_branch).then((res) => setOutputLog((o) => o + `imported ${res.imported_files}\n`))}>Import</button>
                    </div>
                  ))}
                </div>
              )}
              {activity === "extensions" && (
                <div className="kide-card-list">
                  <div className="kide-card">
                    <h4>Installed</h4>
                    {extInstalled.length === 0 && <p className="muted">No extensions installed yet.</p>}
                    {extInstalled.map((ext) => (
                      <div key={ext.id} style={{ marginBottom: 8 }}>
                        <strong>{ext.name}</strong>
                        <p className="muted">{ext.description}</p>
                        <button
                          className={ext.enabled !== false ? "primary" : ""}
                          onClick={() =>
                            void setExtensionEnabled(ext.id, ext.enabled === false).then(async () => {
                              const installed = await fetchInstalledExtensions();
                              setExtInstalled(installed.extensions);
                              applyThemeContributions(installed.runtime);
                            })
                          }
                        >
                          {ext.enabled !== false ? "Disable" : "Enable"}
                        </button>
                      </div>
                    ))}
                  </div>
                  {extCatalog.map((ext) => {
                    const installed = extInstalled.some((i) => i.id === ext.id);
                    return (
                      <div className="kide-card" key={ext.id}>
                        <h4>{ext.name}</h4>
                        <p className="muted">{ext.description}</p>
                        <button
                          className={installed ? "" : "primary"}
                          disabled={installed}
                          onClick={() =>
                            void installExtension(ext.id)
                              .then(async () => {
                                const installedRes = await fetchInstalledExtensions();
                                setExtInstalled(installedRes.extensions);
                                applyThemeContributions(installedRes.runtime);
                              })
                              .catch((e) => setError(e.message))
                          }
                        >
                          {installed ? "Installed" : "Install"}
                        </button>
                      </div>
                    );
                  })}
                </div>
              )}
              {activity === "settings" && (
                <div className="kide-card-list">
                  <div className="kide-card">
                    <h4>Model</h4>
                    <select value={modelId} onChange={(e) => setModelId(e.target.value)}>
                      {models.map((m) => <option key={m.id} value={m.id} disabled={!m.configured}>{m.name}</option>)}
                    </select>
                  </div>
                  <div className="kide-card">
                    <h4>Rules</h4>
                    <p className="muted">Project rules load from `.saker/rules.md`.</p>
                  </div>
                  <div className="kide-card">
                    <Link to="/app/settings">Account settings</Link>
                  </div>
                </div>
              )}
            </div>
          </aside>
          <div className="kide-splitter-v" onMouseDown={sidebar.beginDrag("x")} />
        </>
      )}

      <div className="kide-maincol">
      <section className="kide-center">
        <div className="kide-tabs">
          {tabs.map((t) => (
            <div key={t.path} className={`kide-tab ${activePath === t.path ? "active" : ""}`}>
              <button style={{ border: 0, background: "transparent", padding: 0 }} onClick={() => setActivePath(t.path)}>{t.path}{t.dirty ? "*" : ""}</button>
              <button className="x" onClick={() => closeTab(t.path)}>×</button>
            </div>
          ))}
        </div>
        <div className="kide-editor">
          {activeTab ? (
            <Editor
              height="100%"
              theme={theme === "dark" ? "vs-dark" : "light"}
              path={activeTab.path}
              value={activeTab.content}
              onChange={(v) => {
                const text = v || "";
                setTabs((prev) => prev.map((t) => (t.path === activeTab.path ? { ...t, content: text, dirty: true } : t)));
                if (changeTimer.current) window.clearTimeout(changeTimer.current);
                changeTimer.current = window.setTimeout(() => {
                  sharedLspBridge.didChange(activeTab.path, text);
                }, 400);
              }}
              onMount={(ed, monaco) => {
                editorRef.current = ed;
                monacoRef.current = monaco;
                ed.onDidChangeCursorSelection((sel) => {
                  const model = ed.getModel();
                  if (!model) return;
                  setSelection(model.getValueInRange(sel.selection));
                  const pos = sel.selection.getStartPosition();
                  setCursor({ line: pos.lineNumber, col: pos.column });
                });
                ed.onMouseDown((e) => {
                  if (
                    e.target.type !== monaco.editor.MouseTargetType.GUTTER_GLYPH_MARGIN &&
                    e.target.type !== monaco.editor.MouseTargetType.GUTTER_LINE_NUMBERS
                  ) {
                    return;
                  }
                  const line = e.target.position?.lineNumber;
                  const path = ed.getModel()?.uri.path.replace(/^\//, "") || activePath;
                  if (!line || !path) return;
                  setBreakpoints((prev) => {
                    const cur = new Set(prev[path] || []);
                    if (cur.has(line)) cur.delete(line);
                    else cur.add(line);
                    const next = { ...prev, [path]: [...cur].sort((a, b) => a - b) };
                    const deco = (next[path] || []).map((ln) => ({
                      range: new monaco.Range(ln, 1, ln, 1),
                      options: {
                        isWholeLine: true,
                        glyphMarginClassName: "kide-bp-glyph",
                        linesDecorationsClassName: "kide-bp-line",
                      },
                    }));
                    bpDecorations.current = ed.deltaDecorations(bpDecorations.current, deco);
                    return next;
                  });
                });
                setMonacoReady((n) => n + 1);
              }}
              options={{
                fontFamily: "JetBrains Mono, Cascadia Code, ui-monospace, monospace",
                fontSize: 13,
                lineHeight: 20,
                minimap: { enabled: true },
                automaticLayout: true,
                smoothScrolling: true,
                glyphMargin: true,
                padding: { top: 8 },
                renderLineHighlight: "line",
                scrollbar: { verticalScrollbarSize: 10, horizontalScrollbarSize: 10 },
                inlineSuggest: { enabled: true },
              }}
            />
          ) : (
            <div className="kide-editor-empty kide-welcome">
              <h2>{project?.name || "Your project"}</h2>
              <p className="muted">Open a file from the explorer, or ask the agent to make a change. It runs your tests before it hands the change back.</p>
              <dl className="kide-keys">
                <div><dt>Go to a file or command</dt><dd><kbd>{MOD}</kbd><kbd>P</kbd></dd></div>
                <div><dt>Edit with AI</dt><dd><kbd>{MOD}</kbd><kbd>K</kbd></dd></div>
                <div><dt>Ask the agent</dt><dd><kbd>{MOD}</kbd><kbd>L</kbd></dd></div>
                <div><dt>Terminal and problems</dt><dd><kbd>{MOD}</kbd><kbd>J</kbd></dd></div>
                <div><dt>Show or hide files</dt><dd><kbd>{MOD}</kbd><kbd>B</kbd></dd></div>
              </dl>
            </div>
          )}
        </div>
        {inlineOpen && (
          <div className="kide-inline-edit">
            <strong>Inline Edit (Cmd/Ctrl+K)</strong>
            <textarea rows={3} placeholder="Describe the edit…" value={inlineInstruction} onChange={(e) => setInlineInstruction(e.target.value)} />
            <div className="cta-row">
              <button className="primary" disabled={busy} onClick={() => void runInlineEdit(false)}>Preview diff</button>
              <button disabled={busy} onClick={() => void runInlineEdit(true)}>Apply</button>
              <button onClick={() => setInlineOpen(false)}>Close</button>
            </div>
          </div>
        )}
      </section>

      {bottomOpen && (
        <>
          <div className="kide-splitter-h" onMouseDown={bottomPane.beginDrag("y", true)} />
          <div className="kide-bottom">
            <div className="kide-bottom-tabs">
              {(["terminal", "problems", "output", "debug"] as BottomTab[]).map((t) => (
                <button key={t} className={bottomTab === t ? "active" : ""} onClick={() => setBottomTab(t)}>{t}</button>
              ))}
              <div className="grow" />
              <button onClick={() => setBottomOpen(false)}>Minimize</button>
            </div>
            <div className="kide-bottom-body">
              {bottomTab === "terminal" && (
                <TerminalPanel projectId={projectId} sandboxId={fleetSandboxId} active={bottomTab === "terminal"} />
              )}
              {bottomTab === "problems" && (
                <div>
                  <div className="muted" style={{ marginBottom: 6 }}>{lspStatus}</div>
                  <ProblemsPanel
                    projectId={projectId}
                    activePath={activePath}
                    problems={problems}
                    onProblems={setProblems}
                    managedExternally
                  />
                </div>
              )}
              {bottomTab === "output" && <pre>{outputLog}{terminalOut}</pre>}
              {bottomTab === "debug" && (
                <>
                  <DebugPanel
                    projectId={projectId}
                    activePath={activePath}
                    breakpoints={activePath ? breakpoints[activePath] || [] : []}
                    onLog={(line) => setDebugLog((d) => `${d}${line}\n`)}
                  />
                  <pre style={{ marginTop: 8 }}>{debugLog}</pre>
                </>
              )}
            </div>
            {bottomTab === "terminal" && (
              <form className="kide-term-input" onSubmit={(e) => { e.preventDefault(); const c = termCmd; setTermCmd(""); void runTerminal(c); }}>
                <input value={termCmd} onChange={(e) => setTermCmd(e.target.value)} placeholder="One-shot sandbox command (non-PTY)…" />
                <button className="primary" type="submit">Run</button>
                <button
                  type="button"
                  onClick={() =>
                    void api
                      .provisionSandbox(projectId)
                      .then((s) => {
                        setFleetSandboxId(s.id);
                        setOutputLog((o) => o + `fleet sandbox ${s.id} (${s.status})\n`);
                      })
                      .catch((err) => setError(err.message))
                  }
                >
                  Provision sandbox
                </button>
                {(pendingApproveCmd || pendingApproveTaskId) && (
                  <>
                    <button type="button" className="primary" onClick={() => void approvePending()} disabled={busy}>
                      Approve{pendingApproveCmd ? ` · ${pendingApproveCmd.slice(0, 40)}` : ""}
                    </button>
                    {pendingApproveTaskId && (
                      <button type="button" onClick={() => void rejectPending()} disabled={busy}>
                        Reject
                      </button>
                    )}
                  </>
                )}
              </form>
            )}
          </div>
        </>
      )}
      </div>

      {agentOpen && (
        <>
          <div className="kide-splitter-v" onMouseDown={agentPane.beginDrag("x", true)} />
          <aside className="kide-agent">
            <div className="kide-side-head">
              <span>Agent</span>
              <div className="kide-side-actions">
                <button type="button" title="Debug mode" onClick={() => setAgentMode("debug")}><Bug size={14} /></button>
                <button type="button" onClick={() => setAgentOpen(false)}>×</button>
              </div>
            </div>
            <div className="kide-agent-thread">
              {agentLog.trim() ? (
                <div className="kide-agent-log">
                  <ChatMarkdown text={agentLog} />
                </div>
              ) : activityEvents.length === 0 ? (
                <div className="kide-agent-empty">
                  <span className="kide-agent-empty-icon"><Bot size={18} aria-hidden /></span>
                  <strong>Ask about this project or hand the agent a change.</strong>
                  <p className="muted">It plans, edits across files, and runs your tests before it hands the change back.</p>
                  <div className="kide-agent-starts">
                    {[
                      { icon: BookOpenText, label: activePath ? "Explain this file" : "Explain this project", mode: "ask" as const, text: activePath ? `Explain @${activePath}: what it does and how it fits in.` : "Explain how this project is structured and where the main logic lives." },
                      { icon: FlaskConical, label: "Write tests", mode: "agent" as const, text: activePath ? `Write tests for @${activePath} and make sure they pass.` : "Add tests for the most important untested code and make sure they pass." },
                      { icon: ScanSearch, label: "Find bugs", mode: "review" as const, text: activePath ? `Review @${activePath} for bugs and security issues.` : "Review this project for bugs, security issues and missing tests." },
                    ].map((q) => (
                      <button key={q.label} type="button" onClick={() => { setAgentMode(q.mode); setPrompt(q.text); }}>
                        <q.icon size={14} aria-hidden />{q.label}
                      </button>
                    ))}
                  </div>
                </div>
              ) : null}
              <AgentActivity events={activityEvents} compact />
              {mentions.length > 0 ? <div className="muted micro kide-mentions">@{mentions.join(" @")}</div> : null}
            </div>
            <div className="kide-composer">
              <AgentComposer
                mode={agentMode}
                onModeChange={setAgentMode}
                modes={["ask", "plan", "agent", "debug", "review"]}
                modelId={modelId}
                onModelChange={setModelId}
                models={models}
                value={prompt}
                onChange={setPrompt}
                onSubmit={runIdeAgent}
                busy={busy}
                listening={listening}
                onVoiceToggle={toggleVoice}
                placeholder="Ask, plan, or edit… @file /plan"
                permissionMode={permissionMode}
                onPermissionModeChange={setPermissionMode}
                onOpenMcp={() => { window.location.href = "/app/customize"; }}
                onOpenSkills={() => { window.location.href = "/app/customize"; }}
                mentionFiles={entries.filter((e) => e.type === "file").map((e) => e.path).slice(0, 400)}
                contextChips={selection ? [{ id: "sel", label: "Selection", onRemove: () => setSelection("") }] : []}
                onAttachFiles={(files) => {
                  void (async () => {
                    try {
                      const uploaded: string[] = [];
                      for (const file of Array.from(files)) {
                        const res = await api.uploadFile(file, projectId);
                        uploaded.push(res.path);
                      }
                      setPrompt((p) => `${p}${p ? "\n" : ""}Attachments: ${uploaded.join(", ")}`);
                      setAgentLog((l) => l + `\n[attach] ${uploaded.join(", ")}\n`);
                    } catch (e) {
                      setAgentLog((l) => l + `\n[attach error] ${e instanceof Error ? e.message : "upload failed"}\n`);
                    }
                  })();
                }}
              />
            </div>
          </aside>
        </>
      )}
      </div>

      <div className="kide-statusbar">
        <span className="sb-left">{gitStatus?.branch || project?.name || "main"}</span>
        <span>{activePath || ""}</span>
        <span>Ln {cursor.line}, Col {cursor.col}</span>
        <span className="sb-grow" />
        {(agentStats.running > 0 || agentStats.queued > 0) && (
          <span className="sb-chip">Agent {agentStats.running}·{agentStats.queued}</span>
        )}
        <span>{models.find((m) => m.id === modelId)?.name || modelId}</span>
        <span>{environment === "cloud" ? "Cloud" : "Local"}</span>
      </div>

      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} actions={paletteActions} />
    </div>
  );
}

type SpeechRec = {
  continuous: boolean;
  interimResults: boolean;
  onresult: ((ev: { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
};
