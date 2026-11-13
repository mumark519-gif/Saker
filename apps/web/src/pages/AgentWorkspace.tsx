import { FormEvent, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, type AgentTask, type Project } from "../lib/api";

type FileChange = { path: string; diff: string; tool?: string; ok?: boolean };

export default function AgentWorkspace() {
  const { projectId } = useParams();
  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedProject, setSelectedProject] = useState(projectId || "");
  const [tasks, setTasks] = useState<AgentTask[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [events, setEvents] = useState<{ kind: string; payload: Record<string, unknown>; created_at: string }[]>([]);
  const [goal, setGoal] = useState("");
  const [modelId, setModelId] = useState("openai:gpt-4o-mini");
  const [models, setModels] = useState<{ id: string; name: string; configured: boolean }[]>([]);
  const [mode, setMode] = useState<"ask" | "plan" | "agent" | "debug">("agent");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [checkpoints, setCheckpoints] = useState<{ task_id: string; files?: string[] }[]>([]);

  const active = useMemo(() => tasks.find((t) => t.id === activeId) || null, [tasks, activeId]);
  const fileChanges = ((active?.result?.file_changes as FileChange[] | undefined) || []);

  async function refreshTasks(pid: string) {
    const list = await api.agentTasks(pid, "agent");
    setTasks(list);
    if (!activeId && list[0]) setActiveId(list[0].id);
  }

  useEffect(() => {
    void api.projects().then((p) => {
      setProjects(p);
      if (!selectedProject && p[0]) setSelectedProject(p[0].id);
    });
    void api.models().then((m) => setModels(m.models));
  }, []);

  useEffect(() => {
    if (!selectedProject) return;
    void refreshTasks(selectedProject).catch((e) => setError(e.message));
    void api.checkpoints(selectedProject).then((r) => setCheckpoints(r.checkpoints)).catch(() => setCheckpoints([]));
  }, [selectedProject]);

  useEffect(() => {
    if (!activeId) return;
    void api.agentEvents(activeId).then(setEvents).catch(() => setEvents([]));
  }, [activeId, tasks]);

  async function onRun(e: FormEvent) {
    e.preventDefault();
    if (!selectedProject) return;
    setBusy(true);
    setError("");
    try {
      const prefixed =
        mode === "ask" ? `ASK MODE (read-only).\n${goal}`
          : mode === "plan" ? `PLAN MODE only. Do not edit files.\n${goal}`
            : mode === "debug" ? `DEBUG MODE. Diagnose and fix with tools.\n${goal}`
              : goal;
      const task = await api.createAgentTask({
        project_id: selectedProject,
        goal: prefixed,
        model_id: modelId,
        surface: "agent",
        context: { mode },
      });
      setGoal("");
      await refreshTasks(selectedProject);
      setActiveId(task.id);
      const cps = await api.checkpoints(selectedProject);
      setCheckpoints(cps.checkpoints);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Task failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="workspace-root agent-layout">
      <aside className="panel">
        <h3>Kernel Agent</h3>
        <div style={{ padding: "0.75rem" }}>
          <label className="muted">Project</label>
          <select value={selectedProject} onChange={(e) => setSelectedProject(e.target.value)}>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
          {selectedProject && <p style={{ marginTop: "0.75rem" }}><Link to={`/ide/${selectedProject}`}>Open same project in IDE →</Link></p>}
        </div>
        <h3>Task history</h3>
        {tasks.map((t) => (
          <button key={t.id} className={`task-item ${activeId === t.id ? "active" : ""}`} onClick={() => setActiveId(t.id)}>
            <div>{t.goal.slice(0, 70)}</div>
            <span className="status-pill">{t.status}</span>
          </button>
        ))}
        <h3>Checkpoints</h3>
        <div style={{ padding: "0.5rem 0.75rem" }}>
          {checkpoints.slice(0, 6).map((c) => (
            <div key={c.task_id} style={{ marginBottom: "0.5rem" }}>
              <div className="muted">{c.task_id.slice(0, 8)} · {(c.files || []).length} files</div>
              <button onClick={() => void api.restoreCheckpoint(selectedProject, c.task_id).then(() => setError("")).catch((e) => setError(e.message))}>Restore</button>
            </div>
          ))}
        </div>
      </aside>

      <main className="panel" style={{ borderRight: "1px solid var(--line)" }}>
        <h3>Autonomous coding task</h3>
        <form className="composer" onSubmit={onRun}>
          <div className="cta-row">
            {(["ask", "plan", "agent", "debug"] as const).map((m) => (
              <button key={m} type="button" className={mode === m ? "primary" : ""} onClick={() => setMode(m)}>{m}</button>
            ))}
          </div>
          <select value={modelId} onChange={(e) => setModelId(e.target.value)}>
            {models.map((m) => <option key={m.id} value={m.id} disabled={!m.configured}>{m.name}{m.configured ? "" : " (not configured)"}</option>)}
          </select>
          <textarea rows={6} placeholder="Delegate a substantial coding objective…" value={goal} onChange={(e) => setGoal(e.target.value)} required />
          <button className="primary" disabled={busy || !selectedProject} type="submit">{busy ? "Running shared agent…" : "Run Kernel Agent"}</button>
          {error && <div className="error">{error}</div>}
        </form>

        {active && (
          <div style={{ padding: "0.75rem" }}>
            <h3 style={{ border: 0, padding: 0 }}>Active task</h3>
            <p><span className="status-pill">{active.status}</span> · {active.model_id}</p>
            <p className="muted">{active.goal}</p>
            {active.plan && <pre style={{ whiteSpace: "pre-wrap" }}>{JSON.stringify(active.plan, null, 2)}</pre>}
            {active.error && <p className="error">{active.error}</p>}
            {active.status === "awaiting_approval" && (
              <div className="cta-row">
                <button className="primary" onClick={() => void api.approveTask(active.id, true).then((t) => refreshTasks(selectedProject).then(() => setActiveId(t.id)))}>Approve command</button>
                <button onClick={() => void api.approveTask(active.id, false, "rejected").then(() => refreshTasks(selectedProject))}>Reject</button>
              </div>
            )}
            <h4>File changes</h4>
            {fileChanges.length === 0 && <p className="muted">No file diffs yet.</p>}
            {fileChanges.map((c, i) => (
              <div key={`${c.path}-${i}`} className="card" style={{ marginBottom: "0.5rem" }}>
                <strong>{c.path}</strong>
                <pre style={{ whiteSpace: "pre-wrap", fontSize: "0.75rem" }}>{c.diff}</pre>
              </div>
            ))}
            <div className="cta-row">
              <button onClick={() => void api.cancelTask(active.id).then(() => refreshTasks(selectedProject))}>Cancel</button>
              <Link to={`/ide/${selectedProject}`}><button>Review in IDE</button></Link>
            </div>
          </div>
        )}
      </main>

      <aside className="panel side-panel">
        <h3>Tool timeline</h3>
        <div className="event-log">
          {events.length === 0 && <div className="muted">No events yet.</div>}
          {events.map((ev, i) => (
            <div className="event" key={`${ev.created_at}-${i}`}>
              <strong>{ev.kind}</strong>
              <div>{JSON.stringify(ev.payload).slice(0, 700)}</div>
            </div>
          ))}
        </div>
      </aside>
    </div>
  );
}
