import "../ide/monacoSetup";
import * as monaco from "monaco-editor";
import type { editor as MonacoEditor } from "monaco-editor";
import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  ArrowDownToLine, ArrowUpFromLine, Blocks, Bot, Bug, ChevronDown, ChevronRight, CircleX, FileDiff, FilePlus2, Files, FileWarning, FolderGit2, FolderPlus, GitBranch, ListCollapse, ListTree, Maximize2,
  Minimize2, Moon, PanelBottom, PanelLeft, PanelRight, RefreshCw, Search, Settings as SettingsIcon, Sparkles, Sun, Terminal as TerminalIcon, TriangleAlert, X,
} from "lucide-react";
import { SakerMark } from "../components/AppSwitch";
import ProjectPicker from "../components/ProjectPicker";
import { api, type AgentTask, type GitBlame, type GitChange, type GitCommit, type GitStatus, type Project } from "../lib/api";
import { canLinkFolders, isDesktopShell, linkFolder, pickFolder } from "../lib/desktop";
import { friendlyError } from "../lib/friendlyError";
import { usePageTitle } from "../lib/pageTitle";
import { useTheme } from "../lib/theme";
import AgentPane, { type AgentHandle } from "../ide/AgentPane";
import CommandPalette, { type PaletteItem } from "../ide/CommandPalette";
import { findByKeys, importKeybindings, keysOf, loadKeys, pressed, saveKeys, showKeys, type Command, type KeyMap } from "../ide/commands";
import { parseJsonc, type Breakpoint } from "../ide/dap";
import DebugView, { DebugBar, type DebugHandle } from "../ide/DebugView";
import DiffPane, { type DiffDoc } from "../ide/DiffPane";
import EditorGroup, { type Group, type TabInfo } from "../ide/EditorGroup";
import { fetchInstalledExtensions, type ExtensionRuntime } from "../ide/extensions";
import { buildFileTree } from "../ide/fileTree";
import FileTreeView, { FileIcon } from "../ide/FileTreeView";
import { canPrettier, loadPrettierConfig, prettify, registerPrettier, type PrettierConfig } from "../ide/format";
import { BUILT_IN, toolsFor } from "../ide/languageServers";
import { LanguageServers, RUN_ACTION, type LspProblem } from "../ide/lsp";
import { ensureModel, isTsFile, languageFor, languageLabel, modelOf, pathOf, setText, setUpTypeScript, shareProjectWithTypeScript, useBuiltInTypeScript } from "../ide/models";
import MonacoPane, { type Proposal } from "../ide/MonacoPane";
import { BUILTIN_THEMES, defineSakerThemes, registerExtensionThemes, registerSnippets } from "../ide/monacoThemes";
import { watchFolder } from "../ide/native";
import OutlineView, { symbolsOf } from "../ide/OutlineView";
import { BINARY, IMAGE, ImagePreview, MarkdownPreview } from "../ide/Preview";
import ProblemsPanel, { type IdeProblem } from "../ide/ProblemsPanel";
import { findTasks, runFileCommand, type Task } from "../ide/run";
import TerminalPanel from "../ide/TerminalPanel";
import { useIdeDialog } from "../ide/useIdeDialog";
import { fromVsCode, useIdePrefs } from "../ide/useIdePrefs";
import { useResizable } from "../ide/useResizable";
import ChangesView, { type FileChange } from "../ide/views/ChangesView";
import ExtensionsView from "../ide/views/ExtensionsView";
import SearchView from "../ide/views/SearchView";
import SettingsView from "../ide/views/SettingsView";
import ShortcutsView from "../ide/views/ShortcutsView";
import SourceControlView from "../ide/views/SourceControlView";
import { rememberIdeProject } from "./IdeStart";
import "../styles/ide.css";

type Ed = MonacoEditor.IStandaloneCodeEditor;
/** An open file. Its text is in the Monaco model; `saved` is what's on disk as far as we know. */
type Doc = { saved: string; dirty: boolean; /** Different on disk now, while there are unsaved edits here. */ conflict?: string; gone?: boolean; picture?: boolean; binary?: boolean };
type Activity = "files" | "search" | "git" | "debug" | "extensions" | "settings" | "diff";
type BottomTab = "terminal" | "problems" | "output" | "debug";
type Saved = { groups: Group[]; drafts: Record<string, { text: string; base: string }>; breakpoints?: Record<string, Breakpoint[]> };

const ACTIVITY_LABEL: Record<Activity, string> = { files: "Explorer", search: "Search", git: "Source control", debug: "Run and debug", extensions: "Extensions", settings: "Settings", diff: "Review changes" };
const MAC = typeof navigator !== "undefined" && /Mac/.test(navigator.platform);
const WINDOWS = typeof navigator !== "undefined" && /Win/.test(navigator.platform);
const EMPTY: Group = { tabs: [], active: null };
const isFile = (id: string) => !/^(diff|md|keys):/.test(id);

let globalsReady = false;
function setUpMonaco() {
  if (globalsReady) return;
  globalsReady = true;
  defineSakerThemes(monaco);
  setUpTypeScript(monaco);
  monaco.editor.registerCommand(RUN_ACTION, (_a, run: () => void) => run());
  void import("emmet-monaco-es").then(({ emmetHTML, emmetCSS, emmetJSX }) => { emmetHTML(monaco as never, ["html", "php", "handlebars"]); emmetCSS(monaco as never, ["css", "scss", "less"]); emmetJSX(monaco as never, ["javascript", "typescript"]); }).catch(() => undefined);
}

