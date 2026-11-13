import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type AgentTask, type Project } from "../../lib/api";
import { EmptyState } from "../../components/ui/EmptyState";

export default function AppDashboard() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [tasks, setTasks] = useState<AgentTask[]>([]);
  const [credits, setCredits] = useState<{ balance: number; monthly_grant: number; plan: string } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    void Promise.all([
      api.projects(),
      api.agentTasks(),
      api.credits(),
    ])
      .then(([p, t, c]) => {
        setProjects(p);
        setTasks(t.slice(0, 8));
        setCredits(c);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
  }, []);

  return (
    <div className="app-page">
      <header className="app-page-head">
        <div>
          <h1>Welcome back</h1>
          <p className="muted">Recent projects, agent jobs, and credit balance from live APIs.</p>
        </div>
        <div className="cta-row">
          <Link to="/app/projects"><button className="primary" type="button">Create project</button></Link>
          <Link to="/app/agents"><button type="button">New agent task</button></Link>
          <Link to="/app/chat"><button type="button">Open chat</button></Link>
        </div>
      </header>
      {error && <p className="error">{error}</p>}
      <section className="dash-grid">
        <div className="panel">
          <h3>Credits</h3>
          {credits ? (
            <>
              <div className="stat">{credits.balance.toLocaleString()}</div>
              <p className="muted">Plan {credits.plan} · grant {credits.monthly_grant.toLocaleString()}/mo</p>
              <Link to="/app/usage">Usage details →</Link>
            </>
          ) : (
            <EmptyState title="Loading credits…" />
          )}
        </div>
        <div className="panel">
          <h3>Projects</h3>
          {projects.length === 0 && <EmptyState title="No projects yet" body="Create a project to open the IDE." />}
          {projects.slice(0, 6).map((p) => (
            <div key={p.id} className="list-row">
              <div>
                <strong>{p.name}</strong>
                <div className="muted">{p.description || "No description"}</div>
              </div>
              <Link to={`/app/ide/${p.id}`}><button type="button">Open IDE</button></Link>
            </div>
          ))}
        </div>
        <div className="panel">
          <h3>Recent agent jobs</h3>
          {tasks.length === 0 && <EmptyState title="No agent tasks" body="Queue a cloud agent task to see progress here." />}
          {tasks.map((t) => (
            <div key={t.id} className="list-row">
              <div>
                <div>{t.goal.slice(0, 80)}</div>
                <span className="status-pill">{t.status}</span>
              </div>
              <Link to="/app/agents"><button type="button">View</button></Link>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
