import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type Project } from "../lib/api";

export default function Projects() {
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
    } catch (err) {
      setError(err instanceof Error ? err.message : "Create failed");
    }
  }

  return (
    <div className="page">
      <h1>Projects</h1>
      <form className="form-stack" onSubmit={onCreate} style={{ maxWidth: 420, marginBottom: "1.5rem" }}>
        <input placeholder="New project name" value={name} onChange={(e) => setName(e.target.value)} required />
        <button className="primary" type="submit">Create project</button>
        {error && <div className="error">{error}</div>}
      </form>
      <div className="card-grid" style={{ padding: 0 }}>
        {projects.map((p) => (
          <div className="card" key={p.id}>
            <strong>{p.name}</strong>
            <p className="muted">{p.github_repo || "Local workspace"}</p>
            <div className="cta-row">
              <Link to={`/ide/${p.id}`}><button className="primary">Open IDE</button></Link>
              <Link to={`/agent/${p.id}`}><button>Open Agent</button></Link>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