export default function IdeWorkspace() {
  const { projectId = "" } = useParams();
  const nav = useNavigate();
  const { theme, toggle } = useTheme();
  const sidebar = useResizable("sidebar", 260, 180, 520);
  const agentPane = useResizable("agent", 380, 300, 760);
  const bottomPane = useResizable("bottom2", 240, 100, 900);
  const split = useResizable("split", Math.round(window.innerWidth / 3.4), 200, 1600);
  const { prefs, update: updatePrefs, reset: resetPrefs, setProject: setProjectPrefs, fromProject } = useIdePrefs();
  const dialog = useIdeDialog();
  const wide = useMemo(() => window.innerWidth > 1100, []);

  const [project, setProject] = useState<Project | null>(null);
  const [entries, setEntries] = useState<{ path: string; type: string }[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [docs, setDocs] = useState<Record<string, Doc>>({});
  const [diffs, setDiffs] = useState<Record<string, DiffDoc>>({});
  const [groups, setGroups] = useState<Group[]>([EMPTY]);
  const [focused, setFocused] = useState(0);
  const [activity, setActivity] = useState<Activity>("files");
  const [sidebarOpen, setSidebarOpen] = useState(window.innerWidth > 760);
  const [agentOpen, setAgentOpen] = useState(wide);
  const [bottomOpen, setBottomOpen] = useState(false);
  const [bottomTab, setBottomTab] = useState<BottomTab>("terminal");
  const [terminalUsed, setTerminalUsed] = useState(false);
  const [panelMax, setPanelMax] = useState(false);
  const [zen, setZen] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [palette, setPalette] = useState<string | null>(null);
  const [pick, setPick] = useState<{ title: string; items: PaletteItem[]; create?: (t: string) => PaletteItem | null } | null>(null);
  const [menuOpen, setMenuOpen] = useState<string | null>(null);
  const [inlineOpen, setInlineOpen] = useState(false);
  const [inlineText, setInlineText] = useState("");
  const [inlineBusy, setInlineBusy] = useState(false);
  const [proposal, setProposal] = useState<Proposal | null>(null);
  const [cursor, setCursor] = useState({ line: 1, col: 1, selected: 0, text: "" });
  const [selection, setSelection] = useState<{ text: string; line: number } | null>(null);
  const [createKind, setCreateKind] = useState<"file" | "folder" | null>(null);
  const [newPath, setNewPath] = useState("");
  const [fileChanges, setFileChanges] = useState<FileChange[]>([]);
  const [checkpoints, setCheckpoints] = useState<{ task_id: string; files?: string[]; updated_at?: string }[]>([]);
  const [activeCheckpointId, setActiveCheckpointId] = useState<string | null>(null);
  const [models, setModels] = useState<{ id: string; configured: boolean; name: string; popular?: boolean; tier?: string; provider?: string; plan_locked?: boolean }[]>([]);
  const [modelId, setModelIdRaw] = useState(() => { try { return localStorage.getItem("saker_ide_model") || "auto"; } catch { return "auto"; } });
  const setModelId = (id: string) => { setModelIdRaw(id); try { localStorage.setItem("saker_ide_model", id); } catch { /* not kept */ } };
  const [error, setError] = useState("");
  const [output, setOutput] = useState("");
  const [debugLog, setDebugLog] = useState<{ text: string; kind: string }[]>([]);
  const [debugState, setDebugState] = useState<"off" | "running" | "stopped">("off");
  const [stoppedAt, setStoppedAt] = useState<{ path: string; line: number } | null>(null);
  const [breakpoints, setBreakpoints] = useState<Record<string, Breakpoint[]>>({});
  const [agentBusy, setAgentBusy] = useState(false);
  const [git, setGit] = useState<GitStatus | null>(null);
  const [gitLog, setGitLog] = useState<GitCommit[]>([]);
  const [committed, setCommitted] = useState<Record<string, string | null>>({});
  const [blames, setBlames] = useState<Record<string, GitBlame>>({});
  const [extRuntime, setExtRuntime] = useState<ExtensionRuntime>({});
  const [closedProblems, setClosedProblems] = useState<Record<string, LspProblem[]>>({});
  const [markers, setMarkers] = useState<IdeProblem[]>([]);
  const [, setLspTick] = useState(0);
  const [collapseSignal, setCollapseSignal] = useState(0);
  const [reveal, setReveal] = useState<string | null>(null);
  const [open, setOpen] = useState({ editors: true, project: true, outline: false });
  const [termAt, setTermAt] = useState<{ dir: string; n: number } | null>(null);
  const [runAt, setRunAt] = useState<{ name: string; command: string; dir?: string; n: number; typeOnly?: boolean } | null>(null);
  const [searchSeed, setSearchSeed] = useState<{ text: string; n: number } | null>(null);
  const [recent, setRecent] = useState<string[]>([]);
  const [keyMap, setKeyMapState] = useState<KeyMap>(loadKeys);
  const setKeyMap = (m: KeyMap) => { setKeyMapState(m); saveKeys(m); };

  const editors = useRef<(Ed | null)[]>([null, null]);
  const agent = useRef<AgentHandle>(null);
  const dbg = useRef<DebugHandle>(null);
  const lsp = useRef<LanguageServers | null>(null);
  const prettier = useRef<PrettierConfig>({});
  const savedVersion = useRef(new Map<string, number>());
  const saving = useRef(new Map<string, Promise<boolean>>());
  const history = useRef<{ list: { path: string; line: number }[]; at: number }>({ list: [], at: -1 });
  const closedTabs = useRef<string[]>([]);
  const autoSaveTimers = useRef(new Map<string, number>());
  const settingsFile = useRef<HTMLInputElement>(null);
  const live = useRef({ docs, groups, focused, prefs, project, entries, breakpoints, modelId, diffs });
  live.current = { docs, groups, focused, prefs, project, entries, breakpoints, modelId, diffs };

  const group = groups[focused] || groups[0];
  const activeId = group.active;
  const activePath = activeId && isFile(activeId) ? activeId : null;
  const files = useMemo(() => entries.filter((e) => e.type === "file").map((e) => e.path), [entries]);
  const fileSet = useMemo(() => new Set(files), [files]);
  const tree = useMemo(() => buildFileTree(entries), [entries]);
  const localPath = project?.local_path || null;
  const onThisComputer = !!localPath && isDesktopShell();
  const ed = () => editors.current[live.current.focused] || editors.current[0];
  const log = useCallback((m: string) => setOutput((o) => `${o.slice(-60_000)}${m}\n`), []);
  const fail = useCallback((e: unknown) => setError(typeof e === "string" ? e : e instanceof Error ? e.message : friendlyError(e)), []);

  // ------------------------------------------------------------------ loading
  const loadTree = useCallback(async () => { setEntries((await api.fileTree(projectId)).entries); }, [projectId]);
  const refreshGit = useCallback(async () => {
    try {
      const s = await api.gitStatus(projectId);
      setGit(s);
      setGitLog(s.is_repo ? (await api.gitLog(projectId)).commits : []);
    } catch (e) {
      setGit({ is_repo: false, branch: null, staged: [], unstaged: [], untracked: [], conflicts: [], changes: [], upstream: null, ahead: 0, behind: 0, remote: false, clean: true });
      log(`Git: ${e instanceof Error ? e.message : e}`);
    }
    setCommitted({}); setBlames({});
  }, [projectId, log]);
  const refreshCheckpoints = useCallback(() => api.checkpoints(projectId).then((r) => setCheckpoints(r.checkpoints), () => setCheckpoints([])), [projectId]);

  useEffect(() => {
    setUpMonaco();
    rememberIdeProject(projectId);
    let gone = false;
    let unwatch: (() => void) | null = null;
    void (async () => {
      let p: Project | null = null;
      try { p = await api.project(projectId); if (!gone) setProject(p); } catch (e) { fail(e); }
      // A folder on this computer: make sure the app has it open, so files, search and commands reach it.
      if (p?.local_path && canLinkFolders()) {
        try {
          const status = await api.bridgeStatus(projectId).catch(() => null);
          if (!status?.online) await linkFolder(p.local_path, async () => (await api.bridgePair()).code);
        } catch { /* shown below if the files can't be read */ }
      }
      try { await loadTree(); } catch (e) { fail(p?.local_path ? `Couldn't open ${p.local_path} on this computer. Open it again from File › Open folder.` : e); }
      if (gone) return;
      setLoaded(true);
      const servers = new LanguageServers({
        monaco, projectId, localPath: p?.local_path && isDesktopShell() ? p.local_path : null, onState: () => setLspTick((n) => n + 1),
        onProblems: (path, list) => setClosedProblems((c) => ({ ...c, [path]: list })), onEditFiles: editFiles,
        // In the cloud the project's packages aren't installed next to the server, so "can't find" there means nothing.
        ignore: (x) => !(p?.local_path && isDesktopShell()) && /could not be resolved|is not accessed|is possibly unbound/i.test(x.message),
      });
      lsp.current = servers;
      await restore();
      void refreshGit();
      if (p?.local_path && isDesktopShell()) unwatch = await watchFolder(p.local_path, (c) => { if (!gone) onDisk(c.files, c.tree); });
      if (gone) unwatch?.();
    })();
    void api.models().then((m) => { setModels(m.models); if (!m.models.some((x) => x.id === live.current.modelId && x.configured && !x.plan_locked)) setModelIdRaw("auto"); }).catch(() => undefined);
    void refreshCheckpoints();
    void fetchInstalledExtensions().then((r) => setExtRuntime(r.runtime as ExtensionRuntime)).catch(() => undefined);
    const opener = monaco.editor.registerEditorOpener({
      openCodeEditor: (_src, uri, at) => {
        const path = pathOf(uri);
        if (!live.current.entries.some((e) => e.path === path)) { setError(`That's in an installed package, outside this project: ${path.split("/").slice(-2).join("/")}`); return true; }
        const pos = at && "startLineNumber" in at ? { line: at.startLineNumber, col: at.startColumn } : at ? { line: at.lineNumber, col: at.column } : undefined;
        void openFile(path, pos);
        return true;
      },
    });
    const format = registerPrettier(monaco, () => prettier.current, (m) => setError(m));
    let markerTimer = 0;
    const onMarkers = monaco.editor.onDidChangeMarkers(() => {
      window.clearTimeout(markerTimer);
      markerTimer = window.setTimeout(() => {
        const S = monaco.MarkerSeverity;
        setMarkers(monaco.editor.getModelMarkers({}).filter((m) => m.resource.scheme === "file" && m.severity >= S.Info && live.current.docs[pathOf(m.resource)]).map((m) => ({
          path: pathOf(m.resource), line: m.startLineNumber, column: m.startColumn, message: m.message, source: m.source || (m.owner === "language-server" ? undefined : languageLabel(monaco, m.owner)),
          severity: m.severity === S.Error ? "error" : m.severity === S.Warning ? "warning" : "info",
        })));
      }, 150);
    });
    return () => {
      gone = true; unwatch?.(); opener.dispose(); format.dispose(); onMarkers.dispose(); window.clearTimeout(markerTimer); lsp.current?.dispose(); lsp.current = null;
      monaco.editor.getModels().forEach((m) => { if (m.uri.scheme === "file") m.dispose(); });
    };
    // One project per mount (IdeDesktopGate gives each its own key).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId]);

  // The project's own settings, formatting rules and TypeScript files.
  const configKey = [".vscode/settings.json", ".prettierrc", ".prettierrc.json", "package.json", "tsconfig.json"].filter((f) => fileSet.has(f)).join();
  useEffect(() => {
    if (!loaded) return;
    const read = (f: string) => api.readFile(projectId, f).then((r) => r.content);
    void loadPrettierConfig(fileSet, read, parseJsonc).then((c) => { prettier.current = c; });
    if (fileSet.has(".vscode/settings.json")) void read(".vscode/settings.json").then((t) => setProjectPrefs(fromVsCode(parseJsonc(t)))).catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loaded, configKey]);
  const tsReady = useRef(false);
  const tsServer = lsp.current?.stateFor("typescript");
  const usesTs = !!activePath && isTsFile(activePath);
  useEffect(() => {
    useBuiltInTypeScript(monaco, tsServer !== "ready");
    if (!usesTs || tsServer === "ready" || tsReady.current) return;
    tsReady.current = true;
    void (async () => {
      const wanted = files.filter((f) => isTsFile(f) && !/\.(min|bundle)\.js$/.test(f)).slice(0, 400);
      const out: { path: string; content: string }[] = [];
      let size = 0;
      for (let i = 0; i < wanted.length && size < 6_000_000; i += 8) {
        const got = await Promise.all(wanted.slice(i, i + 8).map((path) => api.readFile(projectId, path).then((r) => ({ path, content: r.content }), () => null)));
        for (const g of got) if (g) { out.push(g); size += g.content.length; }
      }
      shareProjectWithTypeScript(monaco, out);
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [usesTs, tsServer]);

  // ------------------------------------------------------------------ files
  const markDirty = useCallback((path: string) => {
    const m = modelOf(monaco, path);
    if (!m) return;
    const dirty = m.getAlternativeVersionId() !== savedVersion.current.get(path);
    setDocs((d) => (d[path] && d[path].dirty !== dirty ? { ...d, [path]: { ...d[path], dirty } } : d));
    if (dirty) setGroups((g) => (g.some((x) => x.tabs.some((t) => t.id === path && t.preview)) ? g.map((x) => ({ ...x, tabs: x.tabs.map((t) => (t.id === path ? { ...t, preview: false } : t)) })) : g));
    if (dirty && live.current.prefs.autoSave) {
      window.clearTimeout(autoSaveTimers.current.get(path));
      autoSaveTimers.current.set(path, window.setTimeout(() => void save(path, true), 1000));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /** Read a file into a model (once) so tabs, search results and "go to definition" can show it. */
  async function load(path: string): Promise<boolean> {
    if (live.current.docs[path] && (modelOf(monaco, path) || live.current.docs[path].picture || live.current.docs[path].binary)) return true;
    if (IMAGE.test(path) || BINARY.test(path)) {
      setDocs((d) => ({ ...d, [path]: { saved: "", dirty: false, picture: IMAGE.test(path), binary: !IMAGE.test(path) } }));
      return true;
    }
    const { content } = await api.readFile(projectId, path);
    if (content.slice(0, 8000).includes("\0")) { setDocs((d) => ({ ...d, [path]: { saved: "", dirty: false, binary: true } })); return true; }
    const m = ensureModel(monaco, path, content);
    savedVersion.current.set(path, m.getAlternativeVersionId());
    m.onDidChangeContent(() => markDirty(path));
    setDocs((d) => ({ ...d, [path]: { saved: content, dirty: false } }));
    lsp.current?.ensure(path);
    return true;
  }

  function show(id: string, o: { preview?: boolean; side?: number } = {}) {
    setGroups((all) => {
      const side = Math.min(o.side ?? live.current.focused, all.length - 1);
      return all.map((g, i) => {
        if (i !== side) return g;
        if (g.tabs.some((t) => t.id === id)) return { tabs: o.preview === false ? g.tabs.map((t) => (t.id === id ? { ...t, preview: false } : t)) : g.tabs, active: id };
        const at = g.tabs.findIndex((t) => t.preview);
        const next = { id, preview: o.preview };
        if (o.preview && at >= 0) return { tabs: g.tabs.map((t, n) => (n === at ? next : t)), active: id };
        const after = g.tabs.findIndex((t) => t.id === g.active);
        return { tabs: [...g.tabs.slice(0, after + 1), next, ...g.tabs.slice(after + 1)], active: id };
      });
    });
  }

  function goTo(line: number, col = 1, length = 0) {
    const e = ed();
    if (!e) return;
    e.revealLineInCenterIfOutsideViewport(line);
    if (length) e.setSelection(new monaco.Range(line, col, line, col + length)); else e.setPosition({ lineNumber: line, column: col });
    e.focus();
  }

  async function openFile(path: string, at?: { line?: number; col?: number; length?: number; preview?: boolean; quiet?: boolean; side?: number }) {
    try { await load(path); } catch (e) { fail(e); return; }
    show(path, { preview: at?.preview, side: at?.side });
    setRecent((r) => [path, ...r.filter((x) => x !== path)].slice(0, 30));
    const h = history.current;
    if (!at?.quiet) {
      const here = live.current.groups[live.current.focused]?.active, from = ed()?.getPosition()?.lineNumber;
      if (h.at >= 0 && h.list[h.at] && here === h.list[h.at].path && from) h.list[h.at].line = from;
      h.list = [...h.list.slice(0, h.at + 1), { path, line: at?.line || 1 }].slice(-60);
      h.at = h.list.length - 1;
    }
    if (at?.line) window.setTimeout(() => goTo(at.line!, at.col, at.length), 80);
    else if (!at?.preview) window.setTimeout(() => ed()?.focus(), 80);
  }
  function travel(step: -1 | 1) {
    const h = history.current, next = h.list[h.at + step];
    if (!next) return;
    const now = ed()?.getPosition()?.lineNumber;
    if (h.list[h.at] && now) h.list[h.at].line = now;
    h.at += step;
    void openFile(next.path, { line: next.line, quiet: true });
  }

  const openDiff = (id: string, d: DiffDoc) => { setDiffs((x) => ({ ...x, [id]: d })); show(id, { preview: true }); };

  /** Bring open files up to date with the disk, never throwing away unsaved edits. */
  const syncFromDisk = useCallback(async (only?: string[]) => {
    const list = Object.keys(live.current.docs).filter((p) => (!only || only.includes(p)) && modelOf(monaco, p) && !saving.current.has(p));
    await Promise.all(list.map(async (path) => {
      let disk: string | null = null;
      try { disk = (await api.readFile(projectId, path)).content; } catch (e) { if (!/not found/i.test(e instanceof Error ? e.message : "")) return; }
      const m = modelOf(monaco, path), doc = live.current.docs[path];
      if (!m || !doc) return;
      if (disk === null) { setDocs((d) => ({ ...d, [path]: { ...d[path], gone: true } })); return; }
      if (disk === doc.saved && !doc.gone) return;
      if (doc.dirty && m.getValue() !== disk) { setDocs((d) => ({ ...d, [path]: { ...d[path], conflict: disk!, gone: false } })); return; }
      setText(m, disk);
      savedVersion.current.set(path, m.getAlternativeVersionId());
      setDocs((d) => ({ ...d, [path]: { saved: disk!, dirty: false } }));
    }));
  }, [projectId]);

  const diskTimer = useRef(0);
  const onDisk = useCallback((changed: string[], treeToo: boolean) => {
    window.clearTimeout(diskTimer.current);
    diskTimer.current = window.setTimeout(() => {
      if (treeToo) void loadTree().catch(() => undefined);
      void syncFromDisk(changed);
      lsp.current?.changedOnDisk(changed.filter((f) => !f.startsWith(".git/")));
      void refreshGit();
    }, 300);
  }, [loadTree, syncFromDisk, refreshGit]);
  // Coming back to the window: other programs (and agents in the cloud) may have changed things.
  useEffect(() => {
    let last = Date.now();
    const back = () => { if (document.visibilityState === "visible" && Date.now() - last > 5000) { last = Date.now(); void loadTree().catch(() => undefined); void syncFromDisk(); void refreshGit(); } };
    window.addEventListener("focus", back);
    return () => window.removeEventListener("focus", back);
  }, [loadTree, syncFromDisk, refreshGit]);

  async function formatted(path: string, text: string): Promise<string> {
    const p = live.current.prefs;
    if (p.formatOnSave && canPrettier(path)) try { text = await prettify(path, text, prettier.current, p); } catch { /* it doesn't parse yet: save it as it is */ }
    if (p.trimOnSave && !/\.mdx?$/i.test(path)) text = text.replace(/[ \t]+(\r?\n|$)/g, "$1");
    if (p.finalNewline && text && !text.endsWith("\n")) text += text.includes("\r\n") ? "\r\n" : "\n";
    return text;
  }

  function save(path = live.current.groups[live.current.focused]?.active || "", auto = false): Promise<boolean> {
    if (path.startsWith("diff:")) path = diffs[path]?.right === null ? diffs[path].file : "";
    const m = modelOf(monaco, path), doc = live.current.docs[path];
    if (!m || !doc) return Promise.resolve(true);
    // One save at a time per file; a second one waits and then saves what's newer.
    const before = saving.current.get(path) || Promise.resolve(true);
    const job = before.catch(() => true).then(async () => {
      try {
        const p = live.current.prefs;
        if (!auto) {
          // Languages without Prettier use their server's formatter (gofmt, rustfmt, Black…).
          if (p.formatOnSave && !canPrettier(path)) await editors.current.find((e) => e?.getModel() === m)?.getAction("editor.action.formatDocument")?.run().then(() => undefined, () => undefined);
          setText(m, await formatted(path, m.getValue()));
        }
        // Someone else (another program, an agent, a teammate) changed it since it was opened: ask before replacing that.
        const disk = await api.readFile(projectId, path).then((r) => r.content, () => null);
        const now = live.current.docs[path];
        if (disk !== null && now && disk !== now.saved && disk !== m.getValue()) {
          if (auto) { setDocs((d) => ({ ...d, [path]: { ...d[path], conflict: disk } })); return false; }
          const c = await dialog.choose({ title: `${path.split("/").pop()} changed on disk`, description: "Another program or an agent changed this file after you opened it. Saving now replaces their version.",
            choices: [{ id: "compare", label: "Compare", primary: true }, { id: "save", label: "Replace it", danger: true }] });
          if (c === "compare") openDiff(`diff:disk:${path}`, { file: path, left: disk, right: null, leftLabel: "On disk", rightLabel: "Yours" });
          if (c !== "save") { setDocs((d) => ({ ...d, [path]: { ...d[path], conflict: disk } })); return false; }
        }
        const text = m.getValue(), version = m.getAlternativeVersionId();
        await api.writeFile(projectId, path, text);
        savedVersion.current.set(path, version);
        setDocs((d) => (d[path] ? { ...d, [path]: { saved: text, dirty: m.getAlternativeVersionId() !== version } } : d));
        lsp.current?.saved(path);
        void refreshGitSoon();
        return true;
      } catch (e) { fail(e); return false; }
    }).finally(() => { if (saving.current.get(path) === job) saving.current.delete(path); });
    saving.current.set(path, job);
    return job;
  }
  const gitTimer = useRef(0);
  const refreshGitSoon = () => { window.clearTimeout(gitTimer.current); gitTimer.current = window.setTimeout(() => void refreshGit(), 600); };
  const saveAll = useCallback(async () => {
    const dirty = Object.entries(live.current.docs).filter(([, d]) => d.dirty).map(([p]) => p);
    return (await Promise.all(dirty.map((p) => save(p)))).every(Boolean);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /** Whether any tab still shows this file: itself, its preview, or a comparison with it. */
  const inUse = (path: string) => live.current.groups.some((g) => g.tabs.some((t) => t.id === path || t.id === `md:${path}` || (live.current.diffs[t.id]?.right === null && live.current.diffs[t.id].file === path)));

  async function closeTabs(ids: string[], side: number) {
    for (const id of ids) {
      const doc = live.current.docs[id];
      const elsewhere = live.current.groups.some((g, i) => i !== side && g.tabs.some((t) => t.id === id));
      if (doc?.dirty && !elsewhere) {
        const c = await dialog.choose({ title: `Save changes to ${id.split("/").pop()}?`, description: "If you don't, your changes to this file will be lost.", choices: [{ id: "drop", label: "Don't save", danger: true }, { id: "save", label: "Save", primary: true }] });
        if (!c) return;
        if (c === "save" && !(await save(id))) return;
      }
      if (isFile(id)) closedTabs.current = [...closedTabs.current.filter((x) => x !== id), id].slice(-20);
      setGroups((all) => {
        const next = all.map((g, i) => {
          if (i !== side) return g;
          const at = g.tabs.findIndex((t) => t.id === id), tabs = g.tabs.filter((t) => t.id !== id);
          return { tabs, active: g.active === id ? tabs[Math.min(at, tabs.length - 1)]?.id || null : g.active };
        });
        const kept = next.length > 1 ? next.filter((g) => g.tabs.length) : next;
        if (kept.length < next.length) window.setTimeout(() => setFocused(0), 0);
        return kept.length ? kept : [EMPTY];
      });
      if (!elsewhere) {
        window.clearTimeout(autoSaveTimers.current.get(id));
        if (isFile(id)) window.setTimeout(() => { if (!inUse(id)) { modelOf(monaco, id)?.dispose(); setDocs(({ [id]: _gone, ...rest }) => rest); } }, 50);
        else {
          const of = id.startsWith("md:") ? id.slice(3) : live.current.diffs[id]?.right === null ? live.current.diffs[id].file : null;
          setDiffs(({ [id]: _gone, ...rest }) => rest);
          if (of && !live.current.docs[of]?.dirty) window.setTimeout(() => { if (!inUse(of)) { modelOf(monaco, of)?.dispose(); setDocs(({ [of]: _gone, ...rest }) => rest); } }, 50);
        }
      }
    }
  }

  function splitWith(id: string) {
    setGroups((all) => (all.length > 1 ? all.map((g, i) => (i === (live.current.focused === 0 ? 1 : 0) ? { tabs: g.tabs.some((t) => t.id === id) ? g.tabs : [...g.tabs, { id }], active: id } : g)) : [...all, { tabs: [{ id }], active: id }]));
    setFocused((f) => (live.current.groups.length > 1 ? (f === 0 ? 1 : 0) : 1));
  }
  function dropTab(id: string, from: number, to: number, before: string | null) {
    setGroups((all) => {
      const tab = all[from]?.tabs.find((t) => t.id === id);
      if (!tab || before === id) return all;
      const next = all.map((g, i) => {
        let tabs = i === from || i === to ? g.tabs.filter((t) => t.id !== id) : g.tabs;
        if (i === to) { const at = before ? tabs.findIndex((t) => t.id === before) : tabs.length; tabs = [...tabs.slice(0, at), { ...tab, preview: false }, ...tabs.slice(at)]; }
        return { tabs, active: i === to ? id : g.active === id ? tabs[0]?.id || null : g.active };
      }).filter((g, i, l) => g.tabs.length || l.length === 1);
      return next.length ? next : all;
    });
    setFocused((f) => (from !== to && live.current.groups[from].tabs.length === 1 ? 0 : from !== to ? to : f));
  }

  /** Edits from a language server, for files that may not be open. */
  async function editFiles(list: { path: string; edits: { range: monaco.IRange; text: string }[] }[]) {
    for (const f of list) {
      const openModel = modelOf(monaco, f.path);
      if (openModel) { openModel.pushStackElement(); openModel.pushEditOperations([], f.edits, () => null); openModel.pushStackElement(); continue; }
      try {
        const temp = monaco.editor.createModel((await api.readFile(projectId, f.path)).content, "plaintext");
        temp.pushEditOperations([], f.edits, () => null);
        await api.writeFile(projectId, f.path, temp.getValue());
        temp.dispose();
      } catch (e) { fail(e); }
    }
    if (list.some((f) => !modelOf(monaco, f.path))) refreshGitSoon();
  }

  async function createEntry(e: FormEvent) {
    e.preventDefault();
    const path = newPath.trim().replace(/\\/g, "/").replace(/^\/+|\/+$/g, "");
    if (!createKind || !path) return;
    try {
      if (entries.some((x) => x.path === path)) throw new Error(`${path} already exists.`);
      if (createKind === "folder") await api.mkdir(projectId, path); else await api.writeFile(projectId, path, "");
      const kind = createKind;
      setCreateKind(null); setNewPath("");
      await loadTree();
      if (kind === "file") await openFile(path);
      refreshGitSoon();
    } catch (err) { fail(err); }
  }
  const startCreate = (kind: "file" | "folder", dir = "") => { setActivity("files"); setSidebarOpen(true); setOpen((o) => ({ ...o, project: true })); setNewPath(dir ? `${dir}/` : ""); setCreateKind(kind); };

  async function renameTo(path: string, to: string) {
    if (!to || to === path) return;
    try {
      const inside = Object.keys(live.current.docs).filter((p) => p === path || p.startsWith(`${path}/`));
      for (const p of inside) if (live.current.docs[p].dirty && !(await save(p))) return;
      await api.renamePath(projectId, path, to);
      const moved = (p: string) => (p === path ? to : p.startsWith(`${path}/`) ? to + p.slice(path.length) : p);
      const old = live.current.groups;
      await loadTree();
      for (const p of inside) await load(moved(p));
      setGroups(old.map((g) => ({ tabs: g.tabs.map((t) => ({ ...t, id: moved(t.id) })), active: g.active && moved(g.active) })));
      setBreakpoints((b) => Object.fromEntries(Object.entries(b).map(([p, l]) => [moved(p), l])));
      window.setTimeout(() => { inside.forEach((p) => modelOf(monaco, p)?.dispose()); setDocs((d) => Object.fromEntries(Object.entries(d).filter(([p]) => !inside.includes(p)))); }, 100);
      refreshGitSoon();
    } catch (e) { fail(e); }
  }
  async function deletePath(path: string) {
    const folder = entries.some((e) => e.path === path && e.type === "dir"), n = files.filter((f) => f.startsWith(`${path}/`)).length;
    if (!(await dialog.confirm({ title: `Delete ${path.split("/").pop()}?`, confirmLabel: "Delete", danger: true,
      description: folder ? `The folder${n ? ` and the ${n} file${n === 1 ? "" : "s"} in it` : ""} will be deleted. This can't be undone.` : "This can't be undone." }))) return;
    try {
      await api.deletePath(projectId, path, folder);
      await loadTree();
      const gone = (id: string) => { const p = live.current.diffs[id]?.file || id.replace(/^md:/, ""); return p === path || p.startsWith(`${path}/`); };
      setGroups((all) => { const next = all.map((g) => { const tabs = g.tabs.filter((t) => !gone(t.id)); return { tabs, active: g.active && gone(g.active) ? tabs.at(-1)?.id || null : g.active }; }).filter((g, i) => g.tabs.length || i === 0); return next; });
      window.setTimeout(() => { Object.keys(live.current.docs).filter(gone).forEach((p) => modelOf(monaco, p)?.dispose()); setDocs((d) => Object.fromEntries(Object.entries(d).filter(([p]) => !gone(p)))); }, 50);
      refreshGitSoon();
    } catch (e) { fail(e); }
  }
  async function duplicate(path: string) {
    const dot = path.lastIndexOf("."), slash = path.lastIndexOf("/");
    const [stem, ext] = dot > slash + 1 ? [path.slice(0, dot), path.slice(dot)] : [path, ""];
    let to = `${stem} copy${ext}`;
    for (let i = 2; fileSet.has(to); i++) to = `${stem} copy ${i}${ext}`;
    try { await api.writeFile(projectId, to, modelOf(monaco, path)?.getValue() ?? (await api.readFile(projectId, path)).content); await loadTree(); await openFile(to); } catch (e) { fail(e); }
  }
  async function upload(dir: string, list: File[]) {
    try {
      const r = await api.importFiles(projectId, list.map((file) => ({ file, path: dir ? `${dir}/${file.name}` : file.name })));
      await loadTree(); refreshGitSoon();
      if (r.skipped) setError(`${r.skipped} file${r.skipped === 1 ? " was" : "s were"} skipped: too large, or not allowed.`);
    } catch (e) { fail(e); }
  }
  async function openLocalFolder() {
    if (!isDesktopShell() || !canLinkFolders()) { setError("Opening a folder on your computer needs Saker for desktop."); return; }
    try {
      const path = await pickFolder("Open a folder in Saker");
      if (!path) return;
      const f = await linkFolder(path, async () => (await api.bridgePair()).code);
      if (f.project_id) nav(`/app/ide/${f.project_id}`);
    } catch (e) { fail(e); }
  }

  // ------------------------------------------------------------------ keep the session
  const sessionKey = `saker_ide_session:${projectId}`;
  const restored = useRef(false);
  async function restore() {
    let s: Saved | null = null;
    try { s = JSON.parse(localStorage.getItem(sessionKey) || "null"); } catch { /* start fresh */ }
    if (s?.groups?.length) {
      const want = new Set(s.groups.flatMap((g) => g.tabs.map((t) => t.id.replace(/^md:/, ""))).filter(isFile));
      Object.keys(s.drafts || {}).forEach((p) => want.add(p));
      const there = new Set<string>();
      await Promise.all([...want].slice(0, 40).map((p) => load(p).then(() => there.add(p), async () => {
        // Deleted since, but there was unsaved work in it: bring that back rather than lose it.
        const d = s!.drafts?.[p];
        if (d) { ensureModel(monaco, p, "").onDidChangeContent(() => markDirty(p)); savedVersion.current.set(p, modelOf(monaco, p)!.getAlternativeVersionId()); setDocs((x) => ({ ...x, [p]: { saved: "", dirty: false, gone: true } })); there.add(p); }
      })));
      await new Promise((r) => window.setTimeout(r, 0));
      for (const [p, d] of Object.entries(s.drafts || {})) {
        const m = modelOf(monaco, p);
        if (!m) continue;
        const disk = m.getValue();
        setText(m, d.text);
        if (disk !== d.base && disk !== d.text) setDocs((x) => (x[p] ? { ...x, [p]: { ...x[p], conflict: disk } } : x));
      }
      const g = s.groups.map((x) => { const tabs = x.tabs.filter((t) => t.id.startsWith("keys:") || there.has(t.id.replace(/^md:/, ""))); return { tabs, active: tabs.some((t) => t.id === x.active) ? x.active : tabs[0]?.id || null }; }).filter((x) => x.tabs.length);
      if (g.length) setGroups(g);
      setBreakpoints(s.breakpoints || {});
    }
    restored.current = true;
  }
  useEffect(() => {
    if (!restored.current) return;
    const keep = () => {
      const drafts: Saved["drafts"] = {};
      let size = 0;
      for (const [p, d] of Object.entries(live.current.docs)) if (d.dirty) { const text = modelOf(monaco, p)?.getValue() || ""; size += text.length; if (size < 1_500_000) drafts[p] = { text, base: d.saved }; }
      const g = live.current.groups.map((x) => { const tabs = x.tabs.filter((t) => !t.id.startsWith("diff:")); return { tabs, active: x.active?.startsWith("diff:") ? tabs[0]?.id || null : x.active }; });
      const plain = Object.fromEntries(Object.entries(live.current.breakpoints).filter(([, l]) => l.length).map(([p, l]) => [p, l.map(({ verified: _v, ...b }) => b)]));
      try { localStorage.setItem(sessionKey, JSON.stringify({ groups: g, drafts, breakpoints: plain })); } catch { /* full: the warning below still guards unsaved work */ }
    };
    keep();
    const every = window.setInterval(keep, 4000);
    window.addEventListener("pagehide", keep);
    return () => { window.clearInterval(every); window.removeEventListener("pagehide", keep); keep(); };
  }, [groups, docs, breakpoints, sessionKey]);
  const dirtyCount = Object.values(docs).filter((d) => d.dirty).length;
  useEffect(() => {
    if (!dirtyCount || isDesktopShell()) return; // the app brings unsaved work back by itself
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirtyCount]);

  // What the file looked like at the last commit, and who wrote each line.
  const shownFiles = groups.map((g) => g.active).filter((x): x is string => !!x && isFile(x) && !!docs[x] && !docs[x].picture && !docs[x].binary);
  const shownKey = shownFiles.join("\n");
  useEffect(() => {
    if (!git?.is_repo || !gitLog.length) return;
    for (const path of shownFiles) {
      if (!(path in committed)) void api.gitFile(projectId, path).then((r) => setCommitted((c) => ({ ...c, [path]: r.exists ? r.content.replace(/\r\n/g, "\n") : null }))).catch(() => undefined);
      if (prefs.blame && !(path in blames)) void api.gitBlame(projectId, path).then((b) => setBlames((c) => ({ ...c, [path]: b }))).catch(() => undefined);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shownKey, git, gitLog, prefs.blame]);

  // ------------------------------------------------------------------ look
  const extThemes = useMemo(() => registerExtensionThemes(monaco, extRuntime.themes || []), [extRuntime]);
  const allThemes = useMemo(() => [...BUILTIN_THEMES, ...extThemes], [extThemes]);
  const activeTheme = useMemo(() => {
    const auto = theme === "dark" ? BUILTIN_THEMES[0] : BUILTIN_THEMES[1];
    return prefs.colorTheme === "auto" ? auto : allThemes.find((t) => t.id === prefs.colorTheme) || auto;
  }, [prefs.colorTheme, allThemes, theme]);
  useEffect(() => { registerSnippets(monaco, extRuntime.snippets || []); return () => registerSnippets(null, []); }, [extRuntime]);
  useEffect(() => {
    // File types added by extensions (.mdx, .prisma): Monaco learns them, and files already open are recoloured.
    for (const lang of extRuntime.languages || []) if (lang.id && lang.extensions?.length) monaco.languages.register({ id: lang.id, extensions: lang.extensions, aliases: lang.aliases });
    if (extRuntime.languages?.length) for (const m of monaco.editor.getModels()) if (m.uri.scheme === "file" && m.getLanguageId() === "plaintext") monaco.editor.setModelLanguage(m, languageFor(monaco, pathOf(m.uri)));
  }, [extRuntime]);

  // ------------------------------------------------------------------ AI in the editor
  useEffect(() => {
    if (!prefs.inlineSuggestions) return;
    let failures = 0, quietUntil = 0;
    const cache = new Map<string, string>();
    const d = monaco.languages.registerInlineCompletionsProvider({ pattern: "**" }, {
      disposeInlineCompletions: () => undefined,
      provideInlineCompletions: async (model, position, ctx, token) => {
        if (model.uri.scheme !== "file" || Date.now() < quietUntil || model.getValueLength() > 1_000_000) return { items: [] };
        const offset = model.getOffsetAt(position), full = model.getValue();
        const prefix = full.slice(Math.max(0, offset - 6000), offset), suffix = full.slice(offset, offset + 2000);
        if (prefix.trim().length < 8) return { items: [] };
        const k = `${prefix.slice(-400)}\0${suffix.slice(0, 80)}`;
        let insert = cache.get(k);
        if (insert === undefined) {
          await new Promise((r) => window.setTimeout(r, ctx.triggerKind === 1 ? 0 : 350));
          if (token.isCancellationRequested) return { items: [] };
          try { insert = (await api.inlineComplete({ project_id: projectId, path: pathOf(model.uri), prefix, suffix })).insert || ""; failures = 0; }
          catch (e) {
            // At a usage limit, or offline: stop asking for a while instead of failing on every key.
            if (++failures >= 2) { quietUntil = Date.now() + 5 * 60_000; log(`Suggestions are paused for five minutes: ${e instanceof Error ? e.message : ""}`); }
            return { items: [] };
          }
          cache.set(k, insert);
          if (cache.size > 80) cache.delete(cache.keys().next().value!);
        }
        if (!insert.trim() || token.isCancellationRequested) return { items: [] };
        return { items: [{ insertText: insert, range: new monaco.Range(position.lineNumber, position.column, position.lineNumber, position.column) }] };
      },
    });
    return () => d.dispose();
  }, [projectId, prefs.inlineSuggestions, log]);

  async function runInlineEdit() {
    const path = activePath, m = path && modelOf(monaco, path), e = ed();
    if (!m || !path || !inlineText.trim()) return;
    const sel = e?.getSelection();
    const chosen = sel && !sel.isEmpty() ? new monaco.Range(sel.startLineNumber, 1, sel.endLineNumber, m.getLineMaxColumn(sel.endLineNumber)) : null;
    setInlineBusy(true);
    try {
      const before = m.getValue();
      const r = await api.inlineEdit({ project_id: projectId, path, instruction: inlineText, model_id: modelId, content: before, apply: false,
        ...(chosen ? { selection: m.getValueInRange(chosen), start_line: chosen.startLineNumber, end_line: chosen.endLineNumber } : {}) });
      if (m.isDisposed()) return;
      if (m.getValue() !== before) { setError("The file changed while Saker was working. Try again."); return; }
      setInlineOpen(false); setInlineText("");
      setText(m, r.after || before);
      setProposal({ path, before, after: r.after || before });
      e?.focus();
    } catch (err) { fail(err); } finally { setInlineBusy(false); }
  }
  function decide(accept: boolean) {
    if (!proposal) return;
    const m = modelOf(monaco, proposal.path);
    if (!accept && m) setText(m, proposal.before);
    setProposal(null);
    ed()?.focus();
  }
  // Typing over a proposed edit keeps it.
  useEffect(() => {
    if (!proposal) return;
    const sub = modelOf(monaco, proposal.path)?.onDidChangeContent(() => setProposal(null));
    return () => sub?.dispose();
  }, [proposal]);

  const onAgentDone = useCallback((task: AgentTask) => {
    const checkpoint = String((task.result as { checkpoint_task_id?: string } | undefined)?.checkpoint_task_id || task.id);
    // One entry per file: from before the first edit to after the last.
    const by = new Map<string, FileChange>();
    for (const c of ((task.result?.file_changes as FileChange[] | undefined) || [])) {
      const first = by.get(c.path);
      by.set(c.path, first ? { ...first, after: c.after ?? first.after, diff: `${first.diff}\n${c.diff}`, hunks: undefined } : { ...c, checkpoint_task_id: c.checkpoint_task_id || checkpoint, rejectedHunks: [] });
    }
    if (by.size) { setActiveCheckpointId(checkpoint); setFileChanges((old) => [...old.filter((c) => !by.has(c.path)), ...by.values()]); setActivity("diff"); setSidebarOpen(true); }
    void loadTree().catch(() => undefined); void syncFromDisk(); void refreshGit(); void refreshCheckpoints();
  }, [loadTree, syncFromDisk, refreshGit, refreshCheckpoints]);
  // While an agent works, open files follow its edits.
  useEffect(() => {
    if (!agentBusy) return;
    const t = window.setInterval(() => void syncFromDisk(), 4000);
    return () => window.clearInterval(t);
  }, [agentBusy, syncFromDisk]);
  const askAgent = (text: string, o?: Parameters<AgentHandle["ask"]>[1]) => { setAgentOpen(true); window.setTimeout(() => agent.current?.ask(text, o), 0); };

  // ------------------------------------------------------------------ run
  const showBottom = (tab: BottomTab) => { setBottomTab(tab); setBottomOpen(true); if (tab === "terminal") setTerminalUsed(true); };
  const runCommand = (name: string, command: string, dir?: string, typeOnly = false) => { setRunAt({ name, command, dir, typeOnly, n: Date.now() }); showBottom("terminal"); };
  async function runFile() {
    if (!activePath) return;
    const c = runFileCommand(activePath, WINDOWS && onThisComputer);
    if (!c) { setError("Saker doesn't know how to run this kind of file. Use Run task or the terminal."); return; }
    if (await saveAll()) runCommand("Run", c);
  }
  async function chooseTask() {
    const tasks: Task[] = await findTasks(fileSet, (p) => api.readFile(projectId, p).then((r) => r.content));
    setPick({ title: tasks.length ? "Run a task" : "No tasks found. Type a command to run it", items: tasks.map((t) => ({ id: `${t.from}:${t.name}`, label: t.name, detail: `${t.command}${t.dir ? ` · ${t.dir}` : ""}`, run: () => void saveAll().then((ok) => ok && runCommand(t.name, t.command, t.dir)) })),
      create: (text) => ({ id: "new", label: `Run “${text}”`, run: () => runCommand(text.split(" ")[0], text) }) });
    setPalette("");
  }
  async function chooseBranch() {
    try {
      const b = await api.gitBranches(projectId);
      const go = (name: string, create = false) => async () => {
        if (!(await saveAll())) return;
        try { await api.gitCheckout(projectId, name, create); await loadTree(); await syncFromDisk(); } catch (e) { fail(e); }
        await refreshGit();
      };
      setPick({ title: "Switch branch, or type a new name", items: [
        ...b.branches.map((n) => ({ id: n, label: n, detail: n === b.current ? "you're here" : "", run: () => void go(n)() })), ...b.remote.map((n) => ({ id: n, label: n.replace(/^[^/]+\//, ""), detail: `from ${n.split("/")[0]}`, run: () => void go(n.replace(/^[^/]+\//, ""))() }))],
        create: (t) => (b.branches.includes(t) ? null : { id: "new", label: `Create branch “${t.replace(/\s+/g, "-")}”`, run: () => void go(t.replace(/\s+/g, "-"), true)() }) });
      setPalette("");
    } catch (e) { fail(e); }
  }
  function chooseLanguage() {
    const m = activePath && modelOf(monaco, activePath);
    if (!m) return;
    setPick({ title: "Language for this file", items: monaco.languages.getLanguages().filter((l) => l.aliases?.[0]).sort((a, b) => a.aliases![0].localeCompare(b.aliases![0])).map((l) => ({ id: l.id, label: l.aliases![0], detail: l.id === m.getLanguageId() ? "now" : "", run: () => { monaco.editor.setModelLanguage(m, l.id); setLspTick((n) => n + 1); } })) });
    setPalette("");
  }
  function chooseIndent() {
    const m = activePath && modelOf(monaco, activePath);
    if (!m) return;
    const set = (insertSpaces: boolean, tabSize: number) => () => { m.updateOptions({ insertSpaces, tabSize }); setLspTick((n) => n + 1); };
    setPick({ title: "Indent this file with", items: [...[2, 4, 8].map((n) => ({ id: `s${n}`, label: `${n} spaces`, run: set(true, n) })), ...[2, 4, 8].map((n) => ({ id: `t${n}`, label: `Tabs, ${n} wide`, run: set(false, n) })),
      { id: "to-s", label: "Convert tabs to spaces", run: () => void ed()?.getAction("editor.action.indentationToSpaces")?.run() }, { id: "to-t", label: "Convert spaces to tabs", run: () => void ed()?.getAction("editor.action.indentationToTabs")?.run() }] });
    setPalette("");
  }

  const changeBreakpoints = useCallback((path: string, list: Breakpoint[]) => {
    const old = JSON.stringify((live.current.breakpoints[path] || []).map(({ verified: _v, ...b }) => b)), now = JSON.stringify(list.map(({ verified: _v, ...b }) => b));
    live.current.breakpoints = { ...live.current.breakpoints, [path]: list };
    setBreakpoints((b) => ({ ...b, [path]: list }));
    if (old !== now) dbg.current?.breakpointsChanged(path);
  }, []);
  async function onBreakpoint(path: string, line: number, how: "toggle" | "menu") {
    const list = live.current.breakpoints[path] || [], here = list.find((b) => b.line === line);
    if (how === "toggle") { changeBreakpoints(path, here ? list.filter((b) => b.line !== line) : [...list, { line }].sort((a, b) => a.line - b.line)); return; }
    const c = await dialog.choose({ title: `Line ${line}`, choices: [{ id: "if", label: "Stop only when…" }, { id: "log", label: "Print a message…" }, here ? { id: "remove", label: "Remove", danger: true } : { id: "add", label: "Stop here", primary: true }] });
    if (!c) return;
    const rest = list.filter((b) => b.line !== line);
    if (c === "remove") { changeBreakpoints(path, rest); return; }
    const next: Breakpoint = { line };
    if (c !== "add") {
      const v = await dialog.prompt({ title: c === "if" ? "Stop only when" : "Print a message", description: c === "if" ? "An expression in this file's language." : "Put expressions in {braces}. The program doesn't stop.", fields: [{ name: "x", label: c === "if" ? "Condition" : "Message", value: (c === "if" ? here?.condition : here?.logMessage) || "", placeholder: c === "if" ? "count > 10" : "count is {count}" }] });
      if (!v) return;
      if (c === "if") next.condition = v.x; else next.logMessage = v.x;
    }
    changeBreakpoints(path, [...rest, next].sort((a, b) => a.line - b.line));
  }
  // Breakpoints move with their lines as code is added and removed above them.
  useEffect(() => {
    const subs = Object.keys(docs).map((path) => modelOf(monaco, path)?.onDidChangeContent((ev) => {
      const list = live.current.breakpoints[path];
      if (!list?.length || ev.isFlush) return;
      let next = list;
      for (const c of ev.changes) {
        const removed = c.range.endLineNumber - c.range.startLineNumber, added = c.text.split("\n").length - 1;
        if (removed !== added) next = next.filter((b) => !(b.line > c.range.startLineNumber && b.line < c.range.endLineNumber)).map((b) => (b.line > c.range.startLineNumber || (b.line === c.range.startLineNumber && c.range.startColumn === 1 && added > removed) ? { ...b, line: Math.max(1, b.line + added - removed) } : b));
      }
      if (next !== list) changeBreakpoints(path, next);
    }));
    return () => subs.forEach((s) => s?.dispose());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [Object.keys(docs).join("\n"), changeBreakpoints]);
  // While paused, pointing at a name shows its value.
  useEffect(() => {
    if (debugState !== "stopped") return;
    const d = monaco.languages.registerHoverProvider("*", { provideHover: async (m, pos) => {
      const w = m.getWordAtPosition(pos);
      if (!w || m.uri.scheme !== "file") return null;
      const chain = /[\w$.[\]"']*$/.exec(m.getLineContent(pos.lineNumber).slice(0, w.endColumn - 1))?.[0] || w.word;
      const v = await dbg.current?.hover(chain);
      return v == null ? null : { contents: [{ value: `\`\`\`\n${chain} = ${v}\n\`\`\`` }], range: new monaco.Range(pos.lineNumber, w.startColumn, pos.lineNumber, w.endColumn) };
    } });
    return () => d.dispose();
  }, [debugState]);
  async function editLaunch() {
    const f = fileSet.has(".vscode/launch.json") ? ".vscode/launch.json" : null;
    if (!f) {
      const type = files.some((x) => x.endsWith(".py")) && !fileSet.has("package.json") ? "python" : fileSet.has("go.mod") ? "go" : "node";
      try { await api.writeFile(projectId, ".vscode/launch.json", `${JSON.stringify({ version: "0.2.0", configurations: [{ name: "Launch", type, request: "launch", program: activePath && /\.(js|mjs|cjs|ts|py|go)$/.test(activePath) ? `\${workspaceFolder}/${activePath}` : "${file}", args: [] }] }, null, 2)}\n`); await loadTree(); } catch (e) { fail(e); return; }
    }
    await openFile(".vscode/launch.json");
  }

  // ------------------------------------------------------------------ settings from VS Code
  async function importSettings(file: File) {
    try {
      const data = parseJsonc(await file.text());
      if (Array.isArray(data)) { const k = importKeybindings(data); setKeyMap({ ...keyMap, ...k }); log(`Imported ${Object.keys(k).length} shortcuts.`); setError(`Imported ${Object.keys(k).length} shortcut${Object.keys(k).length === 1 ? "" : "s"}.`); }
      else { const s = fromVsCode(data); updatePrefs(s); setError(`Imported ${Object.keys(s).length} setting${Object.keys(s).length === 1 ? "" : "s"}.`); }
    } catch { setError("That doesn't look like settings.json or keybindings.json."); }
  }

  async function formatNow() {
    const e = ed(), m = e?.getModel();
    if (!e || !m) return;
    const path = pathOf(m.uri);
    if (canPrettier(path)) try { setText(m, await prettify(path, m.getValue(), prettier.current, prefs)); return; } catch (err) { setError(`Can't format this file: ${(err instanceof Error ? err.message : "").split("\n")[0]}`); return; }
    const tools = toolsFor(m.getLanguageId());
    if (tools && lsp.current?.stateFor(m.getLanguageId()) !== "ready") { setError(`Formatting ${tools.name} needs its language server.`); return; }
    await e.getAction("editor.action.formatDocument")?.run();
  }

  // ------------------------------------------------------------------ commands
  const act = (id: string) => () => { const e = ed(); e?.focus(); void e?.getAction(id)?.run(); };
  const view = (a: Activity) => () => { setActivity(a); setSidebarOpen(true); if (a === "git") void refreshGit(); };
  const search = () => { const t = cursor.text.includes("\n") ? "" : cursor.text; setSearchSeed({ text: t, n: Date.now() }); view("search")(); };
  const openPalette = (start: string) => () => { setPick(null); setPalette(start); };
  const cycle = (by: number) => () => { const g = groups[focused]; if (!g?.tabs.length) return; const i = g.tabs.findIndex((t) => t.id === g.active); show(g.tabs[(i + by + g.tabs.length) % g.tabs.length].id); };
  const paneFor = (tab: BottomTab) => () => { if (bottomOpen && bottomTab === tab) setBottomOpen(false); else showBottom(tab); };
  const commands: Command[] = [
    { id: "go-file", label: "Go to file", keys: "Mod+P", run: openPalette("") },
    { id: "palette", label: "Show all commands", keys: "Mod+Shift+P", run: openPalette(">") },
    { id: "go-symbol", label: "Go to symbol in this file", keys: "Mod+Shift+O", run: openPalette("@") },
    { id: "go-line", label: "Go to line", keys: MAC ? "Ctrl+G" : "Mod+G", run: openPalette(":") },
    { id: "go-back", label: "Go back", keys: MAC ? "Ctrl+-" : "Alt+ArrowLeft", run: () => travel(-1) },
    { id: "go-forward", label: "Go forward", keys: MAC ? "Ctrl+Shift+-" : "Alt+ArrowRight", run: () => travel(1) },
    { id: "next-problem", label: "Next problem in this file", keys: "F8", run: act("editor.action.marker.next") },
    { id: "save", label: "Save", keys: "Mod+S", run: () => void save() },
    { id: "save-all", label: "Save all", keys: "Mod+Alt+S", run: () => void saveAll() },
    { id: "new-file", label: "New file", keys: "Mod+N", run: () => startCreate("file") },
    { id: "new-folder", label: "New folder", run: () => startCreate("folder") },
    { id: "open-folder", label: "Open a folder on this computer", keys: "Mod+O", run: () => void openLocalFolder() },
    { id: "open-project", label: "Open another project", keys: "Mod+R", run: () => setPickerOpen(true) },
    { id: "clone", label: "Clone a repository", run: () => nav("/app/ide") },
    { id: "close-tab", label: "Close tab", keys: "Mod+W", run: () => { if (activeId) void closeTabs([activeId], focused); } },
    { id: "reopen-tab", label: "Reopen the last closed tab", keys: "Mod+Shift+T", run: () => { const p = closedTabs.current.pop(); if (p) void openFile(p); } },
    { id: "next-tab", label: "Next tab", keys: MAC ? "Ctrl+Tab" : "Mod+Tab", run: cycle(1) },
    { id: "prev-tab", label: "Previous tab", keys: MAC ? "Ctrl+Shift+Tab" : "Mod+Shift+Tab", run: cycle(-1) },
    { id: "split", label: "Split the editor", keys: "Mod+\\", run: () => { if (activeId) splitWith(activeId); } },
    { id: "other-side", label: "Go to the other side", keys: "Mod+1", run: () => { if (groups.length > 1) { const n = focused ? 0 : 1; setFocused(n); editors.current[n]?.focus(); } } },
    { id: "format", label: "Format file", keys: "Alt+Shift+F", run: () => void formatNow() },
    { id: "rename-symbol", label: "Rename symbol", run: act("editor.action.rename") },
    { id: "definition", label: "Go to definition", run: act("editor.action.revealDefinition") },
    { id: "references", label: "Find all references", run: act("editor.action.goToReferences") },
    { id: "quick-fix", label: "Quick fix", run: act("editor.action.quickFix") },
    { id: "find", label: "Find in this file", run: act("actions.find") },
    { id: "replace", label: "Replace in this file", run: act("editor.action.startFindReplaceAction") },
    { id: "wrap", label: "Wrap long lines", keys: "Alt+Z", run: () => updatePrefs({ wordWrap: !prefs.wordWrap }) },
    { id: "preview", label: "Preview Markdown", keys: "Mod+Shift+V", run: () => { if (activePath && /\.mdx?$/i.test(activePath)) splitWith(`md:${activePath}`); } },
    { id: "compare-saved", label: "Compare this file with the saved version", run: () => { if (activePath && docs[activePath]) openDiff(`diff:saved:${activePath}`, { file: activePath, left: docs[activePath].saved, right: null, leftLabel: "Saved", rightLabel: "Now" }); } },
    { id: "compare-commit", label: "Compare this file with the last commit", run: () => { if (activePath) void showDiff({ path: activePath, status: "M", staged: false }, "HEAD"); } },
    { id: "inline", label: "Edit with AI", keys: "Mod+K", run: () => { if (activePath && !docs[activePath]?.picture) setInlineOpen(true); } },
    { id: "agent", label: "Ask the agent", keys: "Mod+L", run: () => { if (cursor.text) setSelection({ text: cursor.text, line: cursor.line }); setAgentOpen(true); window.setTimeout(() => agent.current?.focus(), 0); } },
    { id: "new-chat", label: "New agent chat", keys: "Mod+Shift+L", inEditor: true, run: () => { setAgentOpen(true); window.setTimeout(() => agent.current?.newChat(), 0); } },
    { id: "explain", label: "Explain this code", run: () => askAgent(cursor.text ? "Explain the selected code." : `Explain @${activePath}.`, { mode: "ask", send: true }) },
    { id: "fix-file", label: "Fix the problems in this file with AI", run: () => fixProblems(problems.filter((p) => p.path === activePath)) },
    { id: "explorer", label: "Show files", keys: "Mod+Shift+E", run: view("files") },
    { id: "search", label: "Search in all files", keys: "Mod+Shift+F", run: search },
    { id: "git", label: "Show source control", keys: MAC ? "Ctrl+Shift+G" : "Mod+Shift+G", run: view("git") },
    { id: "debug-view", label: "Show run and debug", keys: "Mod+Shift+D", run: view("debug") },
    { id: "extensions", label: "Show extensions", keys: "Mod+Shift+X", run: view("extensions") },
    { id: "review", label: "Review changes from the agent", run: view("diff") },
    { id: "branch", label: "Switch or create a branch", run: () => void chooseBranch() },
    { id: "toggle-sidebar", label: "Show or hide the side bar", keys: "Mod+B", run: () => setSidebarOpen((v) => !v) },
    { id: "toggle-agent", label: "Show or hide the agent", keys: "Mod+Alt+B", run: () => setAgentOpen((v) => !v) },
    { id: "toggle-panel", label: "Show or hide the panel", keys: "Mod+J", run: () => { if (bottomOpen) setBottomOpen(false); else showBottom(bottomTab); } },
    { id: "terminal", label: "Show the terminal", keys: MAC ? "Ctrl+`" : "Mod+`", run: paneFor("terminal") },
    { id: "new-terminal", label: "New terminal", keys: MAC ? "Ctrl+Shift+`" : "Mod+Shift+`", run: () => { showBottom("terminal"); setTermAt({ dir: "", n: Date.now() }); } },
    { id: "problems", label: "Show problems", keys: "Mod+Shift+M", run: paneFor("problems") },
    { id: "output", label: "Show output", keys: "Mod+Shift+U", run: paneFor("output") },
    { id: "zen", label: "Hide everything but the code", keys: "Mod+Shift+Enter", run: () => setZen((v) => !v) },
    { id: "run-file", label: "Run this file", keys: "Mod+F5", run: () => void runFile() },
    { id: "task", label: "Run a task", keys: "Mod+Shift+B", run: () => void chooseTask() },
    { id: "debug", label: debugState === "off" ? "Start debugging" : "Continue", keys: "F5", run: () => { view("debug")(); window.setTimeout(() => dbg.current?.start(), 0); } },
    { id: "debug-stop", label: "Stop debugging", keys: "Shift+F5", run: () => dbg.current?.stop() },
    { id: "debug-restart", label: "Restart debugging", keys: "Mod+Shift+F5", run: () => dbg.current?.restart() },
    { id: "step-over", label: "Step over", keys: "F10", run: () => dbg.current?.step("next") },
    { id: "step-into", label: "Step into", keys: "F11", run: () => dbg.current?.step("stepIn") },
    { id: "step-out", label: "Step out", keys: "Shift+F11", run: () => dbg.current?.step("stepOut") },
    { id: "breakpoint", label: "Add or remove a breakpoint", keys: "F9", run: () => { if (activePath) void onBreakpoint(activePath, cursor.line, "toggle"); } },
    { id: "settings", label: "Editor settings", keys: "Mod+,", run: view("settings") },
    { id: "keys", label: "Keyboard shortcuts", run: () => show("keys:") },
    { id: "import", label: "Import settings from VS Code or Cursor", run: () => settingsFile.current?.click() },
    { id: "theme", label: "Switch light and dark", run: toggle },
    { id: "color-theme", label: "Choose a colour theme", run: () => { setPick({ title: "Colour theme", items: [{ id: "auto", label: "Match Saker", run: () => updatePrefs({ colorTheme: "auto" }) }, ...allThemes.map((t) => ({ id: t.id, label: t.label, detail: t.type, run: () => updatePrefs({ colorTheme: t.id }) }))] }); setPalette(""); } },
    { id: "language", label: "Change this file's language", run: chooseLanguage },
  ];
  const keysFor = (id: string) => { const c = commands.find((x) => x.id === id); return c ? showKeys(keysOf(c, keyMap)) : ""; };
  const onKey = useRef<(e: KeyboardEvent) => void>(() => undefined);
  onKey.current = (e) => {
    if (e.defaultPrevented || document.querySelector(".kdlg-backdrop")) return;
    if (e.key === "Escape") { if (inlineOpen) { setInlineOpen(false); ed()?.focus(); } else if (zen && !document.querySelector(".kide-palette, .suggest-widget.visible, .find-widget.visible")) setZen(false); setMenuOpen(null); return; }
    const keys = pressed(e);
    if (!keys) return;
    if (proposal && (keys === "Mod+Enter" || keys === "Mod+Backspace")) { e.preventDefault(); e.stopPropagation(); decide(keys === "Mod+Enter"); return; }
    const c = findByKeys(commands, keyMap, keys);
    const target = e.target as HTMLElement | null;
    if (!c || (c.inEditor && target?.closest?.(".monaco-editor"))) return;
    // In the terminal, plain Ctrl+letter belongs to the shell (Ctrl+C, Ctrl+R, Ctrl+W…).
    if (!MAC && target?.closest?.(".kide-pty") && /^Mod\+[A-Z]$/.test(keys)) return;
    e.preventDefault(); e.stopPropagation();
    c.run();
  };
  useEffect(() => {
    // Before the code editor sees it, so these keys always do the same thing.
    const h = (e: KeyboardEvent) => onKey.current(e);
    window.addEventListener("keydown", h, true);
    return () => window.removeEventListener("keydown", h, true);
  }, []);

  async function showDiff(c: GitChange, against?: string) {
    const name = c.path.split("/").pop()!;
    if (BINARY.test(name) || IMAGE.test(name)) { if (c.status !== "D") void openFile(c.path); return; }
    try {
      if (c.staged) {
        const [a, b] = await Promise.all([api.gitFile(projectId, c.from || c.path), api.gitFile(projectId, c.path, "INDEX")]);
        openDiff(`diff:staged:${c.path}`, { file: c.path, left: a.content, right: b.content, leftLabel: "Last commit", rightLabel: "Staged" });
      } else {
        const a = c.status === "U" ? { content: "", exists: false } : await api.gitFile(projectId, c.path, against || (git?.staged.includes(c.path) ? "INDEX" : "HEAD"));
        if (c.status !== "D") await load(c.path);
        openDiff(`diff:work:${c.path}`, { file: c.path, left: a.content, right: c.status === "D" ? "" : null, leftLabel: a.exists ? "Last commit" : "New file", rightLabel: c.status === "D" ? "Deleted" : "Now" });
      }
    } catch (e) { fail(e); }
  }
  const problems = useMemo(() => {
    const open = new Set(Object.keys(docs));
    const rank = { error: 0, warning: 1, info: 2, hint: 3 } as Record<string, number>;
    return [...markers, ...Object.entries(closedProblems).filter(([p]) => !open.has(p)).flatMap(([, l]) => l.filter((x) => x.severity !== "hint"))].sort((a, b) => a.path.localeCompare(b.path) || (rank[a.severity] ?? 3) - (rank[b.severity] ?? 3) || a.line - b.line);
  }, [markers, closedProblems, docs]);
  const errorCount = problems.filter((x) => x.severity === "error").length, warningCount = problems.filter((x) => x.severity === "warning").length;
  const fixProblems = (list: IdeProblem[]) => { if (list.length) askAgent(`Fix these problems in @${list[0].path}:\n${list.slice(0, 30).map((p) => `- line ${p.line}: ${p.message}`).join("\n")}`, { mode: "agent", send: true }); };

  const cmd = (id: string) => commands.find((c) => c.id === id)!;
  const menus: { id: string; label: string; items: (string | [string, () => void])[] }[] = [
    { id: "file", label: "File", items: ["new-file", "new-folder", "-", "open-folder", "open-project", "clone", "-", "save", "save-all", "-", "close-tab", "reopen-tab"] },
    { id: "edit", label: "Edit", items: [["Undo", () => { ed()?.focus(); ed()?.trigger("menu", "undo", null); }], ["Redo", () => { ed()?.focus(); ed()?.trigger("menu", "redo", null); }], "-", "find", "replace", "search", "-", "format", "rename-symbol", "quick-fix", "-", "inline"] },
    { id: "view", label: "View", items: ["palette", "-", "explorer", "search", "git", "debug-view", "extensions", "-", "toggle-sidebar", "toggle-panel", "toggle-agent", "split", "zen", "-", "wrap", "color-theme", "theme"] },
    { id: "go", label: "Go", items: ["go-file", "go-symbol", "go-line", "-", "definition", "references", "next-problem", "-", "go-back", "go-forward", "-", ["Background agents", () => nav(`/app/agents/${projectId}`)], ["Back to Saker Code", () => nav("/app")]] },
    { id: "run", label: "Run", items: ["run-file", "task", "-", "debug", "debug-stop", "breakpoint", ["Edit launch.json", () => void editLaunch()], "-", "new-terminal", "terminal"] },
    { id: "help", label: "Help", items: ["keys", "import", "settings", "-", ["Documentation", () => { window.open("/documentation", "_blank", "noopener"); }]] },
  ];

  const marks = useMemo(() => {
    const d: Record<string, string> = {};
    for (const c of git?.changes || []) d[c.path.replace(/\/$/, "")] = c.status === "!" ? "!" : c.staged && c.status === "A" ? "A" : c.status === "U" ? "U" : d[c.path] || c.status;
    // A new folder means everything inside it is new.
    const dirs = (git?.untracked || []).filter((u) => u.endsWith("/"));
    if (dirs.length) for (const f of files) if (!d[f] && dirs.some((u) => f.startsWith(u))) d[f] = "U";
    return d;
  }, [git, files]);
  const gitChanges = git?.changes.length || 0;
  const activities: { id: Activity; icon: typeof Files; badge?: number; cmd: string }[] = [
    { id: "files", icon: Files, cmd: "explorer", badge: dirtyCount }, { id: "search", icon: Search, cmd: "search" }, { id: "git", icon: GitBranch, badge: gitChanges, cmd: "git" }, { id: "debug", icon: Bug, cmd: "debug-view" },
    { id: "diff", icon: FileDiff, badge: fileChanges.length, cmd: "review" }, { id: "extensions", icon: Blocks, cmd: "extensions" },
  ];
  const openActivity = (id: Activity) => { if (activity === id && sidebarOpen) { setSidebarOpen(false); return; } if (id === "search") search(); else view(id)(); };
  usePageTitle(`/app/ide`, `${activePath ? `${activePath.split("/").pop()} · ` : ""}${project?.name || "Saker Editor"} · Saker Editor`);

  const info = (id: string): TabInfo => {
    if (id === "keys:") return { title: "Keyboard shortcuts", path: "Keyboard shortcuts", kind: "keys" };
    if (id.startsWith("md:")) return { title: `Preview ${id.split("/").pop()!.replace(/^md:/, "")}`, path: id.slice(3), kind: "markdown" };
    if (id.startsWith("diff:")) { const f = diffs[id]?.file || ""; return { title: f.split("/").pop() || "Compare", path: f, kind: "diff", dirty: diffs[id]?.right === null && docs[f]?.dirty }; }
    return { title: id.split("/").pop() || id, path: id, kind: "file", dirty: docs[id]?.dirty, conflict: !!docs[id]?.conflict, mark: marks[id] === "!" ? "conflict" : marks[id] };
  };
  const langId = activePath ? modelOf(monaco, activePath)?.getLanguageId() || "" : "";
  const tools = toolsFor(langId), lspState = lsp.current?.stateFor(langId);
  const indent = activePath ? modelOf(monaco, activePath)?.getOptions() : null;
  const eol = activePath && modelOf(monaco, activePath)?.getEOL() === "\r\n" ? "CRLF" : "LF";

  function body(id: string | null, side: number) {
    if (!id) return null;
    if (id === "keys:") return <ShortcutsView commands={commands} map={keyMap} setMap={setKeyMap} onImport={() => settingsFile.current?.click()} />;
    if (id.startsWith("md:")) return <MarkdownPreview path={id.slice(3)} />;
    if (id.startsWith("diff:")) return diffs[id] ? <DiffPane key={id} doc={diffs[id]} theme={activeTheme.monaco} prefs={prefs} onOpenFile={() => void openFile(diffs[id].file)} /> : null;
    const doc = docs[id];
    if (!doc) return null;
    if (doc.picture) return <ImagePreview projectId={projectId} path={id} />;
    if (doc.binary) return <div className="kimg-none"><FileWarning size={20} />This kind of file can't be shown here.</div>;
    return (<>
      {(doc.conflict !== undefined || doc.gone) && (
        <div className="kide-banner" role="status"><TriangleAlert size={14} />
          <span>{doc.gone ? "This file was deleted or moved. Save to bring it back." : "This file changed on disk while you were editing it."}</span>
          {doc.conflict !== undefined && !doc.gone && (<>
            <button type="button" className="kbtn kbtn-sm" onClick={() => openDiff(`diff:disk:${id}`, { file: id, left: doc.conflict!, right: null, leftLabel: "On disk", rightLabel: "Yours" })}>Compare</button>
            <button type="button" className="kbtn kbtn-sm" onClick={() => { const m = modelOf(monaco, id)!; setText(m, doc.conflict!); savedVersion.current.set(id, m.getAlternativeVersionId()); setDocs((d) => ({ ...d, [id]: { saved: doc.conflict!, dirty: false } })); }}>Use the one on disk</button>
            <button type="button" className="kbtn kbtn-sm" onClick={() => setDocs((d) => ({ ...d, [id]: { ...d[id], saved: doc.conflict!, conflict: undefined, dirty: true } }))}>Keep mine</button></>)}
        </div>
      )}
      <MonacoPane key={side} path={id} theme={activeTheme.monaco} prefs={prefs} breakpoints={breakpoints[id] || []} stoppedAt={stoppedAt?.path === id ? stoppedAt.line : undefined}
                  committed={committed[id]} blame={doc.dirty ? null : blames[id]} proposal={proposal} onDecide={decide}
                  onEditor={(e) => { editors.current[side] = e; }} onFocus={() => setFocused(side)} onCursor={(c) => { if (live.current.focused === side) { setCursor(c); } }}
                  onBreakpoint={(line, how) => void onBreakpoint(id, line, how)} onShowChange={() => cmd("compare-commit").run()} />
    </>);
  }

  const style = {
    ["--kide-sidebar" as string]: `${sidebar.size}px`, ["--kide-agent" as string]: `${agentPane.size}px`, ["--kide-bottom" as string]: `${bottomPane.size}px`, ...(activeTheme.css || {}),
  } as React.CSSProperties;
  const showSide = sidebarOpen && !zen, showAgent = agentOpen && !zen, showPanel = bottomOpen && !zen;

  return (
    <div className="kide" style={style} data-ide-tone={activeTheme.type} data-zen={zen || undefined}>
      {!zen && <header className="kide-titlebar">
        <div className="kt-left">
          <Link className="kt-brand" to="/app" title="Back to Saker Code" aria-label="Back to Saker Code"><SakerMark size={16} /></Link>
          <button type="button" className="kt-project" onClick={() => setPickerOpen(true)} title="Switch project"><FolderGit2 size={14} /><span>{project?.name || "Choose a project"}</span><ChevronDown size={12} /></button>
          <nav className="kide-menubar" aria-label="Menu">
            {menus.map((m) => (
              <div key={m.id} className="kide-menu">
                <button type="button" aria-haspopup="menu" aria-expanded={menuOpen === m.id} className={menuOpen === m.id ? "active" : ""} onClick={() => setMenuOpen(menuOpen === m.id ? null : m.id)} onMouseEnter={() => { if (menuOpen) setMenuOpen(m.id); }}>{m.label}</button>
                {menuOpen === m.id && (
                  <div className="kide-menu-drop" role="menu">
                    {m.items.map((x, i) => {
                      if (x === "-") return <hr key={i} />;
                      const [label, run, keys] = typeof x === "string" ? [cmd(x).label, cmd(x).run, keysFor(x)] : [x[0], x[1], ""];
                      return <button key={i} type="button" role="menuitem" onClick={() => { setMenuOpen(null); run(); }}><span>{label}</span>{keys && <kbd>{keys}</kbd>}</button>;
                    })}
                  </div>
                )}
              </div>
            ))}
          </nav>
          {menuOpen && <div className="kide-menu-away" onMouseDown={() => setMenuOpen(null)} />}
        </div>
        <button type="button" className="kt-command" onClick={openPalette("")}><Search size={13} aria-hidden /><span>Search files and commands</span><kbd>{keysFor("go-file")}</kbd></button>
        <div className="kt-right">
          <div className="kt-layout" role="group" aria-label="Layout">
            <button type="button" className={sidebarOpen ? "on" : ""} aria-pressed={sidebarOpen} title={`Files and tools (${keysFor("toggle-sidebar")})`} aria-label="Toggle side bar" onClick={() => setSidebarOpen((v) => !v)}><PanelLeft size={15} /></button>
            <button type="button" className={bottomOpen ? "on" : ""} aria-pressed={bottomOpen} title={`Terminal and problems (${keysFor("toggle-panel")})`} aria-label="Toggle panel" onClick={cmd("toggle-panel").run}><PanelBottom size={15} /></button>
            <button type="button" className={agentOpen ? "on" : ""} aria-pressed={agentOpen} title={`Agent (${keysFor("toggle-agent")})`} aria-label="Toggle agent" onClick={() => setAgentOpen((v) => !v)}><PanelRight size={15} /></button>
          </div>
          <button type="button" className="kicon" onClick={toggle} title={theme === "dark" ? "Switch to light" : "Switch to dark"} aria-label={theme === "dark" ? "Switch to light" : "Switch to dark"}>{theme === "dark" ? <Sun size={14} /> : <Moon size={14} />}</button>
          <button type="button" className="kt-agents" onClick={() => nav(`/app/agents/${projectId}`)} title="Background agents for this project"><Bot size={14} />Agents{agentBusy && <span className="kt-dot" aria-label="Working" />}</button>
        </div>
      </header>}

      <ProjectPicker open={pickerOpen} onClose={() => setPickerOpen(false)} title="Open a project" onSelect={(p) => nav(`/app/ide/${p.id}`)} />
      <input ref={settingsFile} type="file" accept=".json,application/json" hidden onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) void importSettings(f); }} />

      <div className="kide-body">
        {!zen && <nav className="kide-activity" aria-label="Views">
          {activities.map(({ id, icon: Icon, badge, cmd: c }) => (
            <button key={id} type="button" className={activity === id && sidebarOpen ? "active" : ""} title={`${ACTIVITY_LABEL[id]}${keysFor(c) ? ` (${keysFor(c)})` : ""}`} aria-label={ACTIVITY_LABEL[id]} aria-pressed={activity === id && sidebarOpen} onClick={() => openActivity(id)}>
              <Icon size={18} />{!!badge && <span className="kide-badge">{badge > 99 ? "99+" : badge}</span>}
            </button>
          ))}
          <div className="spacer" />
          <button type="button" className={activity === "settings" && sidebarOpen ? "active" : ""} title={`Editor settings (${keysFor("settings")})`} aria-label="Editor settings" onClick={() => openActivity("settings")}><SettingsIcon size={18} /></button>
        </nav>}

        <aside className="kide-sidebar" aria-label={ACTIVITY_LABEL[activity]} hidden={!showSide}>
          <div className="kide-side-head"><span>{ACTIVITY_LABEL[activity]}</span></div>
          <div className="kide-side-body">
            {activity === "files" && (<>
              {groups.some((g) => g.tabs.length) && (
                <section className="kfx-section">
                  <button type="button" className="kfx-head" aria-expanded={open.editors} onClick={() => setOpen((o) => ({ ...o, editors: !o.editors }))}><ChevronRight size={13} className={open.editors ? "open" : ""} /><span>Open editors</span>{dirtyCount > 0 && <span className="ksc-count">{dirtyCount} unsaved</span>}</button>
                  {open.editors && groups.map((g, side) => g.tabs.map((t) => {
                    const x = info(t.id);
                    return (
                      <div key={`${side}-${t.id}`} className={`kfx-open ${side === focused && g.active === t.id ? "active" : ""} ${t.preview ? "preview" : ""}`} role="button" tabIndex={0} title={x.path} onClick={() => { setFocused(side); show(t.id, { side }); }} onKeyDown={(e) => { if (e.key === "Enter") show(t.id, { side }); }}>
                        <button type="button" className="kfx-close" aria-label={`Close ${x.title}`} onClick={(e) => { e.stopPropagation(); void closeTabs([t.id], side); }}>{x.dirty ? <span className="kfx-dirty" aria-label="Unsaved" /> : <X size={12} />}</button>
                        <FileIcon name={x.path.split("/").pop() || x.title} /><span className="ft-name">{x.title}</span><span className="kfx-dir">{x.kind === "file" ? x.path.slice(0, -x.title.length).replace(/\/$/, "") : ""}</span>
                      </div>
                    );
                  }))}
                </section>
              )}
              <section className="kfx-section kfx-project">
                <div className="kfx-head kfx-head-row">
                  <button type="button" className="kfx-head" aria-expanded={open.project} onClick={() => setOpen((o) => ({ ...o, project: !o.project }))}><ChevronRight size={13} className={open.project ? "open" : ""} /><span>{project?.name || "Project"}</span></button>
                  <span className="kfx-actions">
                    <button type="button" className="kicon" title="New file" aria-label="New file" onClick={() => startCreate("file")}><FilePlus2 size={14} /></button>
                    <button type="button" className="kicon" title="New folder" aria-label="New folder" onClick={() => startCreate("folder")}><FolderPlus size={14} /></button>
                    <button type="button" className="kicon" title="Refresh" aria-label="Refresh" onClick={() => { void loadTree().catch(fail); void syncFromDisk(); void refreshGit(); }}><RefreshCw size={13} /></button>
                    <button type="button" className="kicon" title="Collapse folders" aria-label="Collapse folders" onClick={() => setCollapseSignal((n) => n + 1)}><ListCollapse size={14} /></button>
                  </span>
                </div>
                {createKind && (
                  <form className="kide-create" onSubmit={createEntry}>
                    {createKind === "folder" ? <FolderPlus size={14} /> : <FilePlus2 size={14} />}
                    <input autoFocus placeholder={createKind === "folder" ? "Folder name, for example src/components" : "File name, for example src/app.ts"} aria-label={createKind === "folder" ? "Folder name" : "File name"} value={newPath} spellCheck={false}
                           onChange={(e) => setNewPath(e.target.value)} onBlur={() => { if (!newPath.trim() || newPath.endsWith("/")) { setCreateKind(null); setNewPath(""); } }} onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); setCreateKind(null); setNewPath(""); } }} />
                  </form>
                )}
                {open.project && (entries.length === 0 ? (loaded ? (
                  <div className="ksc-start"><Files size={20} /><strong>This project is empty</strong><p>Create a file, import a repository, or ask the agent to scaffold one.</p><button type="button" className="kbtn kbtn-primary kbtn-sm" onClick={() => startCreate("file")}>New file</button></div>
                ) : <p className="ksc-none">Loading files…</p>) : (
                  <FileTreeView nodes={tree} activePath={reveal || activePath} onOpen={(p) => { setReveal(null); void openFile(p, { preview: true }); }} onKeep={(p) => show(p, { preview: false })} decorations={marks} collapseSignal={collapseSignal}
                                onRenameTo={renameTo} onDelete={(p) => void deletePath(p)} onDuplicate={(p) => void duplicate(p)} onUpload={(dir, l) => void upload(dir, l)} rootPath={project?.local_path}
                                onFindIn={(dir) => { setSearchSeed({ text: "", n: Date.now() }); setActivity("search"); window.setTimeout(() => window.dispatchEvent(new CustomEvent("saker:search-in", { detail: dir })), 50); }}
                                onNewFile={(dir) => startCreate("file", dir)} onNewFolder={(dir) => startCreate("folder", dir)}
                                onOpenTerminal={(dir) => { showBottom("terminal"); setTermAt({ dir, n: Date.now() }); }} />
                ))}
              </section>
              <section className="kfx-section">
                <button type="button" className="kfx-head" aria-expanded={open.outline} onClick={() => setOpen((o) => ({ ...o, outline: !o.outline }))}><ChevronRight size={13} className={open.outline ? "open" : ""} /><span>Outline</span></button>
                {open.outline && <OutlineView path={activePath && docs[activePath] && !docs[activePath].picture ? activePath : null} line={cursor.line} onGo={(l) => goTo(l)} />}
              </section>
            </>)}
            <div hidden={activity !== "search"}>
              {(activity === "search" || searchSeed) && <SearchView projectId={projectId} seed={searchSeed} dialog={dialog} onError={setError} onOpen={(path, line, col, length) => void openFile(path, { line, col, length, preview: true })}
                beforeReplace={async (paths) => { for (const p of paths) if (live.current.docs[p]?.dirty && !(await save(p))) throw new Error("Save your open files first."); }} afterReplace={async (paths) => { await syncFromDisk(paths); refreshGitSoon(); }} />}
            </div>
            {activity === "git" && (
              <SourceControlView projectId={projectId} project={project} status={git} log={gitLog} checkpoints={checkpoints} dialog={dialog} onRefresh={refreshGit} onOpen={(f) => void openFile(f)} onError={setError} onLog={log} saveAll={saveAll}
                                 onDiff={(c) => void showDiff(c)} onPickBranch={() => void chooseBranch()} onFilesChanged={async () => { await loadTree(); await syncFromDisk(); }}
                                 onCommitDiff={(sha, path, subject) => void Promise.all([api.gitFile(projectId, path, `${sha}^`).catch(() => ({ content: "" })), api.gitFile(projectId, path, sha)]).then(([a, b]) => openDiff(`diff:${sha}:${path}`, { file: path, left: a.content, right: b.content, leftLabel: "Before", rightLabel: subject.slice(0, 50) })).catch(fail)}
                                 onRestoreCheckpoint={async (id) => { await api.restoreCheckpoint(projectId, id); await loadTree(); await syncFromDisk(); await refreshCheckpoints(); }} />
            )}
            {/* Stays while hidden, so a debugging session goes on. */}
            <div hidden={activity !== "debug"}>
              <DebugView ref={dbg} localPath={localPath} desktop={isDesktopShell()} activePath={activePath} files={fileSet} read={(p) => api.readFile(projectId, p).then((r) => r.content)} saveAll={saveAll} breakpoints={breakpoints} onBreakpoints={changeBreakpoints}
                         onOpen={(path, line) => void openFile(path, { line, preview: true })} onStoppedAt={setStoppedAt} onState={(s) => { setDebugState(s); if (s !== "off") { setBottomTab("debug"); setBottomOpen(true); } }}
                         onOutput={(text, kind) => setDebugLog((l) => [...l.slice(-800), { text, kind }])} onRunInTerminal={(c) => runCommand("Install", c)} onEditLaunch={() => void editLaunch()} onOpenFolder={() => void openLocalFolder()} />
            </div>
            {activity === "diff" && (
              <ChangesView projectId={projectId} changes={fileChanges} setChanges={setFileChanges} activeCheckpointId={activeCheckpointId} monacoTheme={activeTheme.monaco} openFile={async (p) => { await syncFromDisk([p]); if (live.current.entries.some((e) => e.path === p)) await openFile(p, { preview: true }); }} reload={async () => { await loadTree(); await syncFromDisk(); refreshGitSoon(); }} onError={setError} onLog={log}
                           onCompare={(c) => openDiff(`diff:agent:${c.path}`, { file: c.path, left: c.before || "", right: c.after || "", leftLabel: "Before the agent", rightLabel: "After" })} />
            )}
            {activity === "extensions" && <ExtensionsView onRuntime={setExtRuntime} onError={setError} />}
            {activity === "settings" && (
              <SettingsView prefs={prefs} update={updatePrefs} reset={resetPrefs} themes={allThemes} models={models} modelId={modelId} onModel={setModelId} fromProject={fromProject} onShortcuts={() => show("keys:")} onImport={() => settingsFile.current?.click()} onBrowseThemes={() => setActivity("extensions")}
                            onOpenRules={() => void (async () => { try { await api.readFile(projectId, ".saker/rules.md"); } catch { await api.writeFile(projectId, ".saker/rules.md", "# Project rules\n\n").catch(fail); await loadTree(); } await openFile(".saker/rules.md"); })()} />
            )}
          </div>
        </aside>
        {showSide && <div className="kide-splitter-v" onMouseDown={sidebar.beginDrag("x")} />}

        <div className="kide-maincol">
          {debugState !== "off" && dbg.current && <DebugBar state={debugState} dbg={dbg.current} keys={keysFor} />}
          <section className="kide-center" hidden={panelMax && showPanel}>
            {groups.map((g, side) => (
              <div key={side} className="kgroup-wrap" style={side === 1 ? { flex: `0 0 ${split.size}px` } : { flex: 1 }}>
                {side === 1 && <div className="kide-splitter-v" onMouseDown={split.beginDrag("x", true)} />}
                <EditorGroup group={g} index={side} focused={side === focused && groups.length > 1} info={info} keys={keysFor} crumb={null}
                             onFocus={() => setFocused(side)} onActivate={(id) => { show(id, { side }); }} onKeep={(id) => show(id, { side, preview: false })} onPin={(id) => setGroups((all) => all.map((x, i) => { if (i !== side) return x; const tabs = x.tabs.map((t) => (t.id === id ? { ...t, pinned: !t.pinned, preview: false } : t)); return { ...x, tabs: [...tabs.filter((t) => t.pinned), ...tabs.filter((t) => !t.pinned)] }; }))}
                             onClose={(ids) => void closeTabs(ids, side)} onDrop={(id, from, before) => dropTab(id, from, side, before)} onSplit={splitWith} onReveal={(p) => { setReveal(p); setActivity("files"); setSidebarOpen(true); }}
                             onPreview={g.active && isFile(g.active) && /\.mdx?$/i.test(g.active) ? () => splitWith(`md:${g.active}`) : undefined} onRun={g.active && isFile(g.active) && runFileCommand(g.active) ? () => { setFocused(side); void runFile(); } : undefined}
                             onInline={g.active && docs[g.active] && !docs[g.active].picture && !docs[g.active].binary ? () => { setFocused(side); setInlineOpen(true); } : undefined}>
                  {g.active ? body(g.active, side) : (
                    <div className="kide-editor-empty kide-welcome">
                      <span className="kide-welcome-mark"><SakerMark size={28} /></span><h2>{project?.name || "Your project"}</h2>
                      <p className="muted">Open a file, or ask the agent to make a change. It runs your tests before it hands the change back.</p>
                      <div className="kide-welcome-actions">
                        <button type="button" className="kbtn" onClick={openPalette("")}><Search size={14} />Open a file</button>
                        <button type="button" className="kbtn" onClick={() => startCreate("file")}><FilePlus2 size={14} />New file</button>
                        <button type="button" className="kbtn" onClick={cmd("agent").run}><Bot size={14} />Ask the agent</button>
                      </div>
                      <dl className="kide-keys">{["go-file", "palette", "inline", "agent", "terminal", "search"].map((id) => <div key={id}><dt>{cmd(id).label}</dt><dd><kbd>{keysFor(id)}</kbd></dd></div>)}</dl>
                    </div>
                  )}
                  {inlineOpen && side === focused && activePath && (
                    <form className="kide-inline-edit" onSubmit={(e) => { e.preventDefault(); void runInlineEdit(); }}>
                      <div className="kide-inline-row"><Sparkles size={15} className="kide-inline-icon" />
                        <input autoFocus value={inlineText} disabled={inlineBusy} onChange={(e) => setInlineText(e.target.value)} aria-label="What to change" placeholder={cursor.selected ? "Describe the change to the selected code" : `Describe the change to ${activePath.split("/").pop()}`} />
                        <button type="button" className="kicon" aria-label="Close" onClick={() => setInlineOpen(false)}><X size={14} /></button>
                      </div>
                      <div className="kide-inline-foot">
                        <span>{cursor.selected ? `${cursor.text.split("\n").length} selected line${cursor.text.includes("\n") ? "s" : ""}` : "Whole file"} · {models.find((m) => m.id === modelId)?.name || "Auto"}</span>
                        <button type="submit" className="kbtn kbtn-primary kbtn-sm" disabled={inlineBusy || !inlineText.trim()}>{inlineBusy ? "Working…" : "Make the change"}</button>
                      </div>
                    </form>
                  )}
                </EditorGroup>
              </div>
            ))}
          </section>

          {showPanel && !panelMax && <div className="kide-splitter-h" onMouseDown={bottomPane.beginDrag("y", true)} />}
          <div className={`kide-bottom ${panelMax ? "max" : ""}`} hidden={!showPanel}>
            <div className="kide-bottom-tabs" role="tablist">
              {([["terminal", "Terminal", TerminalIcon, 0], ["problems", "Problems", CircleX, errorCount + warningCount], ["output", "Output", ListTree, 0], ["debug", "Debug console", Bug, 0]] as [BottomTab, string, typeof Files, number][]).map(([t, label, Icon, count]) => (
                <button key={t} type="button" role="tab" aria-selected={bottomTab === t} className={bottomTab === t ? "active" : ""} onClick={() => showBottom(t)}><Icon size={13} />{label}{count > 0 && <span className="kide-count">{count}</span>}</button>
              ))}
              <div className="grow" />
              <button type="button" className="kicon" title={panelMax ? "Restore panel" : "Maximise panel"} aria-label={panelMax ? "Restore panel" : "Maximise panel"} onClick={() => setPanelMax((v) => !v)}>{panelMax ? <Minimize2 size={13} /> : <Maximize2 size={13} />}</button>
              <button type="button" className="kicon" title={`Close panel (${keysFor("toggle-panel")})`} aria-label="Close panel" onClick={() => { setBottomOpen(false); setPanelMax(false); }}><X size={14} /></button>
            </div>
            <div className="kide-bottom-body">
              {/* Terminals keep running while another tab, or nothing, is showing. */}
              {terminalUsed && <div className="kpanel-fill" hidden={bottomTab !== "terminal"}><TerminalPanel projectId={projectId} active={bottomTab === "terminal" && showPanel} localPath={onThisComputer ? localPath : null} openAt={termAt} runAt={runAt} themeKey={activeTheme.id} /></div>}
              {bottomTab === "problems" && <ProblemsPanel problems={problems} onOpen={(path, line, col) => void openFile(path, { line, col })} onFix={fixProblems} />}
              {bottomTab === "output" && (output ? <pre className="kide-output">{output}</pre> : <p className="kide-panel-empty">Messages from Git and extensions appear here.</p>)}
              {bottomTab === "debug" && <DebugConsole log={debugLog} live={debugState === "stopped"} onClear={() => setDebugLog([])} onEval={async (x) => { setDebugLog((l) => [...l, { text: `› ${x}\n`, kind: "in" }]); const v = await dbg.current?.hover(x); setDebugLog((l) => [...l, { text: `${v ?? "That didn't work here."}\n`, kind: v == null ? "stderr" : "stdout" }]); }} />}
            </div>
          </div>
        </div>

        {showAgent && <div className="kide-splitter-v kide-agent-split" onMouseDown={agentPane.beginDrag("x", true)} />}
        <div className="kide-agent-wrap" hidden={!showAgent}>
          <AgentPane ref={agent} project={project} projectId={projectId} models={models} modelId={modelId} onModel={setModelId} files={files} activePath={activePath} openFiles={Object.keys(docs)}
                     selection={selection || (cursor.text.trim().length > 2 && activePath ? { text: cursor.text, line: cursor.line } : null)} onClearSelection={() => { setSelection(null); setCursor((c) => ({ ...c, text: "", selected: 0 })); }}
                     beforeRun={saveAll} onFinished={onAgentDone} onBusy={setAgentBusy} onError={setError} onClose={() => setAgentOpen(false)} />
        </div>
      </div>

      {error && <div className="kide-toast" role="alert"><span>{error}</span><button type="button" className="kicon" aria-label="Dismiss" onClick={() => setError("")}><X size={13} /></button></div>}

      <footer className="kide-statusbar">
        <button type="button" className="sb-item sb-branch" onClick={() => (git?.is_repo ? void chooseBranch() : openActivity("git"))} title={git?.is_repo ? "Switch or create a branch" : "Source control"}><GitBranch size={12} />{!git?.is_repo ? "No repository" : !git.branch || git.branch === "HEAD" ? (gitLog.length ? "No branch" : "New repository") : git.branch}{gitChanges > 0 && "*"}</button>
        {!!git && git.ahead + git.behind > 0 && <button type="button" className="sb-item" title={`${git.behind} to pull, ${git.ahead} to push`} onClick={view("git")}>{git.behind}<ArrowDownToLine size={11} />{git.ahead}<ArrowUpFromLine size={11} /></button>}
        <button type="button" className="sb-item" onClick={paneFor("problems")} title="Problems"><CircleX size={12} />{errorCount}<TriangleAlert size={12} />{warningCount}</button>
        {agentBusy && <button type="button" className="sb-item sb-agent" onClick={() => setAgentOpen(true)}><span className="sb-pulse" />Agent working</button>}
        <span className="sb-grow" />
        {activePath && langId && (<>
          <button type="button" className="sb-item" title="Go to a line" onClick={openPalette(":")}>Ln {cursor.line}, Col {cursor.col}{cursor.selected > 0 && ` (${cursor.selected} selected)`}</button>
          <button type="button" className="sb-item" title="Indentation" onClick={chooseIndent}>{indent?.insertSpaces ? "Spaces" : "Tabs"}: {indent?.tabSize}</button>
          <button type="button" className="sb-item" title="Line endings. Click to switch." onClick={() => { const m = modelOf(monaco, activePath)!; m.pushEOL(eol === "LF" ? 1 : 0); setLspTick((n) => n + 1); }}>{eol}</button>
          <button type="button" className="sb-item" title="Change the language" onClick={chooseLanguage}>{languageLabel(monaco, langId)}</button>
          {tools && !(lspState === "missing" && BUILT_IN.has(langId)) && (lspState === "missing" && tools.install && onThisComputer ? (
            <button type="button" className="sb-item sb-warn" title={`Install the ${tools.name} language server to get completion, errors and go to definition`} onClick={() => { runCommand("Install", tools.install!, undefined, true); const t = window.setInterval(() => { if (lsp.current?.stateFor(langId) === "ready") window.clearInterval(t); else lsp.current?.retry(langId); }, 8000); window.setTimeout(() => window.clearInterval(t), 180_000); }}>Install {tools.name} support</button>
          ) : lspState && lspState !== "none" && lspState !== "missing" ? (
            <button type="button" className="sb-item" title={lspState === "stopped" ? `The ${tools.name} language server stopped. Click to start it again.` : `${tools.name} language server`} onClick={() => { if (lspState === "stopped") lsp.current?.retry(langId); }}><span className={`sb-led ${lspState === "ready" ? "on" : ""}`} />{lspState === "starting" ? "Starting…" : lspState === "stopped" ? "Restart" : tools.name}</button>
          ) : null)}
        </>)}
        <span className="sb-item" title={project?.local_path || "Files live on Saker's cloud computer"}>{project?.local_path ? "This computer" : "Cloud"}</span>
      </footer>

      {palette !== null && <CommandPalette key={`${palette}${pick?.title || ""}`} open start={palette || ""} pick={pick} onClose={() => { setPalette(null); setPick(null); }} files={files} recent={recent.filter((f) => fileSet.has(f))} commands={commands.map((c) => ({ id: c.id, label: c.label, keys: showKeys(keysOf(c, keyMap)), run: c.run }))}
                      symbols={async () => (activePath ? (await symbolsOf(activePath)).map((s) => ({ name: s.name, detail: s.detail, line: s.selectionRange.startLineNumber, depth: s.depth })) : [])}
                      onOpenFile={(p, line) => void openFile(p, { line })} onLine={(l, c) => goTo(l, c)} onSearch={(q) => { setSearchSeed({ text: q, n: Date.now() }); view("search")(); }} />}
      {dialog.element}
    </div>
  );
}

function DebugConsole({ log, live, onEval, onClear }: { log: { text: string; kind: string }[]; live: boolean; onEval: (x: string) => void; onClear: () => void }) {
  const [x, setX] = useState("");
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [log.length]);
  return (
    <div className="kdbg-console">
      <pre className="kide-output">{log.length ? log.map((l, i) => <span key={i} data-kind={l.kind}>{l.text}</span>) : <span className="muted">What your program prints while you debug it appears here.</span>}<div ref={end} /></pre>
      <form onSubmit={(e) => { e.preventDefault(); if (x.trim()) { onEval(x.trim()); setX(""); } }}><span aria-hidden>›</span><input value={x} disabled={!live} onChange={(e) => setX(e.target.value)} placeholder={live ? "Type an expression to see its value" : "Pause the program to check values"} aria-label="Expression" spellCheck={false} />
        {log.length > 0 && <button type="button" className="ksc-link" onClick={onClear}>Clear</button>}</form>
    </div>
  );
}
