import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type AgentTask } from "../../lib/api";

export default function ArtifactsPage() {
  const [tasks, setTasks] = useState<AgentTask[]>([]);
  const [error, setError] = useState("");
  const [files, setFiles] = useState<Record<string, string[]>>({});

  useEffect(() => {
    void api.agentTasks()
      .then(async (list) => {
        setTasks(list.slice(0, 40));
        const map: Record<string, string[]> = {};
        await Promise.all(list.slice(0, 12).map(async (t) => {
          try {
            const a = await api.taskArtifacts(t.id);
            map[t.id] = a.files || [];
          } catch {
            map[t.id] = [];
          }
        }));
        setFiles(map);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Failed"));
  }, []);

  return (
    <div className="app-page">
      <header className="app-page-head">
        <div>
          <p className="eyebrow">Artifacts</p>
          <h1>Task outputs</h1>
          <p className="muted">Summaries and files produced by cloud agent tasks — not the usage ledger.</p>
        </div>
        <Link to="/app/settings/usage"><button type="button">Usage</button></Link>
      </header>
      {error && <p className="error">{error}</p>}
      <div className="model-grid">
        {tasks.length === 0 && <p className="muted">No agent tasks yet. Queue one from Agents or IDE.</p>}
        {tasks.map((t) => (
          <div key={t.id} className="model-card">
            <div className="model-card-top">
              <span className="status-pill">{t.status}</span>
              <span className="status-pill">{t.surface}</span>
            </div>
            <h3>{t.goal.slice(0, 80)}</h3>
            <p className="muted">{t.model_id}</p>
            <p className="muted micro">{(files[t.id] || []).join(", ") || "No artifact files yet"}</p>
            <Link to={`/app/agents/${t.project_id}`}><button type="button">Open in Agents</button></Link>
          </div>
        ))}
      </div>
    </div>
  );
}
