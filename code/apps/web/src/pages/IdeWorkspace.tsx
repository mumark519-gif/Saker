import "../ide/monacoSetup";
import Editor from "@monaco-editor/react";
import type { editor as MonacoEditor } from "monaco-editor";
import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  Blocks,
  BookOpenText,
  Bot,
  ChevronDown,
  ChevronRight,
  CircleX,
  FileDiff,
  FilePlus2,
  Files,
  FlaskConical,
  FolderGit2,
  FolderPlus,
  GitBranch,
  Maximize2,
  Minimize2,
  Moon,
  PanelBottom,
  PanelLeft,
  PanelRight,
  RefreshCw,
  ScanSearch,
  Search,
  Settings as SettingsIcon,
  SquarePen,
  Sparkles,
  Sun,
  Terminal as TerminalIcon,
  TriangleAlert,
  X,
  ListTree,
  ListCollapse,
  Bug,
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
import { fetchInstalledExtensions, type ExtensionRuntime } from "../ide/extensions";
import { BUILTIN_THEMES, defineSakerThemes, registerExtensionThemes, registerSnippets } from "../ide/monacoThemes";
import { useIdePrefs } from "../ide/useIdePrefs";
import { useIdeDialog } from "../ide/useIdeDialog";
import ChangesView, { type FileChange } from "../ide/views/ChangesView";
import ExtensionsView from "../ide/views/ExtensionsView";
import SearchView from "../ide/views/SearchView";
import SettingsView from "../ide/views/SettingsView";
import SourceControlView from "../ide/views/SourceControlView";
import { FileIcon } from "../ide/FileTreeView";
import { SakerMark } from "../components/AppSwitch";
import ProblemsPanel, { type IdeProblem } from "../ide/ProblemsPanel";
import DebugPanel from "../ide/DebugPanel";
import TerminalPanel from "../ide/TerminalPanel";
import { sharedLspBridge } from "../ide/lspBridge";
import { useResizable } from "../ide/useResizable";
import { canLinkFolders, isDesktopShell, linkFolder, pickFolder } from "../lib/desktop";
import { rememberIdeProject } from "./IdeStart";
import { useTheme } from "../lib/theme";
import { usePageTitle } from "../lib/pageTitle";
import "../styles/ide.css";

type Tab = { path: string; content: string; dirty?: boolean };
type Activity = "files" | "search" | "git" | "extensions" | "settings" | "diff";
type AgentMode = "ask" | "plan" | "agent" | "debug" | "review";
type BottomTab = "terminal" | "problems" | "output" | "debug";
type Environment = "this-pc" | "cloud";

const MODE_PROMPTS: Record<AgentMode, string> = {
  ask: "ASK MODE (read-only). Answer using project context. Do not claim files were edited.",
  plan: "PLAN MODE. Produce a numbered implementation plan only. Do not edit files.",
  agent: "AGENT MODE. Use tools to inspect/edit/test. Only claim success when tools confirm it.",
  debug: "DEBUG MODE. Diagnose failures and apply minimal verified fixes via tools.",
  review: "REVIEW MODE (read-only). Inspect changes and risks. Do not modify files.",
};

