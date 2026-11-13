import Editor from "@monaco-editor/react";
import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type AgentTask, type Project } from "../lib/api";
import CommandPalette, { type PaletteAction } from "../ide/CommandPalette";
import FileTreeView from "../ide/FileTreeView";
import { buildFileTree, parseAtMentions } from "../ide/fileTree";
import { EXTENSION_CATALOG, loadEnabledExtensions, saveEnabledExtensions } from "../ide/extensions";
import { useResizable } from "../ide/useResizable";
import { useTheme } from "../lib/theme";
import "../styles/ide.css";

type Tab = { path: string; content: string; dirty?: boolean };
type Activity = "files" | "search" | "git" | "repos" | "extensions" | "settings" | "diff";
type AgentMode = "ask" | "plan" | "agent" | "debug";
type BottomTab = "terminal" | "problems" | "output" | "debug";
type Environment = "this-pc" | "cloud";
type FileChange = { path: string; diff: string; tool?: string; ok?: boolean };

const MODE_PROMPTS: Record<AgentMode, string> = {
  ask: "ASK MODE (read-only). Answer using project context. Do not claim files were edited.",
  plan: "PLAN MODE. Produce a numbered implementation plan only. Do not edit files.",
  agent: "AGENT MODE. Use tools to inspect/edit/test. Only claim success when tools confirm it.",
  debug: "DEBUG MODE. Diagnose failures and apply minimal verified fixes via tools.",
};

