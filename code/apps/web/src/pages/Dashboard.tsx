import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type Project } from "../lib/api";
import { useAuth } from "../lib/auth";
import { planLabel } from "../brand";

export default function Dashboard() {
  const { user } = useAuth();
  const [projects, setProjects] = useState<Project[]>([]);
  const [usage, setUsage] = useState<Record<string, unknown> | null>(null);
  const [sandbox, setSandbox] = useState<Record<string, unknown> | null>(null);

  useEffect(() => {
    void api.projects().then(setProjects).catch(() => setProjects([]));
    void api.usage().then(setUsage).catch(() => setUsage(null));
    void api.sandbox().then(setSandbox).catch(() => setSandbox(null));
  }, []);

  return (
    <div className="page">
      <h1>Welcome, {user?.name || user?.email}</h1>
      <p className="muted">Choose Saker Code Agent for autonomous tasks, or Saker Code IDE for editor-first work. Same engine underneath.</p>
      <div className="card-grid" style={{ padding: 0, marginTop: "1.5rem" }}>
        <div className="card">
          <h3>Saker Code Agent</h3>
          <p className="muted">Delegate coding tasks with plans, tools, approvals, and verified results.</p>
          <Link to="/agent"><button className="primary">Open Agent</button></Link>
        </div>
        <div className="card">
          <h3>Saker Code IDE</h3>
          <p className="muted">A full editor with a terminal, Git and Saker built in.</p>
          <Link to="/projects"><button className="primary">Open projects</button></Link>
        </div>
        <div className="card">
          <h3>Plan: {planLabel(user?.plan, user?.trial_active)}</h3>
          <p className="muted">
            Tokens used: {String(usage?.tokens_in ?? "—")} in / {String(usage?.tokens_out ?? "—")} out
          </p>
          <Link to="/billing"><button>Billing & usage</button></Link>
        </div>
        <div className="card">
          <h3>Sandbox</h3>
          <p className="muted">{String(sandbox?.message || "Checking…")}</p>
          {sandbox?.production_blocker ? <p className="error">Production blocker: Docker sandbox unavailable</p> : null}
        </div>
      </div>
      <h2 style={{ marginTop: "2rem" }}>Recent projects</h2>
      {projects.length === 0 ? (
        <p className="muted">No projects yet. Create one to start.</p>
      ) : (
        <div className="card-grid" style={{ padding: 0 }}>
          {projects.slice(0, 6).map((p) => (
            <div className="card" key={p.id}>
              <strong>{p.name}</strong>
              <p className="muted">{p.description || "No description"}</p>
              <div className="cta-row">
                <Link to={`/ide/${p.id}`}><button className="primary">IDE</button></Link>
                <Link to={`/agent/${p.id}`}><button>Agent</button></Link>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