const ACTIVITY_LABEL: Record<string, string> = { files: "Explorer", search: "Search", git: "Source control", extensions: "Extensions", settings: "Settings", diff: "Review changes" };
const LANGUAGE: Record<string, string> = { ts: "TypeScript", tsx: "TypeScript React", js: "JavaScript", jsx: "JavaScript React", mjs: "JavaScript", py: "Python", go: "Go", rs: "Rust", java: "Java", rb: "Ruby", php: "PHP", cs: "C#", cpp: "C++", c: "C", h: "C", swift: "Swift", kt: "Kotlin", json: "JSON", md: "Markdown", yml: "YAML", yaml: "YAML", toml: "TOML", html: "HTML", css: "CSS", scss: "SCSS", sql: "SQL", sh: "Shell", dockerfile: "Dockerfile" };
const languageOf = (path: string | null) => {
  if (!path) return "";
  const name = path.split("/").pop() || "";
  if (name.toLowerCase() === "dockerfile") return "Dockerfile";
  return LANGUAGE[name.split(".").pop()?.toLowerCase() || ""] || "Plain text";
};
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

  const [newPath, setNewPath] = useState("");
  const [createKind, setCreateKind] = useState<"file" | "folder" | null>(null);
  const [terminalOut, setTerminalOut] = useState("");
  const [fleetSandboxId, setFleetSandboxId] = useState<string | null>(null);
  const [termCmd, setTermCmd] = useState("");
  const [pendingApproveCmd, setPendingApproveCmd] = useState<string | null>(null);
  const [pendingApproveTaskId, setPendingApproveTaskId] = useState<string | null>(null);
  const [problems, setProblems] = useState<IdeProblem[]>([]);
  const [outputLog, setOutputLog] = useState("");
  const [debugLog, setDebugLog] = useState("");
  const [modelId, setModelId] = useState("auto");
  const [models, setModels] = useState<{ id: string; configured: boolean; name: string; popular?: boolean; tier?: string }[]>([]);
  const [prompt, setPrompt] = useState("");
  type AgentMsg = { role: "user" | "assistant" | "note"; text: string };
  const [messages, setMessages] = useState<AgentMsg[]>([]);
  const say = (role: AgentMsg["role"], text: string) => setMessages((m) => [...m, { role, text }]);
  const appendAssistant = (chunk: string) => setMessages((m) => {
    const last = m[m.length - 1];
    if (last?.role === "assistant") return [...m.slice(0, -1), { ...last, text: last.text + chunk }];
    return [...m, { role: "assistant", text: chunk }];
  });
  // When a run ends, show its summary if the agent didn't stream an answer.
  const finishRun = (latest: AgentTask) => {
    const result = (latest.result || {}) as { summary?: string; incomplete?: string[] };
    setMessages((m) => {
      const streamed = m.length > 0 && m[m.length - 1].role === "assistant";
      if (latest.status === "failed") return [...m, { role: "note", text: `The agent stopped: ${latest.error || "something went wrong"}.` }];
      if (latest.status === "cancelled") return [...m, { role: "note", text: "The run was cancelled." }];
      if (!streamed && result.summary) return [...m, { role: "assistant", text: result.summary }];
      return m;
    });
  };
  const [selection, setSelection] = useState("");
  const [listening, setListening] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [extRuntime, setExtRuntime] = useState<ExtensionRuntime>({});
  const [panelMax, setPanelMax] = useState(false);
  const [openEditorsOpen, setOpenEditorsOpen] = useState(true);
  const [projectOpen, setProjectOpen] = useState(true);
  const [collapseSignal, setCollapseSignal] = useState(0);
  const [termAt, setTermAt] = useState<{ dir: string; n: number } | null>(null);
  const { prefs, update: updatePrefs, reset: resetPrefs } = useIdePrefs();
  const dialog = useIdeDialog();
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
  const [gitLog, setGitLog] = useState<{ sha: string; author: string; when: string; subject: string }[]>([]);
  const [lspStatus, setLspStatus] = useState("");
  const [monacoReady, setMonacoReady] = useState(0);
  const [breakpoints, setBreakpoints] = useState<Record<string, number[]>>({});
  const [activeCheckpointId, setActiveCheckpointId] = useState<string | null>(null);
  const editorRef = useRef<MonacoEditor.IStandaloneCodeEditor | null>(null);
  const monacoRef = useRef<typeof import("monaco-editor") | null>(null);
  const bpDecorations = useRef<string[]>([]);
  const recognitionRef = useRef<{ stop: () => void } | null>(null);
  const changeTimer = useRef<number | null>(null);
  const autoSaveTimer = useRef<number | null>(null);

  async function refreshGit() {
    try {
      const s = await api.gitStatus(projectId);
      setGitStatus(s);
      if (s.is_repo) {
        const log = await api.gitLog(projectId);
        setGitLog(log.commits || []);
      } else {
        setGitLog([]);
      }
    } catch (e) {
      setGitStatus(null);
      setGitStatus({ is_repo: false, branch: null, staged: [], unstaged: [], untracked: [], clean: true });
      if (e instanceof Error && !/not a git/i.test(e.message)) setError(e.message);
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
    rememberIdeProject(projectId);
    void (async () => {
      let p: Project | null = null;
      try { p = await api.project(projectId); setProject(p); } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
      // A folder on this computer: make sure the app has it open, so files, search and commands reach it.
      if (p?.local_path && canLinkFolders()) {
        try {
          const status = await api.bridgeStatus(projectId).catch(() => null);
          if (!status?.online) await linkFolder(p.local_path, async () => (await api.bridgePair()).code);
        } catch { /* shown below if the files can't be read */ }
      }
      try { await loadTree(); } catch (e) {
        setError(p?.local_path
          ? `Couldn't open ${p.local_path} on this computer. Open it again from File › Open folder.`
          : (e instanceof Error ? e.message : String(e)));
      }
    })();
    void api.models().then((m) => {
      setModels(m.models);
      const preferred = m.models.find((x) => x.popular && x.configured) || m.models.find((x) => x.configured);
      if (preferred) setModelId(preferred.id);
    });
    void api.cloudStatus().then((c) => setAgentStats({ queued: 0, running: c.running_tasks })).catch(() => undefined);
    void refreshCheckpoints();
    void refreshGit();
    void fetchInstalledExtensions().then((r) => setExtRuntime(r.runtime as ExtensionRuntime)).catch(() => undefined);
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
      .then(() => setLspStatus("ready"))
      .catch(() => setLspStatus("unavailable"));
  }, [activePath, projectId, monacoReady]);

  useEffect(() => {
    const monaco = monacoRef.current;
    if (!monaco || !projectId || !monacoReady || !prefs.inlineSuggestions) return;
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
  }, [projectId, monacoReady, modelId, activePath, prefs.inlineSuggestions]);

  // Colour themes: Saker's own plus any installed theme extensions.
  const extThemes = useMemo(() => registerExtensionThemes(monacoRef.current, extRuntime.themes || []),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [extRuntime, monacoReady]);
  const allThemes = useMemo(() => [...BUILTIN_THEMES, ...extThemes], [extThemes]);
  const activeTheme = useMemo(() => {
    const auto = theme === "dark" ? BUILTIN_THEMES[0] : BUILTIN_THEMES[1];
    return prefs.colorTheme === "auto" ? auto : allThemes.find((t) => t.id === prefs.colorTheme) || auto;
  }, [prefs.colorTheme, allThemes, theme]);
  useEffect(() => { registerSnippets(monacoRef.current, extRuntime.snippets || []); }, [extRuntime, monacoReady]);
  // File types added by extensions (e.g. .mdx, .prisma): Monaco learns the extensions, keeping colouring it already has.
  useEffect(() => {
    const monaco = monacoRef.current as typeof import("monaco-editor") | null;
    if (!monaco) return;
    const known = new Set(monaco.languages.getLanguages().map((l) => l.id));
    for (const lang of extRuntime.languages || []) {
      if (!lang.id || !lang.extensions?.length) continue;
      monaco.languages.register({ id: lang.id, extensions: lang.extensions, aliases: lang.aliases });
      if (!known.has(lang.id)) known.add(lang.id);
    }
  }, [extRuntime, monacoReady]);
  // Monaco only applies a theme when the prop changes, so apply it again once
  // extension themes are defined.
  useEffect(() => { monacoRef.current?.editor.setTheme(activeTheme.monaco); }, [activeTheme, extThemes, monacoReady]);
  useEffect(() => () => registerSnippets(null, []), []);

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
      if (meta && e.shiftKey && e.key.toLowerCase() === "f") {
        e.preventDefault();
        setActivity("search");
        setSidebarOpen(true);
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

  async function openFile(path: string, line?: number) {
    if (!tabs.some((t) => t.path === path)) {
      const file = await api.readFile(projectId, path);
      setTabs((prev) => (prev.some((t) => t.path === path) ? prev : [...prev, { path, content: file.content }]));
    }
    setActivePath(path);
    if (line) {
      window.setTimeout(() => {
        const ed = editorRef.current;
        if (!ed) return;
        ed.revealLineInCenter(line);
        ed.setPosition({ lineNumber: line, column: 1 });
        ed.focus();
      }, 120);
    }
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
    let content = activeTab.content;
    const ed = editorRef.current;
    if (prefs.formatOnSave && ed) {
      try { await ed.getAction("editor.action.formatDocument")?.run(); content = ed.getValue(); } catch { /* no formatter for this language */ }
    }
    await api.writeFile(projectId, activeTab.path, content);
    setTabs((prev) => prev.map((t) => (t.path === activeTab.path ? { ...t, content, dirty: false } : t)));
    sharedLspBridge.didSave(activeTab.path, content);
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

  async function openLocalFolder() {
    if (!isDesktopShell() || !canLinkFolders()) { setError("Opening a folder on your computer needs Saker for desktop."); return; }
    try {
      const path = await pickFolder("Open a folder in Saker");
      if (!path) return;
      const f = await linkFolder(path, async () => (await api.bridgePair()).code);
      if (f.project_id) nav(`/app/ide/${f.project_id}`);
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  }

  async function renameTo(path: string, to: string) {
    if (!to || to === path) return;
    try {
      await api.renamePath(projectId, path, to);
      await loadTree();
      setTabs((prev) => prev.map((t) => (t.path === path ? { ...t, path: to } : t.path.startsWith(`${path}/`) ? { ...t, path: to + t.path.slice(path.length) } : t)));
      if (activePath === path) setActivePath(to);
      else if (activePath?.startsWith(`${path}/`)) setActivePath(to + activePath.slice(path.length));
    } catch (e) { setError(e instanceof Error ? e.message : "Rename failed"); }
  }

  async function deletePath(path: string) {
    if (!(await dialog.confirm({ title: `Delete ${path.split("/").pop()}?`, description: `${path} will be deleted from this project. Agent checkpoints can't bring back files deleted here.`, confirmLabel: "Delete", danger: true }))) return;
    try {
      await api.deletePath(projectId, path);
      await loadTree();
      setTabs((prev) => prev.filter((t) => t.path !== path && !t.path.startsWith(`${path}/`)));
      if (activePath === path) setActivePath(null);
    } catch (e) { setError(e instanceof Error ? e.message : "Delete failed"); }
  }

  async function runTerminal(command: string, approved = false) {
    setTerminalOut((t) => t + `\n$ ${command}\n`);
    if (environment === "cloud" && !fleetSandboxId) {
      try {
        const s = await api.provisionSandbox(projectId);
        setFleetSandboxId(s.id);
        setTerminalOut((t) => t + `Started a cloud sandbox for this project.\n`);
      } catch (e) {
        setTerminalOut(
          (t) =>
            t +
            `Couldn't start a cloud sandbox (${e instanceof Error ? e.message : String(e)}). Use the terminal instead.\n`,
        );
        return;
      }
    }
    const res = await api.execute(projectId, command, approved);
    if (res.blocked) {
      setTerminalOut((t) => t + `Not run: ${res.reason}\n`);
      if ((res.reason || "").toLowerCase().includes("approval")) {
        setPendingApproveTaskId(null);
        setPendingApproveCmd(command);
      }
      return;
    }
    setPendingApproveCmd(null);
    setPendingApproveTaskId(null);
    setTerminalOut((t) => t + (res.stdout || "") + (res.stderr || "") + `\nExited with code ${res.exit_code}\n`);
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
        say("note", cmd ? `Approved: ${cmd}` : "Approved. The agent is continuing.");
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
            finishRun(latest);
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
      say("note", "Rejected. The agent won't run that command.");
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
    say("user", userText);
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
          // The editor's earlier runs here, so "continue" or "fix that" means the work above.
          previous_task_ids: ideRuns(projectId),
        },
      });
      rememberIdeRun(projectId, task.id);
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
                  appendAssistant(String(data.payload?.text || ""));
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
                }
              }
              if (data.type === "status" && data.status) {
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
          void last;
          collectChanges(latest);
          if (latest.status === "awaiting_approval") {
            const pending = String((latest.result as { pending_command?: string })?.pending_command || "");
            markAwaitingApproval(task.id, pending || undefined);
            break;
          }
          if (["completed", "failed", "cancelled", "paused"].includes(latest.status)) {
            finishRun(latest);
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
        if (latest.status !== "awaiting_approval") finishRun(latest);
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
      say("note", apply ? `Applied the edit to ${res.path}. You can undo it in Review changes.` : `Proposed an edit to ${res.path}. Review it in Review changes.`);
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
      hint: "Shift+Alt+F",
      run: () => {
        const ed = editorRef.current;
        if (!ed) return;
        void ed.getAction("editor.action.formatDocument")?.run();
      },
    },
    {
      id: "rename-symbol",
      label: "Edit: Rename Symbol",
      hint: "F2",
      run: () => {
        const ed = editorRef.current;
        if (!ed) return;
        void ed.getAction("editor.action.rename")?.run();
      },
    },
    { id: "open-local-folder", label: "File: Open Folder…", run: () => void openLocalFolder() },
    { id: "inline", label: "AI: Inline Edit", hint: "Ctrl/Cmd+K", run: () => setInlineOpen(true) },
    { id: "toggle-sidebar", label: "View: Toggle Sidebar", run: () => setSidebarOpen((v) => !v) },
    { id: "toggle-agent", label: "View: Toggle Agent", run: () => setAgentOpen((v) => !v) },
    { id: "toggle-panel", label: "View: Toggle Bottom Panel", run: () => setBottomOpen((v) => !v) },
    { id: "theme", label: "Preferences: Toggle Light and Dark", run: () => toggle() },
    { id: "color-theme", label: "Preferences: Colour Theme", run: () => { setActivity("settings"); setSidebarOpen(true); } },
    { id: "extensions", label: "View: Extensions", run: () => { setActivity("extensions"); setSidebarOpen(true); } },
    { id: "git", label: "View: Source Control", run: () => { setActivity("git"); setSidebarOpen(true); void refreshGit(); } },
    { id: "search", label: "View: Search in Files", hint: "Ctrl/Cmd+Shift+F", run: () => { setActivity("search"); setSidebarOpen(true); } },
    { id: "diff", label: "Review: Changes from the Agent", run: () => { setActivity("diff"); setSidebarOpen(true); } },
    { id: "agent-mode", label: "Agent: Switch to Agent Mode", run: () => { setAgentMode("agent"); setAgentOpen(true); } },
    { id: "ask-mode", label: "Agent: Switch to Ask Mode", run: () => { setAgentMode("ask"); setAgentOpen(true); } },
    { id: "plan-mode", label: "Agent: Switch to Plan Mode", run: () => { setAgentMode("plan"); setAgentOpen(true); } },
    { id: "debug-mode", label: "Agent: Switch to Debug Mode", run: () => { setAgentMode("debug"); setAgentOpen(true); } },
    ...filesQuickActions(),
  ];

  function filesQuickActions(): PaletteAction[] {
    return entries
      .filter((e) => e.type === "file")
      .slice(0, 5000)
      .map((f) => ({ id: `open:${f.path}`, label: f.path, run: () => void openFile(f.path) }));
  }

  const menuItems: { id: string; label: string; actions: { label: string; run: () => void }[] }[] = [
    {
      id: "file",
      label: "File",
      actions: [
        { label: "New file", run: () => { setCreateKind("file"); setActivity("files"); setSidebarOpen(true); } },
        { label: "New folder", run: () => { setCreateKind("folder"); setActivity("files"); setSidebarOpen(true); } },
        { label: "Open folder…", run: () => void openLocalFolder() },
        { label: "Open recent…", run: () => setPickerOpen(true) },
        { label: "Clone repository…", run: () => nav("/app/ide") },
        { label: "Save", run: () => void save() },
      ],
    },
    {
      id: "edit",
      label: "Edit",
      actions: [
        { label: "Edit with AI…", run: () => setInlineOpen(true) },
        { label: "Add selection to agent", run: () => { setPrompt((p) => p + (selection ? `\n\nSelected:\n${selection}` : "")); setAgentOpen(true); } },
        { label: "Format document", run: () => void editorRef.current?.getAction("editor.action.formatDocument")?.run() },
        { label: "Rename symbol", run: () => void editorRef.current?.getAction("editor.action.rename")?.run() },
        { label: "Find", run: () => void editorRef.current?.getAction("actions.find")?.run() },
        { label: "Search in files", run: () => { setActivity("search"); setSidebarOpen(true); } },
      ],
    },
    {
      id: "view",
      label: "View",
      actions: [
        { label: "Command palette", run: () => setPaletteOpen(true) },
        { label: "Files", run: () => { setActivity("files"); setSidebarOpen(true); } },
        { label: "Source control", run: () => { setActivity("git"); setSidebarOpen(true); void refreshGit(); } },
        { label: "Extensions", run: () => { setActivity("extensions"); setSidebarOpen(true); } },
        { label: "Toggle side bar", run: () => setSidebarOpen((v) => !v) },
        { label: "Toggle agent", run: () => setAgentOpen((v) => !v) },
        { label: "Toggle light and dark", run: () => toggle() },
      ],
    },
    {
      id: "go",
      label: "Go",
      actions: [
        { label: "Go to file…", run: () => setPaletteOpen(true) },
        { label: "Go to line…", run: () => void editorRef.current?.getAction("editor.action.gotoLine")?.run() },
        { label: "Background agents", run: () => nav(`/app/agents/${projectId}`) },
        { label: "Back to Saker Code", run: () => nav("/app") },
      ],
    },
    {
      id: "terminal",
      label: "Terminal",
      actions: [
        { label: "Show terminal", run: () => { setBottomTab("terminal"); setBottomOpen(true); } },
        { label: "Problems", run: () => { setBottomTab("problems"); setBottomOpen(true); } },
        { label: "Debug", run: () => { setBottomTab("debug"); setBottomOpen(true); } },
        { label: "Run a command in the sandbox", run: () => { setBottomTab("output"); setBottomOpen(true); } },
      ],
    },
    {
      id: "help",
      label: "Help",
      actions: [
        { label: "Documentation", run: () => { window.open("/documentation", "_blank", "noopener"); } },
        { label: "Keyboard shortcuts", run: () => { setActivePath(null); } },
      ],
    },
  ];

  const gitDecorations = useMemo(() => {
    const d: Record<string, string> = {};
    if (!gitStatus?.is_repo) return d;
    for (const f of gitStatus.untracked) d[f.replace(/\/$/, "")] = "U";
    for (const f of gitStatus.unstaged) d[f] = "M";
    for (const f of gitStatus.staged) d[f] = d[f] === "M" ? "M" : "A";
    // An untracked folder means everything inside it is new.
    for (const e of entries) {
      if (e.type !== "file" || d[e.path]) continue;
      const dir = gitStatus.untracked.find((u) => u.endsWith("/") ? e.path.startsWith(u) : e.path.startsWith(`${u}/`));
      if (dir) d[e.path] = "U";
    }
    return d;
  }, [gitStatus, entries]);
  const gitChanges = gitStatus?.is_repo ? gitStatus.staged.length + gitStatus.unstaged.length + gitStatus.untracked.length : 0;
  const errorCount = problems.filter((x) => x.severity === "error").length;
  const warningCount = problems.filter((x) => x.severity === "warning").length;
  const activities: { id: Activity; label: string; icon: typeof Files; badge?: number; keys?: string }[] = [
    { id: "files", label: "Files", icon: Files, keys: `${MOD}+B` },
    { id: "search", label: "Search in files", icon: Search, keys: `${MOD}+Shift+F` },
    { id: "git", label: "Source control", icon: GitBranch, badge: gitChanges },
    { id: "diff", label: "Review changes", icon: FileDiff, badge: fileChanges.length },
    { id: "extensions", label: "Extensions", icon: Blocks },
  ];
  const openActivity = (id: Activity) => {
    if (activity === id && sidebarOpen) { setSidebarOpen(false); return; }
    setActivity(id);
    setSidebarOpen(true);
    if (id === "git") void refreshGit();
  };
  const crumbs = activePath ? activePath.split("/") : [];
  usePageTitle(`/app/ide`, `${activePath ? `${activePath.split("/").pop()} · ` : ""}${project?.name || "Saker Editor"} · Saker Editor`);
  const ideStyle = { ...layoutStyle, ...(activeTheme.css || {}) } as React.CSSProperties;

  return (
    <div className="kide" style={ideStyle} data-ide-tone={activeTheme.type}>
      <header className="kide-titlebar">
        <div className="kt-left">
          <Link className="kt-brand" to="/app" title="Back to Saker Code" aria-label="Back to Saker Code"><SakerMark size={16} /></Link>
          <button type="button" className="kt-project" onClick={() => setPickerOpen(true)} title="Switch project">
            <FolderGit2 size={14} />
            <span>{project?.name || "Choose a project"}</span>
            <ChevronDown size={12} />
          </button>
          <nav className="kide-menubar" onMouseLeave={() => setMenuOpen(null)} aria-label="Menu">
            {menuItems.map((m) => (
              <div key={m.id} className="kide-menu">
                <button type="button" className={menuOpen === m.id ? "active" : ""}
                        onClick={() => setMenuOpen(menuOpen === m.id ? null : m.id)}
                        onMouseEnter={() => { if (menuOpen) setMenuOpen(m.id); }}>
                  {m.label}
                </button>
                {menuOpen === m.id && (
                  <div className="kide-menu-drop" role="menu">
                    {m.actions.map((a) => (
                      <button key={a.label} type="button" role="menuitem" onClick={() => { setMenuOpen(null); a.run(); }}>{a.label}</button>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </nav>
        </div>
        <button type="button" className="kt-command" onClick={() => setPaletteOpen(true)}>
          <Search size={13} aria-hidden />
          <span>Search files and commands</span>
          <kbd>{MOD} P</kbd>
        </button>
        <div className="kt-right">
          <div className="kt-layout" role="group" aria-label="Layout">
            <button type="button" className={sidebarOpen ? "on" : ""} aria-pressed={sidebarOpen} title={`Files and tools (${MOD}+B)`} aria-label="Toggle side bar" onClick={() => setSidebarOpen((v) => !v)}><PanelLeft size={15} /></button>
            <button type="button" className={bottomOpen ? "on" : ""} aria-pressed={bottomOpen} title={`Terminal and problems (${MOD}+J)`} aria-label="Toggle panel" onClick={() => setBottomOpen((v) => !v)}><PanelBottom size={15} /></button>
            <button type="button" className={agentOpen ? "on" : ""} aria-pressed={agentOpen} title={`Agent (${MOD}+L)`} aria-label="Toggle agent" onClick={() => setAgentOpen((v) => !v)}><PanelRight size={15} /></button>
          </div>
          <button type="button" className="kicon" onClick={toggle} title={theme === "dark" ? "Switch to light" : "Switch to dark"} aria-label={theme === "dark" ? "Switch to light" : "Switch to dark"}>
            {theme === "dark" ? <Sun size={14} /> : <Moon size={14} />}
          </button>
          <button type="button" className="kt-agents" onClick={() => nav(`/app/agents/${projectId}`)} title="Background agents for this project">
            <Bot size={14} />Agents{agentStats.running > 0 && <span className="kt-dot" aria-label={`${agentStats.running} running`} />}
          </button>
        </div>
      </header>

      <ProjectPicker open={pickerOpen} onClose={() => setPickerOpen(false)} title="Open a project" onSelect={(p) => nav(`/app/ide/${p.id}`)} />

      <div className="kide-body">
        <nav className="kide-activity" aria-label="Views">
          {activities.map(({ id, label, icon: Icon, badge, keys }) => (
            <button key={id} type="button" className={activity === id && sidebarOpen ? "active" : ""} title={keys ? `${label} (${keys})` : label} aria-label={label}
                    aria-pressed={activity === id && sidebarOpen} onClick={() => openActivity(id)}>
              <Icon size={18} />
              {!!badge && <span className="kide-badge">{badge > 99 ? "99+" : badge}</span>}
            </button>
          ))}
          <div className="spacer" />
          <button type="button" className={activity === "settings" && sidebarOpen ? "active" : ""} title="Editor settings" aria-label="Editor settings" onClick={() => openActivity("settings")}>
            <SettingsIcon size={18} />
          </button>
        </nav>

        {sidebarOpen && (
          <>
            <aside className="kide-sidebar" aria-label={ACTIVITY_LABEL[activity]}>
              <div className="kide-side-head">
                <span>{ACTIVITY_LABEL[activity] ?? activity}</span>
              </div>
              <div className="kide-side-body">
                {activity === "files" && (
                  <>
                    {tabs.length > 0 && (
                      <section className="kfx-section">
                        <button type="button" className="kfx-head" aria-expanded={openEditorsOpen} onClick={() => setOpenEditorsOpen((v) => !v)}>
                          <ChevronRight size={13} className={openEditorsOpen ? "open" : ""} /><span>Open editors</span>
                          <span className="ksc-count">{tabs.length}</span>
                        </button>
                        {openEditorsOpen && tabs.map((t) => {
                          const name = t.path.split("/").pop() || t.path;
                          return (
                            <div key={t.path} className={`kfx-open ${activePath === t.path ? "active" : ""}`} role="button" tabIndex={0}
                                 onClick={() => setActivePath(t.path)} onKeyDown={(e) => e.key === "Enter" && setActivePath(t.path)} title={t.path}>
                              <button type="button" className="kfx-close" aria-label={`Close ${name}`} onClick={(e) => { e.stopPropagation(); closeTab(t.path); }}>
                                {t.dirty ? <span className="kfx-dirty" aria-label="Unsaved" /> : <X size={12} />}
                              </button>
                              <FileIcon name={name} />
                              <span className="ft-name">{name}</span>
                              <span className="kfx-dir">{t.path.slice(0, -name.length).replace(/\/$/, "")}</span>
                            </div>
                          );
                        })}
                      </section>
                    )}
                    <section className="kfx-section kfx-project">
                      <div className="kfx-head kfx-head-row">
                        <button type="button" className="kfx-head" aria-expanded={projectOpen} onClick={() => setProjectOpen((v) => !v)}>
                          <ChevronRight size={13} className={projectOpen ? "open" : ""} /><span>{project?.name || "Project"}</span>
                        </button>
                        <span className="kfx-actions">
                          <button type="button" className="kicon" title="New file" aria-label="New file" onClick={() => setCreateKind("file")}><FilePlus2 size={14} /></button>
                          <button type="button" className="kicon" title="New folder" aria-label="New folder" onClick={() => setCreateKind("folder")}><FolderPlus size={14} /></button>
                          <button type="button" className="kicon" title="Refresh" aria-label="Refresh" onClick={() => void loadTree()}><RefreshCw size={13} /></button>
                          <button type="button" className="kicon" title="Collapse folders" aria-label="Collapse folders" onClick={() => setCollapseSignal((n) => n + 1)}><ListCollapse size={14} /></button>
                        </span>
                      </div>
                      {createKind && (
                        <form className="kide-create" onSubmit={createEntry}>
                          {createKind === "folder" ? <FolderPlus size={14} /> : <FilePlus2 size={14} />}
                          <input autoFocus placeholder={createKind === "folder" ? "Folder name, for example src/components" : "File name, for example src/app.ts"} value={newPath}
                                 onChange={(e) => setNewPath(e.target.value)} onBlur={() => { if (!newPath.trim()) setCreateKind(null); }}
                                 onKeyDown={(e) => { if (e.key === "Escape") { setCreateKind(null); setNewPath(""); } }} />
                        </form>
                      )}
                      {projectOpen && (entries.length === 0 ? (
                        <div className="ksc-start">
                          <Files size={20} />
                          <strong>This project is empty</strong>
                          <p>Create a file, import a repository, or ask the agent to scaffold one.</p>
                          <button type="button" className="kbtn kbtn-primary kbtn-sm" onClick={() => setCreateKind("file")}>New file</button>
                        </div>
                      ) : (
                        <FileTreeView nodes={tree} activePath={activePath} onOpen={(p) => void openFile(p)} decorations={gitDecorations} collapseSignal={collapseSignal}
                                      onRenameTo={renameTo} onDelete={(path) => void deletePath(path)} rootPath={project?.local_path}
                                      onNewFile={(dir) => { setNewPath(dir ? `${dir}/` : ""); setCreateKind("file"); }}
                                      onNewFolder={(dir) => { setNewPath(dir ? `${dir}/` : ""); setCreateKind("folder"); }}
                                      onOpenTerminal={(dir) => { setTermAt({ dir, n: Date.now() }); setBottomTab("terminal"); setBottomOpen(true); }} />
                      ))}
                    </section>
                  </>
                )}
                {activity === "search" && <SearchView projectId={projectId} onOpen={(path, line) => void openFile(path, line)} />}
                {activity === "git" && (
                  <SourceControlView projectId={projectId} project={project} status={gitStatus} log={gitLog} checkpoints={checkpoints}
                                     dirty={tabs.filter((t) => t.dirty).map((t) => t.path)} dialog={dialog} dirs={new Set(entries.filter((e) => e.type !== "file").map((e) => e.path))}
                                     onRefresh={refreshGit} onOpen={(f) => void openFile(f)} onError={setError}
                                     onLog={(m) => setOutputLog((o) => o + m + "\n")}
                                     onRestoreCheckpoint={async (id) => {
                                       await api.restoreCheckpoint(projectId, id);
                                       await loadTree();
                                       if (activePath) await openFile(activePath);
                                       await refreshCheckpoints();
                                     }} />
                )}
                {activity === "diff" && (
                  <ChangesView projectId={projectId} changes={fileChanges} setChanges={setFileChanges} activeCheckpointId={activeCheckpointId}
                               monacoTheme={activeTheme.monaco} openFile={(path) => openFile(path)} reload={loadTree} onError={setError}
                               onLog={(m) => setOutputLog((o) => o + m + "\n")} />
                )}
                {activity === "extensions" && <ExtensionsView onRuntime={setExtRuntime} onError={setError} />}
                {activity === "settings" && (
                  <SettingsView prefs={prefs} update={updatePrefs} reset={resetPrefs} themes={allThemes} models={models} modelId={modelId} onModel={setModelId}
                                onBrowseThemes={() => setActivity("extensions")}
                                onOpenRules={() => void openFile(".saker/rules.md").catch(async () => { await api.writeFile(projectId, ".saker/rules.md", "# Project rules\n\n"); await loadTree(); await openFile(".saker/rules.md"); })} />
                )}
              </div>
            </aside>
            <div className="kide-splitter-v" onMouseDown={sidebar.beginDrag("x")} />
          </>
        )}

        <div className="kide-maincol">
          <section className="kide-center" hidden={panelMax && bottomOpen}>
            {tabs.length > 0 && (
              <div className="kide-tabs" role="tablist">
                {tabs.map((t) => {
                  const name = t.path.split("/").pop() || t.path;
                  const dupe = tabs.some((o) => o !== t && (o.path.split("/").pop() === name));
                  return (
                    <div key={t.path} role="tab" aria-selected={activePath === t.path} className={`kide-tab ${activePath === t.path ? "active" : ""} ${t.dirty ? "dirty" : ""}`}
                         title={t.path} onClick={() => setActivePath(t.path)} onAuxClick={(e) => { if (e.button === 1) closeTab(t.path); }}>
                      <FileIcon name={name} />
                      <span className="kide-tab-name">{name}</span>
                      {dupe && <span className="kide-tab-dir">{t.path.split("/").slice(-2, -1)[0]}</span>}
                      <button type="button" className="x" aria-label={`Close ${name}`} onClick={(e) => { e.stopPropagation(); closeTab(t.path); }}>
                        <span className="dot" aria-hidden /><X size={13} />
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
            {activeTab && (
              <div className="kide-crumbs">
                <nav aria-label="Path">
                  {crumbs.map((c, i) => (
                    <span key={`${c}-${i}`} className={i === crumbs.length - 1 ? "last" : ""}>
                      {i === crumbs.length - 1 && <FileIcon name={c} />}{c}{i < crumbs.length - 1 && <ChevronRight size={12} />}
                    </span>
                  ))}
                </nav>
                <button type="button" className="kide-ai-btn" onClick={() => setInlineOpen(true)} title={`Edit with AI (${MOD}+K)`}>
                  <Sparkles size={13} />Edit with AI<kbd>{MOD} K</kbd>
                </button>
              </div>
            )}
            <div className="kide-editor">
              {activeTab ? (
                <Editor
                  height="100%"
                  theme={activeTheme.monaco}
                  path={activeTab.path}
                  value={activeTab.content}
                  beforeMount={(monaco) => { defineSakerThemes(monaco); registerExtensionThemes(monaco, extRuntime.themes || []); }}
                  onChange={(v) => {
                    const text = v || "";
                    setTabs((prev) => prev.map((t) => (t.path === activeTab.path ? { ...t, content: text, dirty: true } : t)));
                    if (changeTimer.current) window.clearTimeout(changeTimer.current);
                    changeTimer.current = window.setTimeout(() => sharedLspBridge.didChange(activeTab.path, text), 400);
                    if (prefs.autoSave) {
                      if (autoSaveTimer.current) window.clearTimeout(autoSaveTimer.current);
                      autoSaveTimer.current = window.setTimeout(() => void api.writeFile(projectId, activeTab.path, text)
                        .then(() => setTabs((prev) => prev.map((t) => (t.path === activeTab.path && t.content === text ? { ...t, dirty: false } : t)))), 1000);
                    }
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
                      if (e.target.type !== monaco.editor.MouseTargetType.GUTTER_GLYPH_MARGIN && e.target.type !== monaco.editor.MouseTargetType.GUTTER_LINE_NUMBERS) return;
                      const line = e.target.position?.lineNumber;
                      const path = ed.getModel()?.uri.path.replace(/^\//, "") || activePath;
                      if (!line || !path) return;
                      setBreakpoints((prev) => {
                        const cur = new Set(prev[path] || []);
                        if (cur.has(line)) cur.delete(line); else cur.add(line);
                        const next = { ...prev, [path]: [...cur].sort((a, b) => a - b) };
                        const deco = (next[path] || []).map((ln) => ({ range: new monaco.Range(ln, 1, ln, 1), options: { isWholeLine: true, glyphMarginClassName: "kide-bp-glyph", linesDecorationsClassName: "kide-bp-line" } }));
                        bpDecorations.current = ed.deltaDecorations(bpDecorations.current, deco);
                        return next;
                      });
                    });
                    setMonacoReady((n) => n + 1);
                  }}
                  options={{
                    fontFamily: "'JetBrains Mono Variable', 'JetBrains Mono', 'Cascadia Code', 'SF Mono', ui-monospace, monospace",
                    fontLigatures: prefs.ligatures,
                    fontSize: prefs.fontSize,
                    lineHeight: Math.round(prefs.fontSize * 1.6),
                    tabSize: prefs.tabSize,
                    wordWrap: prefs.wordWrap ? "on" : "off",
                    minimap: { enabled: prefs.minimap, renderCharacters: false, scale: 1, side: "right", showSlider: "mouseover" },
                    automaticLayout: true,
                    smoothScrolling: true,
                    cursorBlinking: "smooth",
                    cursorSmoothCaretAnimation: "on",
                    glyphMargin: true,
                    padding: { top: 10, bottom: 10 },
                    renderLineHighlight: "all",
                    bracketPairColorization: { enabled: true },
                    guides: { bracketPairs: "active", indentation: true },
                    stickyScroll: { enabled: true },
                    scrollbar: { verticalScrollbarSize: 10, horizontalScrollbarSize: 10, useShadows: false },
                    inlineSuggest: { enabled: prefs.inlineSuggestions },
                    overviewRulerBorder: false,
                    hideCursorInOverviewRuler: true,
                  }}
                />
              ) : (
                <div className="kide-editor-empty kide-welcome">
                  <span className="kide-welcome-mark"><SakerMark size={28} /></span>
                  <h2>{project?.name || "Your project"}</h2>
                  <p className="muted">Open a file, or ask the agent to make a change. It runs your tests before it hands the change back.</p>
                  <div className="kide-welcome-actions">
                    <button type="button" className="kbtn" onClick={() => setPaletteOpen(true)}><Search size={14} />Open a file</button>
                    <button type="button" className="kbtn" onClick={() => { setActivity("files"); setSidebarOpen(true); setCreateKind("file"); }}><FilePlus2 size={14} />New file</button>
                    <button type="button" className="kbtn" onClick={() => { setAgentOpen(true); window.setTimeout(() => document.querySelector<HTMLTextAreaElement>(".kide-composer textarea")?.focus(), 0); }}><Bot size={14} />Ask the agent</button>
                  </div>
                  <dl className="kide-keys">
                    <div><dt>Go to a file or command</dt><dd><kbd>{MOD}</kbd><kbd>P</kbd></dd></div>
                    <div><dt>Edit with AI</dt><dd><kbd>{MOD}</kbd><kbd>K</kbd></dd></div>
                    <div><dt>Ask the agent</dt><dd><kbd>{MOD}</kbd><kbd>L</kbd></dd></div>
                    <div><dt>Terminal and problems</dt><dd><kbd>{MOD}</kbd><kbd>J</kbd></dd></div>
                    <div><dt>Save</dt><dd><kbd>{MOD}</kbd><kbd>S</kbd></dd></div>
                  </dl>
                </div>
              )}
              {inlineOpen && activeTab && (
                <form className="kide-inline-edit" onSubmit={(e) => { e.preventDefault(); void runInlineEdit(false); }}>
                  <div className="kide-inline-row">
                    <Sparkles size={15} className="kide-inline-icon" />
                    <input autoFocus value={inlineInstruction} onChange={(e) => setInlineInstruction(e.target.value)}
                           onKeyDown={(e) => { if (e.key === "Escape") setInlineOpen(false); }}
                           placeholder={selection ? "Describe the change to the selected code" : `Describe the change to ${activeTab.path.split("/").pop()}`} />
                    <button type="button" className="kicon" aria-label="Close" onClick={() => setInlineOpen(false)}><X size={14} /></button>
                  </div>
                  <div className="kide-inline-foot">
                    <span>{selection ? `${selection.split("\n").length} selected line${selection.split("\n").length === 1 ? "" : "s"}` : "Whole file"} · {models.find((m) => m.id === modelId)?.name || "Auto"}</span>
                    <button type="submit" className="kbtn kbtn-sm" disabled={busy || !inlineInstruction.trim()}>Review first</button>
                    <button type="button" className="kbtn kbtn-primary kbtn-sm" disabled={busy || !inlineInstruction.trim()} onClick={() => void runInlineEdit(true)}>Apply</button>
                  </div>
                </form>
              )}
            </div>
          </section>

          {bottomOpen && (
            <>
              {!panelMax && <div className="kide-splitter-h" onMouseDown={bottomPane.beginDrag("y", true)} />}
              <div className={`kide-bottom ${panelMax ? "max" : ""}`}>
                <div className="kide-bottom-tabs" role="tablist">
                  {([
                    ["terminal", "Terminal", TerminalIcon, 0],
                    ["problems", "Problems", CircleX, errorCount + warningCount],
                    ["output", "Output", ListTree, 0],
                    ["debug", "Debug", Bug, 0],
                  ] as [BottomTab, string, typeof Files, number][]).map(([t, label, Icon, count]) => (
                    <button key={t} type="button" role="tab" aria-selected={bottomTab === t} className={bottomTab === t ? "active" : ""} onClick={() => setBottomTab(t)}>
                      <Icon size={13} />{label}{count > 0 && <span className="kide-count">{count}</span>}
                    </button>
                  ))}
                  <div className="grow" />
                  <button type="button" className="kicon" title={panelMax ? "Restore panel" : "Maximise panel"} aria-label={panelMax ? "Restore panel" : "Maximise panel"} onClick={() => setPanelMax((v) => !v)}>
                    {panelMax ? <Minimize2 size={13} /> : <Maximize2 size={13} />}
                  </button>
                  <button type="button" className="kicon" title={`Close panel (${MOD}+J)`} aria-label="Close panel" onClick={() => { setBottomOpen(false); setPanelMax(false); }}><X size={14} /></button>
                </div>
                <div className="kide-bottom-body">
                  {bottomTab === "terminal" && <TerminalPanel projectId={projectId} sandboxId={fleetSandboxId} active={bottomTab === "terminal"}
                                                               localPath={project?.local_path && isDesktopShell() ? project.local_path : null} openAt={termAt} />}
                  {bottomTab === "problems" && (
                    <ProblemsPanel projectId={projectId} activePath={activePath} problems={problems} onProblems={setProblems} managedExternally
                                   onOpen={(path, line) => void openFile(path, line)} />
                  )}
                  {bottomTab === "output" && (
                    outputLog || terminalOut ? <pre className="kide-output">{outputLog}{terminalOut}</pre> : <p className="kide-panel-empty">Messages from Git, extensions and sandbox commands appear here.</p>
                  )}
                  {bottomTab === "debug" && (
                    <>
                      <DebugPanel projectId={projectId} activePath={activePath} breakpoints={activePath ? breakpoints[activePath] || [] : []} onLog={(line) => setDebugLog((d) => `${d}${line}\n`)} />
                      {debugLog && <pre className="kide-output">{debugLog}</pre>}
                    </>
                  )}
                </div>
                {(bottomTab === "output" || pendingApproveCmd || pendingApproveTaskId) && (
                  <form className="kide-term-input" onSubmit={(e) => { e.preventDefault(); const c = termCmd; setTermCmd(""); if (c.trim()) void runTerminal(c); }}>
                    <TerminalIcon size={13} aria-hidden />
                    <input value={termCmd} onChange={(e) => setTermCmd(e.target.value)} placeholder="Run a command in the project sandbox" aria-label="Command" />
                    {(pendingApproveCmd || pendingApproveTaskId) && (
                      <span className="kide-approve">
                        <span>Needs approval{pendingApproveCmd ? `: ${pendingApproveCmd.slice(0, 48)}` : ""}</span>
                        <button type="button" className="kbtn kbtn-primary kbtn-sm" onClick={() => void approvePending()} disabled={busy}>Approve</button>
                        {pendingApproveTaskId && <button type="button" className="kbtn kbtn-sm" onClick={() => void rejectPending()} disabled={busy}>Reject</button>}
                      </span>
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
            <aside className="kide-agent" aria-label="Agent">
              <div className="kide-side-head">
                <span>Agent</span>
                <div className="kide-side-actions">
                  <button type="button" className="kicon" title="New conversation" aria-label="New conversation" onClick={() => { setMessages([]); setActivityEvents([]); setPrompt(""); }}><SquarePen size={14} /></button>
                  <button type="button" className="kicon" title="Close agent" aria-label="Close agent" onClick={() => setAgentOpen(false)}><X size={14} /></button>
                </div>
              </div>
              <div className="kide-agent-thread">
                {messages.length > 0 ? (
                  <div className="kide-agent-log">
                    {messages.map((m, i) => m.role === "user" ? (
                      <div key={i} className="kmsg-user">{m.text}</div>
                    ) : m.role === "assistant" ? (
                      <div key={i} className="kmsg-assistant"><ChatMarkdown text={m.text} /></div>
                    ) : (
                      <div key={i} className="kmsg-note">{m.text}</div>
                    ))}
                    {busy && <div className="kmsg-note kmsg-working"><span className="sb-pulse" />Working…</div>}
                  </div>
                ) : activityEvents.length === 0 ? (
                  <div className="kide-agent-empty">
                    <span className="kide-agent-empty-icon"><Bot size={18} aria-hidden /></span>
                    <strong>Ask about this project or hand the agent a change.</strong>
                    <p className="muted">It plans, edits across files, and runs your tests before it hands the change back. You review every change before it's kept.</p>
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
              {(pendingApproveCmd || pendingApproveTaskId) && (
                <div className="kide-approval" role="alert">
                  <strong>The agent wants to run a command</strong>
                  {pendingApproveCmd && <code>{pendingApproveCmd}</code>}
                  <div>
                    {pendingApproveTaskId && <button type="button" className="kbtn kbtn-sm" disabled={busy} onClick={() => void rejectPending()}>Reject</button>}
                    <button type="button" className="kbtn kbtn-primary kbtn-sm" disabled={busy} onClick={() => void approvePending()}>Approve and run</button>
                  </div>
                </div>
              )}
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
                  placeholder="Ask, plan or make a change…"
                  permissionMode={permissionMode}
                  onPermissionModeChange={setPermissionMode}
                  onOpenMcp={() => nav("/app/customize/tools")}
                  onOpenSkills={() => nav("/app/customize/skills")}
                  mentionFiles={entries.filter((e) => e.type === "file").map((e) => e.path).slice(0, 400)}
                  contextChips={selection ? [{ id: "sel", label: `${selection.split("\n").length} selected line${selection.split("\n").length === 1 ? "" : "s"}`, onRemove: () => setSelection("") }] : []}
                  onAttachFiles={(files) => {
                    void (async () => {
                      try {
                        const uploaded: string[] = [];
                        for (const file of Array.from(files)) uploaded.push((await api.uploadFile(file, projectId)).path);
                        setPrompt((p) => `${p}${p ? "\n" : ""}Attachments: ${uploaded.join(", ")}`);
                      } catch (e) {
                        setError(e instanceof Error ? e.message : "Upload failed");
                      }
                    })();
                  }}
                />
              </div>
            </aside>
          </>
        )}
      </div>

      {error && (
        <div className="kide-toast" role="alert">
          <CircleX size={14} /><span>{error}</span>
          <button type="button" className="kicon" aria-label="Dismiss" onClick={() => setError("")}><X size={13} /></button>
        </div>
      )}

      <footer className="kide-statusbar">
        <button type="button" className="sb-item sb-branch" onClick={() => openActivity("git")} title="Source control">
          <GitBranch size={12} />{!gitStatus?.is_repo ? "No repository" : !gitStatus.branch || gitStatus.branch === "HEAD" ? (gitLog.length ? "Detached" : "New repository") : gitStatus.branch}{gitChanges > 0 && <span>·{gitChanges}</span>}
        </button>
        <button type="button" className="sb-item" onClick={() => { setBottomTab("problems"); setBottomOpen(true); }} title="Problems">
          <CircleX size={12} />{errorCount}<TriangleAlert size={12} />{warningCount}
        </button>
        {(agentStats.running > 0 || busy) && <span className="sb-item sb-agent"><span className="sb-pulse" />Agent working</span>}
        <span className="sb-grow" />
        {activeTab && <span className="sb-item">Ln {cursor.line}, Col {cursor.col}</span>}
        {activeTab && <span className="sb-item">Spaces: {prefs.tabSize}</span>}
        {activeTab && <span className="sb-item">{languageOf(activePath)}</span>}
        {activeTab && lspStatus && <span className="sb-item" title={lspStatus === "ready" ? "Language server connected" : "No language server for this file"}><span className={`sb-led ${lspStatus === "ready" ? "on" : ""}`} />{lspStatus === "ready" ? "Language server" : "No language server"}</span>}
        <span className="sb-item">{models.find((m) => m.id === modelId)?.name || "Auto"}</span>
        <span className="sb-item" title={project?.local_path || "Files live on Saker's cloud computer"}>{project?.local_path ? "This computer" : "Cloud"}</span>
      </footer>

      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} actions={paletteActions} />
      {dialog.element}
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

// The editor's recent agent runs per project (this device), sent with each run as its memory.
function ideRuns(projectId: string): string[] {
  try { const v = JSON.parse(localStorage.getItem(`saker_ide_runs:${projectId}`) || "[]"); return Array.isArray(v) ? v.slice(-12) : []; }
  catch { return []; }
}
function rememberIdeRun(projectId: string, taskId: string) {
  try { localStorage.setItem(`saker_ide_runs:${projectId}`, JSON.stringify([...ideRuns(projectId), taskId].slice(-12))); }
  catch { /* not kept */ }
}
