import Editor from "@monaco-editor/react";
import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type AgentTask, type Project } from "../lib/api";
import { EXTENSION_CATALOG, loadEnabledExtensions, saveEnabledExtensions } from "../ide/extensions";
import { useTheme } from "../lib/theme";
import "../styles/ide.css";

type Tab = { path: string; content: string; dirty?: boolean };
type Activity = "files" | "search" | "git" | "repos" | "extensions" | "settings";
type AgentMode = "ask" | "plan" | "agent" | "debug";
type BottomTab = "terminal" | "problems" | "output" | "debug";
type Environment = "this-pc" | "cloud";

const MODE_PROMPTS: Record<AgentMode, string> = {
  ask: "ASK MODE (read-only). Answer using project context. Do not claim files were edited.",
  plan: "PLAN MODE. Produce a numbered implementation plan only. Do not edit files.",
  agent: "AGENT MODE. Use tools to inspect/edit/test. Only claim success when tools confirm it.",
  debug: "DEBUG MODE. Diagnose failures from selection/errors, propose and apply minimal fixes via tools when needed.",
};

export default function IdeWorkspace() {
  const { projectId = "" } = useParams();
  const { theme, toggle } = useTheme();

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
  const [agentMaximized, setAgentMaximized] = useState(false);
  const [editorMaximized, setEditorMaximized] = useState(false);

  const [search, setSearch] = useState("");
  const [searchHits, setSearchHits] = useState<{ path: string; line: number; snippet: string }[]>([]);
  const [newPath, setNewPath] = useState("");
  const [createKind, setCreateKind] = useState<"file" | "folder" | null>(null);

  const [terminalOut, setTerminalOut] = useState("Kernel IDE Terminal\nSandbox-backed commands only. Dangerous commands need approval.\n");
  const [termCmd, setTermCmd] = useState("");
  const [pendingApproveCmd, setPendingApproveCmd] = useState<string | null>(null);
  const [problems, setProblems] = useState<string[]>(["No problems detected."]);
  const [outputLog, setOutputLog] = useState("Ready.\n");
  const [debugLog, setDebugLog] = useState("Debug console ready. Use Debug agent mode for repair workflows.\n");

  const [modelId, setModelId] = useState("openai:gpt-4o-mini");
  const [models, setModels] = useState<{ id: string; configured: boolean; name: string }[]>([]);
  const [prompt, setPrompt] = useState("");
  const [agentLog, setAgentLog] = useState("Kernel IDE agent sidebar — shared engine with Kernel Agent.\nModes: Ask · Plan · Agent · Debug\n");
  const [selection, setSelection] = useState("");
  const [listening, setListening] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [extEnabled, setExtEnabled] = useState<Record<string, boolean>>(loadEnabledExtensions());
  const [gh, setGh] = useState<Record<string, unknown> | null>(null);
  const [repos, setRepos] = useState<{ full_name: string; default_branch: string; private: boolean }[]>([]);
  const recognitionRef = useRef<{ stop: () => void } | null>(null);

  const activeTab = useMemo(() => tabs.find((t) => t.path === activePath) || null, [tabs, activePath]);

  const files = useMemo(() => entries.filter((e) => e.type === "file"), [entries]);
  const dirs = useMemo(() => entries.filter((e) => e.type === "dir"), [entries]);

  const layoutClass = [
    "kide",
    !sidebarOpen || editorMaximized || agentMaximized ? "sidebar-collapsed" : "",
    !agentOpen || editorMaximized ? "agent-collapsed" : "",
    !bottomOpen || editorMaximized || agentMaximized ? "bottom-collapsed" : "",
    agentMaximized ? "agent-maximized" : "",
    editorMaximized ? "editor-maximized" : "",
  ]
    .filter(Boolean)
    .join(" ");

  async function loadTree() {
    const tree = await api.fileTree(projectId);
    setEntries(tree.entries);
  }

  useEffect(() => {
    void api.project(projectId).then(setProject).catch((e) => setError(e.message));
    void loadTree().catch((e) => setError(e.message));
    void api.models().then((m) => setModels(m.models));
    void api.githubStatus().then(setGh).catch(() => setGh(null));
    void api.sandbox().then((s) => {
      setTerminalOut((t) => t + `\n[sandbox] ${String(s.message || JSON.stringify(s))}\n`);
    });
  }, [projectId]);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        void save();
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "b") {
        e.preventDefault();
        setSidebarOpen((v) => !v);
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "j") {
        e.preventDefault();
        setBottomOpen((v) => !v);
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
      if (activePath === path) setActivePath(next[next.length - 1]?.path || null);
      return next;
    });
  }

  async function save() {
    if (!activeTab) return;
    await api.writeFile(projectId, activeTab.path, activeTab.content);
    setTabs((prev) => prev.map((t) => (t.path === activeTab.path ? { ...t, dirty: false } : t)));
    setProblems((d) => [`Saved ${activeTab.path}`, ...d].slice(0, 30));
    setOutputLog((o) => o + `saved ${activeTab.path}\n`);
  }

  async function createEntry(e: FormEvent) {
    e.preventDefault();
    if (!createKind || !newPath.trim()) return;
    setError("");
    try {
      if (createKind === "folder") {
        await api.mkdir(projectId, newPath.trim().replace(/\\/g, "/"));
      } else {
        await api.writeFile(projectId, newPath.trim().replace(/\\/g, "/"), "");
      }
      setNewPath("");
      setCreateKind(null);
      await loadTree();
      if (createKind === "file") await openFile(newPath.trim().replace(/\\/g, "/"));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Create failed");
    }
  }

  async function runSearch(e: FormEvent) {
    e.preventDefault();
    const res = await api.searchFiles(projectId, search);
    setSearchHits(res.hits);
    setActivity("search");
  }

  async function runTerminal(command: string, approved = false) {
    if (environment === "cloud") {
      setTerminalOut((t) => t + `\n$ ${command}\n[blocked] Cloud environment is not provisioned yet. Use This PC.\n`);
      setPendingApproveCmd(null);
      return;
    }
    setTerminalOut((t) => t + `\n$ ${command}\n`);
    try {
      const res = await api.execute(projectId, command, approved);
      if (res.blocked) {
        setTerminalOut((t) => t + `[blocked] ${res.reason || "requires approval"}\n`);
        if ((res.reason || "").toLowerCase().includes("approval")) setPendingApproveCmd(command);
        return;
      }
      setPendingApproveCmd(null);
      setTerminalOut((t) => t + (res.stdout || "") + (res.stderr || "") + `\n[exit ${res.exit_code}]\n`);
      if (!res.ok) setProblems((p) => [`Command failed (${res.exit_code}): ${command}`, ...p].slice(0, 30));
    } catch (err) {
      setTerminalOut((t) => t + `error: ${err instanceof Error ? err.message : "failed"}\n`);
    }
  }

  async function runIdeAgent(e: FormEvent) {
    e.preventDefault();
    if (!prompt.trim()) return;
    setError("");
    setBusy(true);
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
        });
        setAgentLog((l) => l + res.content + "\n");
      } else {
        const task: AgentTask = await api.createAgentTask({
          project_id: projectId,
          goal: stamped,
          model_id: modelId,
          surface: "ide",
          context: {
            open_files: tabs.map((t) => t.path),
            selection,
            active_file: activePath,
            mode: agentMode,
            environment,
          },
        });
        setAgentLog(
          (l) =>
            l +
            `status=${task.status}\n` +
            JSON.stringify(task.result || {}, null, 2).slice(0, 2500) +
            (task.error ? `\nerror: ${task.error}` : "") +
            "\n"
        );
        if (agentMode === "debug") setDebugLog((d) => d + `\n${task.status}: ${task.goal.slice(0, 120)}\n`);
        if (task.status === "awaiting_approval") {
          const pending = String((task.result as { pending_command?: string })?.pending_command || "");
          if (pending) setPendingApproveCmd(pending);
          setBottomTab("terminal");
        }
        await loadTree();
        if (activePath) await openFile(activePath);
      }
      setPrompt("");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Agent error";
      setError(msg);
      setAgentLog((l) => l + `error: ${msg}\n`);
    } finally {
      setBusy(false);
    }
  }

  function toggleVoice() {
    const SR = (window as unknown as { webkitSpeechRecognition?: new () => SpeechRecognition; SpeechRecognition?: new () => SpeechRecognition })
      .SpeechRecognition ||
      (window as unknown as { webkitSpeechRecognition?: new () => SpeechRecognition }).webkitSpeechRecognition;
    if (!SR) {
      setError("Voice input unavailable in this browser");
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
    rec.onresult = (event: SpeechRecognitionEvent) => {
      let text = "";
      for (let i = event.resultIndex; i < event.results.length; i++) text += event.results[i][0].transcript;
      setPrompt((p) => (p ? `${p} ${text}` : text));
    };
    rec.onend = () => setListening(false);
    rec.onerror = () => setListening(false);
    recognitionRef.current = rec;
    setListening(true);
    rec.start();
  }

  async function loadRepos() {
    try {
      const res = await api.githubRepos();
      setRepos(res.repos);
    } catch (err) {
      setError(err instanceof Error ? err.message : "GitHub repos unavailable");
    }
  }

  function toggleExt(id: string) {
    const next = { ...extEnabled, [id]: !extEnabled[id] };
    setExtEnabled(next);
    saveEnabledExtensions(next);
  }

  return (
    <div className={layoutClass}>
      <div className="kide-menubar">
        <Link to="/dashboard">Kernel</Link>
        <span className="sep" />
        <button onClick={() => setCreateKind("file")}>New File</button>
        <button onClick={() => setCreateKind("folder")}>New Folder</button>
        <button onClick={() => void save()} disabled={!activeTab}>Save</button>
        <button onClick={() => void loadTree()}>Refresh</button>
        <span className="sep" />
        <button className={sidebarOpen ? "active" : ""} onClick={() => setSidebarOpen((v) => !v)}>Sidebar</button>
        <button className={agentOpen ? "active" : ""} onClick={() => setAgentOpen((v) => !v)}>Agent</button>
        <button className={bottomOpen ? "active" : ""} onClick={() => setBottomOpen((v) => !v)}>Panel</button>
        <button className={editorMaximized ? "active" : ""} onClick={() => { setEditorMaximized((v) => !v); setAgentMaximized(false); }}>Max Editor</button>
        <button className={agentMaximized ? "active" : ""} onClick={() => { setAgentMaximized((v) => !v); setEditorMaximized(false); }}>Max Agent</button>
        <div className="kide-env">
          <span className="muted">Env</span>
          <select value={environment} onChange={(e) => setEnvironment(e.target.value as Environment)}>
            <option value="this-pc">This PC</option>
            <option value="cloud">Cloud (unavailable)</option>
          </select>
          <button onClick={toggle}>{theme === "dark" ? "Light" : "Dark"}</button>
          <Link to={`/agent/${projectId}`}>Open Agent</Link>
        </div>
      </div>

      <nav className="kide-activity" aria-label="Activity bar">
        <button className={activity === "files" ? "active" : ""} title="Explorer" onClick={() => { setActivity("files"); setSidebarOpen(true); }}>📁</button>
        <button className={activity === "search" ? "active" : ""} title="Search" onClick={() => { setActivity("search"); setSidebarOpen(true); }}>⌕</button>
        <button className={activity === "git" ? "active" : ""} title="Source Control" onClick={() => { setActivity("git"); setSidebarOpen(true); }}>⎇</button>
        <button className={activity === "repos" ? "active" : ""} title="Repositories" onClick={() => { setActivity("repos"); setSidebarOpen(true); void loadRepos(); }}>⌘</button>
        <button className={activity === "extensions" ? "active" : ""} title="Extensions" onClick={() => { setActivity("extensions"); setSidebarOpen(true); }}>▣</button>
        <div className="spacer" />
        <button className={activity === "settings" ? "active" : ""} title="Settings" onClick={() => { setActivity("settings"); setSidebarOpen(true); }}>⚙</button>
      </nav>

      <aside className={`kide-sidebar ${!sidebarOpen || editorMaximized || agentMaximized ? "hidden" : ""}`}>
        <div className="kide-side-head">
          <span>
            {activity === "files" && "Explorer"}
            {activity === "search" && "Search"}
            {activity === "git" && "Source Control"}
            {activity === "repos" && "Repositories"}
            {activity === "extensions" && "Extensions"}
            {activity === "settings" && "Settings"}
          </span>
          {activity === "files" && (
            <div className="kide-side-actions">
              <button title="New File" onClick={() => setCreateKind("file")}>＋</button>
              <button title="New Folder" onClick={() => setCreateKind("folder")}>📁＋</button>
              <button title="Refresh" onClick={() => void loadTree()}>↻</button>
            </div>
          )}
        </div>

        {createKind && activity === "files" && (
          <form className="kide-inline-form" onSubmit={createEntry}>
            <input
              autoFocus
              placeholder={createKind === "folder" ? "folder/path" : "path/to/file.ts"}
              value={newPath}
              onChange={(e) => setNewPath(e.target.value)}
            />
            <div className="cta-row">
              <button className="primary" type="submit">Create {createKind}</button>
              <button type="button" onClick={() => setCreateKind(null)}>Cancel</button>
            </div>
          </form>
        )}
        {error && <div className="kide-error">{error}</div>}

        <div className="kide-side-body">
          {activity === "files" && (
            <>
              <div className="kide-tree-dir">{project?.name || "Project"}</div>
              {dirs.map((d) => (
                <div key={`d-${d.path}`} className="kide-tree-item" style={{ opacity: 0.85 }}>
                  <span className="ico">📁</span>{d.path}
                </div>
              ))}
              {files.map((f) => (
                <button key={f.path} className={`kide-tree-item ${activePath === f.path ? "active" : ""}`} onClick={() => void openFile(f.path)}>
                  <span className="ico">📄</span>{f.path}
                </button>
              ))}
            </>
          )}

          {activity === "search" && (
            <>
              <form className="kide-inline-form" onSubmit={runSearch}>
                <input placeholder="Search in files" value={search} onChange={(e) => setSearch(e.target.value)} />
                <button className="primary" type="submit">Search</button>
              </form>
              {searchHits.map((h, i) => (
                <button key={`${h.path}-${i}`} className="kide-tree-item" onClick={() => void openFile(h.path)}>
                  <span className="ico">⌕</span>{h.path}:{h.line} {h.snippet}
                </button>
              ))}
            </>
          )}

          {activity === "git" && (
            <div className="kide-card-list">
              <div className="kide-card">
                <h4>Working tree</h4>
                <p className="muted">Dirty tabs are treated as local changes.</p>
                {tabs.filter((t) => t.dirty).length === 0 ? (
                  <p className="muted">No unsaved changes.</p>
                ) : (
                  tabs.filter((t) => t.dirty).map((t) => <div key={t.path}>M {t.path}</div>)
                )}
              </div>
              <div className="kide-card">
                <h4>GitHub</h4>
                <p className="muted">{project?.github_repo || "Not linked to a remote repository"}</p>
                <p className="muted">Branch: {project?.github_branch || project?.default_branch || "main"}</p>
              </div>
            </div>
          )}

          {activity === "repos" && (
            <div className="kide-card-list">
              <div className="kide-card">
                <h4>Connection</h4>
                <p className="muted">{gh ? JSON.stringify(gh) : "Checking…"}</p>
                <div className="cta-row">
                  <button className="primary" onClick={() => void api.githubConnect().then((r) => { window.location.href = r.authorize_url; }).catch((e) => setError(e.message))}>Connect</button>
                  <button onClick={() => void loadRepos()}>Refresh</button>
                </div>
              </div>
              {repos.map((r) => (
                <div className="kide-card" key={r.full_name}>
                  <h4>{r.full_name}</h4>
                  <p className="muted">{r.private ? "private" : "public"} · {r.default_branch}</p>
                  <button onClick={() => void api.githubImport(r.full_name, r.default_branch).then((res) => setOutputLog((o) => o + `imported ${res.imported_files} files → ${res.project_id}\n`)).catch((e) => setError(e.message))}>Import</button>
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
                  <p className="muted">{ext.category}{ext.builtin ? " · builtin" : ""}</p>
                  <button className={extEnabled[ext.id] ? "primary" : ""} onClick={() => toggleExt(ext.id)}>
                    {extEnabled[ext.id] ? "Enabled" : "Enable"}
                  </button>
                </div>
              ))}
              <p className="muted" style={{ padding: "0 0.65rem" }}>Marketplace sync is not connected — local Kernel extension host only.</p>
            </div>
          )}

          {activity === "settings" && (
            <div className="kide-card-list">
              <div className="kide-card">
                <h4>Appearance</h4>
                <button onClick={toggle}>Theme: {theme}</button>
              </div>
              <div className="kide-card">
                <h4>Environment</h4>
                <select value={environment} onChange={(e) => setEnvironment(e.target.value as Environment)}>
                  <option value="this-pc">This PC (local workspace)</option>
                  <option value="cloud">Cloud (not provisioned)</option>
                </select>
                {environment === "cloud" && <p className="kide-error">Cloud runners are a production blocker until provisioned.</p>}
              </div>
              <div className="kide-card">
                <h4>Default model</h4>
                <select value={modelId} onChange={(e) => setModelId(e.target.value)}>
                  {models.map((m) => (
                    <option key={m.id} value={m.id} disabled={!m.configured}>{m.name}{m.configured ? "" : " (unavailable)"}</option>
                  ))}
                </select>
              </div>
              <div className="kide-card">
                <h4>Account</h4>
                <Link to="/settings">Open account settings</Link>
                <br />
                <Link to="/billing">Billing & usage</Link>
              </div>
            </div>
          )}
        </div>
      </aside>

      <section className="kide-center">
        <div className="kide-tabs">
          {tabs.map((t) => (
            <div key={t.path} className={`kide-tab ${activePath === t.path ? "active" : ""}`}>
              <button style={{ border: 0, background: "transparent", padding: 0 }} onClick={() => setActivePath(t.path)}>
                {t.path}{t.dirty ? "*" : ""}
              </button>
              <button className="x" onClick={() => closeTab(t.path)} aria-label={`Close ${t.path}`}>×</button>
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
                const content = v || "";
                setTabs((prev) => prev.map((t) => (t.path === activeTab.path ? { ...t, content, dirty: true } : t)));
              }}
              onMount={(editor) => {
                editor.onDidChangeCursorSelection((sel) => {
                  const model = editor.getModel();
                  if (!model) return;
                  setSelection(model.getValueInRange(sel.selection));
                });
              }}
              options={{
                fontFamily: "IBM Plex Mono, monospace",
                fontSize: 13,
                minimap: { enabled: true },
                automaticLayout: true,
                smoothScrolling: true,
                cursorBlinking: "smooth",
                renderLineHighlight: "line",
                scrollBeyondLastLine: false,
              }}
            />
          ) : (
            <div className="muted" style={{ padding: "1.25rem" }}>
              Open a file from Explorer, or create a new file/folder from the menubar.
            </div>
          )}
        </div>
      </section>

      <aside className={`kide-agent ${!agentOpen || editorMaximized ? "hidden" : ""}`}>
        <div className="kide-side-head">
          <span>IDE Agent</span>
          <div className="kide-side-actions">
            <button title="Maximize" onClick={() => setAgentMaximized((v) => !v)}>{agentMaximized ? "❐" : "▣"}</button>
            <button title="Close" onClick={() => setAgentOpen(false)}>×</button>
          </div>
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
              {models.map((m) => (
                <option key={m.id} value={m.id} disabled={!m.configured}>{m.name}{m.configured ? "" : " (off)"}</option>
              ))}
            </select>
            <button type="button" className={listening ? "primary" : ""} onClick={toggleVoice}>{listening ? "Listening…" : "Voice"}</button>
            <button type="button" onClick={() => setPrompt((p) => p + (selection ? `\n\nSelected:\n${selection}` : ""))}>Add selection</button>
          </div>
          <textarea
            placeholder={
              agentMode === "ask" ? "Ask about the codebase…"
                : agentMode === "plan" ? "Describe what to plan…"
                  : agentMode === "debug" ? "Paste an error or describe the bug…"
                    : "Tell the agent what to build or change…"
            }
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            required
          />
          <button className="primary" disabled={busy} type="submit">{busy ? "Running…" : `Run ${agentMode}`}</button>
        </form>
      </aside>

      <div className={`kide-bottom ${!bottomOpen || editorMaximized || agentMaximized ? "hidden" : ""}`}>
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
          <form
            className="kide-term-input"
            onSubmit={(e) => {
              e.preventDefault();
              const cmd = termCmd;
              setTermCmd("");
              void runTerminal(cmd);
            }}
          >
            <input placeholder="Terminal command…" value={termCmd} onChange={(e) => setTermCmd(e.target.value)} />
            <button className="primary" type="submit">Run</button>
            {pendingApproveCmd && (
              <button type="button" onClick={() => void runTerminal(pendingApproveCmd, true)}>Approve</button>
            )}
          </form>
        )}
      </div>
    </div>
  );
}

// Minimal SpeechRecognition typing for browsers that expose it.
type SpeechRecognition = {
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: SpeechRecognitionEvent) => void) | null;
  onend: (() => void) | null;
  onerror: (() => void) | null;
  start: () => void;
  stop: () => void;
};
type SpeechRecognitionEvent = {
  resultIndex: number;
  results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal?: boolean }>;
};