export default function IdeWorkspace() {
  const { projectId = "" } = useParams();
  const { theme, toggle } = useTheme();
  const sidebar = useResizable("sidebar", 280, 200, 480);
  const agentPane = useResizable("agent", 380, 280, 640);
  const bottomPane = useResizable("bottom", 220, 120, 420);

  const [project, setProject] = useState<Project | null>(null);
  const [entries, setEntries] = useState<{ path: string; type: string }[]>([]);
  const [tabs, setTabs] = useState<Tab[]>([]);
  const [activePath, setActivePath] = useState<string | null>(null);
  const [activity, setActivity] = useState<Activity>("files");
  const [agentMode, setAgentMode] = useState<AgentMode>("agent");
  const [bottomTab, setBottomTab] = useState<BottomTab>("terminal");
  const [environment, setEnvironment] = useState<Environment>("this-pc");
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [agentOpen, setAgentOpen] = useState(true);
  const [bottomOpen, setBottomOpen] = useState(true);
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
  const [terminalOut, setTerminalOut] = useState("Kernel IDE Terminal\n");
  const [termCmd, setTermCmd] = useState("");
  const [pendingApproveCmd, setPendingApproveCmd] = useState<string | null>(null);
  const [problems, setProblems] = useState<string[]>(["No problems detected."]);
  const [outputLog, setOutputLog] = useState("Ready.\n");
  const [debugLog, setDebugLog] = useState("Debug console ready.\n");
  const [modelId, setModelId] = useState("openai:gpt-4o-mini");
  const [models, setModels] = useState<{ id: string; configured: boolean; name: string }[]>([]);
  const [prompt, setPrompt] = useState("");
  const [agentLog, setAgentLog] = useState("Shared Kernel agent · Ask / Plan / Agent / Debug\n");
  const [selection, setSelection] = useState("");
  const [listening, setListening] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [extEnabled, setExtEnabled] = useState(loadEnabledExtensions());
  const [gh, setGh] = useState<Record<string, unknown> | null>(null);
  const [repos, setRepos] = useState<{ full_name: string; default_branch: string; private: boolean }[]>([]);
  const recognitionRef = useRef<{ stop: () => void } | null>(null);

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
    void api.models().then((m) => setModels(m.models));
    void api.githubStatus().then(setGh).catch(() => setGh(null));
    void refreshCheckpoints();
    void api.sandbox().then((s) => setTerminalOut((t) => t + `[sandbox] ${String(s.message || "")}\n`));
  }, [projectId]);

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
    setProblems((d) => [`Saved ${activeTab.path}`, ...d].slice(0, 40));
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
    if (environment === "cloud") {
      setTerminalOut((t) => t + `\n$ ${command}\n[blocked] Cloud environment not provisioned.\n`);
      return;
    }
    setTerminalOut((t) => t + `\n$ ${command}\n`);
    const res = await api.execute(projectId, command, approved);
    if (res.blocked) {
      setTerminalOut((t) => t + `[blocked] ${res.reason}\n`);
      if ((res.reason || "").toLowerCase().includes("approval")) setPendingApproveCmd(command);
      return;
    }
    setPendingApproveCmd(null);
    setTerminalOut((t) => t + (res.stdout || "") + (res.stderr || "") + `\n[exit ${res.exit_code}]\n`);
  }

  function collectChanges(task: AgentTask) {
    const changes = (task.result?.file_changes as FileChange[] | undefined) || [];
    if (changes.length) {
      setFileChanges(changes);
      setActivity("diff");
      setSidebarOpen(true);
    }
  }

  async function runIdeAgent(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    const stamped = `${MODE_PROMPTS[agentMode]}\n\nUser request:\n${prompt}`;
    setAgentLog((l) => l + `\n[${agentMode}] ${prompt}\n`);
    try {
      if (agentMode === "ask" || agentMode === "plan") {
        const res = await api.chat({
          message: stamped,
          project_id: projectId,
          model_id: modelId,
          surface: "ide",
          selection: selection || undefined,
          open_files: tabs.map((t) => t.path),
          mentions,
        });
        setAgentLog((l) => l + res.content + "\n");
      } else {
        const task = await api.createAgentTask({
          project_id: projectId,
          goal: stamped,
          model_id: modelId,
          surface: "ide",
          context: { open_files: tabs.map((t) => t.path), selection, active_file: activePath, mode: agentMode, environment, mentions },
        });
        setAgentLog((l) => l + `queued cloud task ${task.id} (status=${task.status}). Continues if you close this tab.\n`);
        // Poll persisted state — execution is worker-owned, not request-owned.
        for (let i = 0; i < 45; i++) {
          await new Promise((r) => setTimeout(r, 2000));
          const latest = await api.agentTask(task.id);
          const ev = await api.agentEvents(task.id);
          const last = ev[ev.length - 1];
          if (last) setAgentLog((l) => l + `[${latest.status}] ${last.kind}\n`);
          collectChanges(latest);
          if (latest.status === "awaiting_approval") {
            const pending = String((latest.result as { pending_command?: string })?.pending_command || "");
            if (pending) setPendingApproveCmd(pending);
            setBottomTab("terminal");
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
      }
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
      setFileChanges([{ path: res.path, diff: res.diff, tool: "inline_edit", ok: true }]);
      setActivity("diff");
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

  return (
    <div className="kide" style={layoutStyle}>
      <div className="kide-menubar">
        <Link to="/dashboard">Kernel</Link>
        <span className="sep" />
        <button onClick={() => setPaletteOpen(true)}>Command Palette</button>
        <button onClick={() => setInlineOpen(true)}>Inline Edit</button>
        <button onClick={() => void save()} disabled={!activeTab}>Save</button>
        <button onClick={() => setCreateKind("file")}>New File</button>
        <button onClick={() => setCreateKind("folder")}>New Folder</button>
        <div className="kide-env">
          <select value={environment} onChange={(e) => setEnvironment(e.target.value as Environment)}>
            <option value="this-pc">This PC</option>
            <option value="cloud">Cloud (unavailable)</option>
          </select>
          <button onClick={toggle}>{theme === "dark" ? "Light" : "Dark"}</button>
          <Link to={`/agent/${projectId}`}>Kernel Agent</Link>
        </div>
      </div>

      <div className="kide-body">
      <nav className="kide-activity">
        {([
          ["files", "📁"],
          ["search", "⌕"],
          ["git", "⎇"],
          ["diff", "±"],
          ["repos", "⌘"],
          ["extensions", "▣"],
        ] as [Activity, string][]).map(([id, icon]) => (
          <button key={id} className={activity === id ? "active" : ""} onClick={() => { setActivity(id); setSidebarOpen(true); }}>{icon}</button>
        ))}
        <div className="spacer" />
        <button className={activity === "settings" ? "active" : ""} onClick={() => { setActivity("settings"); setSidebarOpen(true); }}>⚙</button>
      </nav>

      {sidebarOpen && (
        <>
          <aside className="kide-sidebar">
            <div className="kide-side-head">
              <span>{activity.toUpperCase()}</span>
              {activity === "files" && (
                <div className="kide-side-actions">
                  <button onClick={() => setCreateKind("file")}>＋</button>
                  <button onClick={() => setCreateKind("folder")}>📁</button>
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
                  <FileTreeView nodes={tree} activePath={activePath} onOpen={(p) => void openFile(p)} />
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
                    <h4>Changes</h4>
                    {tabs.filter((t) => t.dirty).map((t) => <div key={t.path}>M {t.path}</div>)}
                    {!tabs.some((t) => t.dirty) && <p className="muted">No unsaved edits</p>}
                  </div>
                  <div className="kide-card">
                    <h4>Remote</h4>
                    <p className="muted">{project?.github_repo || "Not linked"}</p>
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
                  {fileChanges.map((c, i) => (
                    <div className="kide-card" key={`${c.path}-${i}`}>
                      <h4>{c.path}</h4>
                      <pre className="kide-diff">{c.diff || "(no diff)"}</pre>
                      <div className="cta-row">
                        <button className="primary" onClick={() => void openFile(c.path)}>Open</button>
                        <button onClick={() => setFileChanges((prev) => prev.filter((_, idx) => idx !== i))}>Dismiss</button>
                      </div>
                    </div>
                  ))}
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
                  {EXTENSION_CATALOG.map((ext) => (
                    <div className="kide-card" key={ext.id}>
                      <h4>{ext.name}</h4>
                      <p className="muted">{ext.description}</p>
                      <button className={extEnabled[ext.id] ? "primary" : ""} onClick={() => {
                        const next = { ...extEnabled, [ext.id]: !extEnabled[ext.id] };
                        setExtEnabled(next);
                        saveEnabledExtensions(next);
                      }}>{extEnabled[ext.id] ? "Enabled" : "Enable"}</button>
                    </div>
                  ))}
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
                    <p className="muted">Project rules load from `.kernel/rules.md`.</p>
                  </div>
                  <div className="kide-card">
                    <Link to="/settings">Account settings</Link>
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
              onChange={(v) => setTabs((prev) => prev.map((t) => (t.path === activeTab.path ? { ...t, content: v || "", dirty: true } : t)))}
              onMount={(editor) => {
                editor.onDidChangeCursorSelection((sel) => {
                  const model = editor.getModel();
                  if (!model) return;
                  setSelection(model.getValueInRange(sel.selection));
                  const pos = sel.selection.getStartPosition();
                  setCursor({ line: pos.lineNumber, col: pos.column });
                });
              }}
              options={{ fontFamily: "IBM Plex Mono, monospace", fontSize: 13, minimap: { enabled: true }, automaticLayout: true, smoothScrolling: true }}
            />
          ) : (
            <div className="muted" style={{ padding: "1.25rem" }}>Open a file, or press Ctrl/Cmd+P for the command palette.</div>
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
              {bottomTab === "terminal" && terminalOut}
              {bottomTab === "problems" && problems.join("\n")}
              {bottomTab === "output" && outputLog}
              {bottomTab === "debug" && debugLog}
            </div>
            {bottomTab === "terminal" && (
              <form className="kide-term-input" onSubmit={(e) => { e.preventDefault(); const c = termCmd; setTermCmd(""); void runTerminal(c); }}>
                <input value={termCmd} onChange={(e) => setTermCmd(e.target.value)} placeholder="Terminal command…" />
                <button className="primary" type="submit">Run</button>
                {pendingApproveCmd && <button type="button" onClick={() => void runTerminal(pendingApproveCmd, true)}>Approve</button>}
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
              <span>IDE Agent</span>
              <button onClick={() => setAgentOpen(false)}>×</button>
            </div>
            <div className="kide-modes">
              {(["ask", "plan", "agent", "debug"] as AgentMode[]).map((m) => (
                <button key={m} className={agentMode === m ? "active" : ""} onClick={() => setAgentMode(m)}>{m}</button>
              ))}
            </div>
            <div className="kide-agent-log">{agentLog}</div>
            <form className="kide-composer" onSubmit={runIdeAgent}>
              <div className="kide-composer-tools">
                <select value={modelId} onChange={(e) => setModelId(e.target.value)}>
                  {models.map((m) => <option key={m.id} value={m.id} disabled={!m.configured}>{m.name}</option>)}
                </select>
                <button type="button" className={listening ? "primary" : ""} onClick={toggleVoice}>{listening ? "Listening…" : "Voice"}</button>
                <button type="button" onClick={() => setPrompt((p) => p + (selection ? `\n\nSelected:\n${selection}` : ""))}>@selection</button>
              </div>
              {mentions.length > 0 && <div className="muted">Mentions: {mentions.join(", ")}</div>}
              <textarea placeholder="Ask, plan, or instruct… Use @path/to/file for context" value={prompt} onChange={(e) => setPrompt(e.target.value)} required />
              <button className="primary" disabled={busy} type="submit">{busy ? "Cloud task…" : `Queue ${agentMode}`}</button>
            </form>
          </aside>
        </>
      )}
      </div>

      <div className="kide-statusbar">
        <span>{project?.name || "project"}</span>
        <span>{activePath || "no file"}</span>
        <span>Ln {cursor.line}, Col {cursor.col}</span>
        <span>{environment === "this-pc" ? "This PC" : "Cloud"}</span>
        <span>{modelId}</span>
        <span>{theme}</span>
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
