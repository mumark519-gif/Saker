import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type AgentTask, type Project } from "../../lib/api";
import { EmptyState } from "../../components/ui/EmptyState";

/** Optional resume hub — not the default /app entry (chat is). */
export default function AppDashboard() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [tasks, setTasks] = useState<AgentTask[]>([]);
  const [chats, setChats] = useState<{ id: string; title: string; snippet: string }[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    void Promise.all([api.projects(), api.agentTasks(), api.conversations()])
      .then(([p, t, conv]) => {
        setProjects(p);
        setTasks(t.slice(0, 8));
        setChats(conv.conversations.slice(0, 6));
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
  }, []);

  const recent = projects[0];

  return (
    <div className="app-page continue-home">
      <header className="continue-hero">
        <h1>Home</h1>
        <p className="muted">Resume a project or chat. Daily work starts from Chats.</p>
        <div className="cta-row">
          <Link to="/app/chat">
            <button className="primary" type="button">
              New chat
            </button>
          </Link>
          {recent ? (
            <Link to={`/app/agents/${recent.id}`}>
              <button type="button">Agents · {recent.name}</button>
            </Link>
          ) : (
            <Link to="/app/projects">
              <button type="button">Create project</button>
            </Link>
          )}
        </div>
      </header>
      {error ? <p className="error">{error}</p> : null}

      <section className="continue-grid">
        <div className="continue-card">
          <div className="continue-card-head">
            <h3>Projects</h3>
            <Link to="/app/projects">All</Link>
          </div>
          {projects.length === 0 && <EmptyState title="No projects" body="Create a project to open Falcon Build IDE." />}
          {projects.slice(0, 5).map((p) => (
            <Link key={p.id} to={`/app/agents/${p.id}`} className="continue-row">
              <strong>{p.name}</strong>
              <span className="muted">{p.github_repo || "Local workspace"}</span>
            </Link>
          ))}
        </div>

        <div className="continue-card">
          <div className="continue-card-head">
            <h3>Chats</h3>
            <Link to="/app/chat">New</Link>
          </div>
          {chats.length === 0 && <EmptyState title="No chats" body="Start from New chat." />}
          {chats.map((c) => (
            <Link key={c.id} to={`/app/chat?c=${c.id}`} className="continue-row">
              <strong>{c.title || "Untitled"}</strong>
              <span className="muted">{c.snippet}</span>
            </Link>
          ))}
        </div>

        <div className="continue-card">
          <div className="continue-card-head">
            <h3>Background agents</h3>
            <Link to="/app/agents">Open</Link>
          </div>
          {tasks.length === 0 && <EmptyState title="No tasks" body="Queue from chat in Agent mode." />}
          {tasks.map((t) => (
            <Link key={t.id} to={`/app/agents/${t.project_id}`} className="continue-row">
              <strong>{t.goal.slice(0, 72)}</strong>
              <span className="status-pill">{t.status}</span>
            </Link>
          ))}
        </div>
      </section>
    </div>
  );
}
