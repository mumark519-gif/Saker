import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type Project } from "../lib/api";
import { EmptyState } from "../components/ui/EmptyState";
import { useToast } from "../lib/toast";
import { isDesktopShell } from "../lib/desktop";

export default function Projects() {
  const { push: toast } = useToast();
  const desktop = isDesktopShell();
  const [projects, setProjects] = useState<Project[]>([]);
  const [name, setName] = useState("");
  const [error, setError] = useState("");

  async function load() {
    setProjects(await api.projects());
  }

  useEffect(() => {
    void load().catch((e) => setError(e.message));
  }, []);

  async function onCreate(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await api.createProject({ name });
      setName("");
      await load();
      toast({ title: "Project created", tone: "success" });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Create failed";
      setError(msg);
      toast({ title: "Create failed", body: msg, tone: "error" });
    }
  }

  return (
    <div className="app-page">
      <header className="app-page-head">
        <div>
          <p className="eyebrow">Workspace</p>
          <h1>Projects</h1>
          <p className="muted">
            Web is Agents. Kernel IDE lives in the desktop app — open a project for cloud agents here
            {desktop ? ", or the full IDE in this shell." : "."}
          </p>
        </div>
      </header>

      <form className="panel-card form-stack projects-create" onSubmit={onCreate}>
        <h3>New project</h3>
        <input placeholder="Project name" value={name} onChange={(e) => setName(e.target.value)} required />
        <button className="primary" type="submit">
          Create
        </button>
        {error ? <div className="error">{error}</div> : null}
      </form>

      {projects.length === 0 ? (
        <EmptyState title="No projects yet" body="Create a project to queue cloud agents." />
      ) : (
        <div className="projects-list">
          {projects.map((p) => (
            <div className="projects-row" key={p.id}>
              <div className="projects-row-main">
                <strong>{p.name}</strong>
                <span className="muted">{p.github_repo || p.description || "Local workspace"}</span>
              </div>
              <div className="cta-row">
                <Link to={`/app/agents/${p.id}`}>
                  <button className="primary" type="button">
                    Agents
                  </button>
                </Link>
                {desktop ? (
                  <Link to={`/app/ide/${p.id}`}>
                    <button type="button">Open IDE</button>
                  </Link>
                ) : (
                  <Link to="/download">
                    <button type="button">IDE on desktop</button>
                  </Link>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
