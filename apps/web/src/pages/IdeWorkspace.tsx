import Editor from "@monaco-editor/react";
import { FormEvent, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type AgentTask } from "../lib/api";
import { useTheme } from "../lib/theme";

type Tab = { path: string; content: string; dirty?: boolean };

export default function IdeWorkspace() {
  const { projectId = "" } = useParams();
  const { theme } = useTheme();
  const [entries, setEntries] = useState<{ path: string; type: string }[]>([]);
  const [tabs, setTabs] = useState<Tab[]>([]);
  const [activePath, setActivePath] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [searchHits, setSearchHits] = useState<{ path: string; line: number; snippet: string }[]>([]);
  const [terminalOut, setTerminalOut] = useState("Kernel IDE terminal panel\nCommands run through the shared sandbox via the agent.\n");
  const [gitOut, setGitOut] = useState("Source control: local workspace changes are edited here.\nGitHub push/PR requires connected GitHub (Settings → Repos).\n");
  const [diagnostics, setDiagnostics] = useState<string[]>(["No diagnostics yet."]);
  const [modelId, setModelId] = useState("openai:gpt-4o-mini");
  const [models, setModels] = useState<{ id: string; configured: boolean; name: string }[]>([]);
  const [prompt, setPrompt] = useState("");
  const [agentLog, setAgentLog] = useState("IDE agent sidebar uses the shared Kernel agent engine.\n");
  const [selection, setSelection] = useState("");
  const [error, setError] = useState("");
  const [leftWidth] = useState(240);

  const activeTab = useMemo(() => tabs.find((t) => t.path === activePath) || null, [tabs, activePath]);

  async function loadTree() {
    const tree = await api.fileTree(projectId);
    setEntries(tree.entries);
  }

  useEffect(() => {
    void loadTree().catch((e) => setError(e.message));
    void api.models().then((m) => setModels(m.models));
  }, [projectId]);

  async function openFile(path: string) {
    const file = await api.readFile(projectId, path);
    setTabs((prev) => {
      if (prev.some((t) => t.path === path)) return prev;
      return [...prev, { path, content: file.content }];
    });
    setActivePath(path);
  }

  async function save() {
    if (!activeTab) return;
    await api.writeFile(projectId, activeTab.path, activeTab.content);
    setTabs((prev) => prev.map((t) => (t.path === activeTab.path ? { ...t, dirty: false } : t)));
    setDiagnostics((d) => [`Saved ${activeTab.path}`, ...d].slice(0, 20));
    setGitOut((g) => `Modified: ${activeTab.path}\n` + g);
  }

  async function runSearch(e: FormEvent) {
    e.preventDefault();
    const res = await api.searchFiles(projectId, search);
    setSearchHits(res.hits);
  }

  async function runIdeAgent(e: FormEvent) {
    e.preventDefault();
    setError("");
    setAgentLog((l) => l + `\n> ${prompt}\n`);
    try {
      const task: AgentTask = await api.createAgentTask({
        project_id: projectId,
        goal: prompt,
        model_id: modelId,
        surface: "ide",
        context: {
          open_files: tabs.map((t) => t.path),
          selection,
          active_file: activePath,
        },
      });
      setAgentLog((l) => l + `status=${task.status}\n` + JSON.stringify(task.result || {}, null, 2).slice(0, 2000) + "\n");
      if (task.status === "awaiting_approval") {
        setTerminalOut((t) => t + `\n[approval required] ${JSON.stringify(task.result)}\n`);
      }
      await loadTree();
      if (activePath) await openFile(activePath);
      setPrompt("");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Agent error";
      setError(msg);
      setAgentLog((l) => l + `error: ${msg}\n`);
    }
  }

  return (
    <div className="workspace-root ide-layout" style={{ gridTemplateColumns: `${leftWidth}px 1fr 340px` }}>
      <aside className="panel" style={{ gridRow: "1 / span 2" }}>
        <h3>Explorer</h3>
        <div style={{ padding: "0.5rem" }}>
          <Link to={`/agent/${projectId}`}>Open Kernel Agent →</Link>
        </div>
        <form onSubmit={runSearch} style={{ padding: "0.5rem", display: "grid", gap: "0.35rem" }}>
          <input placeholder="Search files" value={search} onChange={(e) => setSearch(e.target.value)} />
        </form>
        {entries.filter((e) => e.type === "file").map((e) => (
          <button key={e.path} className={`file-item ${activePath === e.path ? "active" : ""}`} onClick={() => void openFile(e.path)}>
            {e.path}
          </button>
        ))}
        {searchHits.length > 0 && (
          <>
            <h3>Search results</h3>
            {searchHits.map((h, i) => (
              <button key={`${h.path}-${i}`} className="file-item" onClick={() => void openFile(h.path)}>
                {h.path}:{h.line} {h.snippet}
              </button>
            ))}
          </>
        )}
      </aside>

      <section className="panel" style={{ display: "flex", flexDirection: "column", minHeight: 0 }}>
        <div className="tabs">
          {tabs.map((t) => (
            <button key={t.path} className={`tab ${activePath === t.path ? "active" : ""}`} onClick={() => setActivePath(t.path)}>
              {t.path}{t.dirty ? "*" : ""}
            </button>
          ))}
          <button onClick={() => void save()} disabled={!activeTab}>Save</button>
        </div>
        <div className="editor-wrap">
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
              options={{ fontFamily: "IBM Plex Mono", fontSize: 13, minimap: { enabled: false }, automaticLayout: true }}
            />
          ) : (
            <div className="muted" style={{ padding: "1rem" }}>Open a file from the explorer.</div>
          )}
        </div>
      </section>

      <aside className="panel" style={{ gridRow: "1 / span 2", display: "flex", flexDirection: "column" }}>
        <h3>IDE Agent</h3>
        <form className="composer" onSubmit={runIdeAgent}>
          <select value={modelId} onChange={(e) => setModelId(e.target.value)}>
            {models.map((m) => (
              <option key={m.id} value={m.id} disabled={!m.configured}>
                {m.name}{m.configured ? "" : " (unavailable)"}
              </option>
            ))}
          </select>
          <textarea rows={4} placeholder="Ask the shared agent about this project…" value={prompt} onChange={(e) => setPrompt(e.target.value)} required />
          <button className="primary" type="submit">Run agent</button>
          {error && <div className="error">{error}</div>}
        </form>
        <pre className="side-panel" style={{ flex: 1, overflow: "auto", margin: 0 }}>{agentLog}</pre>
      </aside>

      <div className="panel bottom-panel" style={{ gridColumn: "2 / 3" }}>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: "0.75rem" }}>
          <div>
            <strong>Terminal</strong>
            <pre style={{ whiteSpace: "pre-wrap" }}>{terminalOut}</pre>
          </div>
          <div>
            <strong>Source control</strong>
            <pre style={{ whiteSpace: "pre-wrap" }}>{gitOut}</pre>
          </div>
          <div>
            <strong>Diagnostics</strong>
            <ul>{diagnostics.map((d, i) => <li key={i}>{d}</li>)}</ul>
          </div>
        </div>
      </div>
    </div>
  );
}
