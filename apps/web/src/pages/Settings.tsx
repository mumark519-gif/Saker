import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";

export default function Settings() {
  const { user } = useAuth();
  const [models, setModels] = useState<{ id: string; name: string; provider: string; configured: boolean; roles: string[] }[]>([]);
  const [gh, setGh] = useState<Record<string, unknown> | null>(null);
  const [repos, setRepos] = useState<{ full_name: string; default_branch: string }[]>([]);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    void api.models().then((m) => setModels(m.models));
    void api.githubStatus().then(setGh).catch(() => setGh(null));
  }, []);

  async function connectGithub() {
    setError("");
    try {
      const res = await api.githubConnect();
      window.location.href = res.authorize_url;
    } catch (err) {
      setError(err instanceof Error ? err.message : "GitHub connect unavailable");
    }
  }

  async function loadRepos() {
    setError("");
    try {
      const res = await api.githubRepos();
      setRepos(res.repos);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to list repos");
    }
  }

  async function importRepo(full_name: string, branch: string) {
    setMessage("Importing…");
    try {
      const res = await api.githubImport(full_name, branch);
      setMessage(`Imported ${res.imported_files} files into project ${res.project_id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Import failed");
    }
  }

  return (
    <div className="page">
      <h1>Account & connections</h1>
      <div className="card" style={{ marginBottom: "1rem" }}>
        <h3>Account</h3>
        <p>{user?.email}</p>
        <p className="muted">Plan: {user?.plan} · Verified: {String(user?.email_verified)}</p>
      </div>
      <div className="card" style={{ marginBottom: "1rem" }}>
        <h3>Model settings</h3>
        <p className="muted">Providers are configured via server environment variables. Unconfigured models stay unavailable.</p>
        <ul>
          {models.map((m) => (
            <li key={m.id}>
              {m.name} ({m.provider}) — {m.configured ? "configured" : "not configured"} · roles: {m.roles.join(", ")}
            </li>
          ))}
        </ul>
      </div>
      <div className="card">
        <h3>Repository connections</h3>
        <p className="muted">GitHub tokens never leave the server. OAuth required for live import.</p>
        <p>Status: {gh ? JSON.stringify(gh) : "unknown"}</p>
        <div className="cta-row">
          <button className="primary" onClick={() => void connectGithub()}>Connect GitHub</button>
          <button onClick={() => void loadRepos()}>List repos</button>
        </div>
        {error && <p className="error">{error}</p>}
        {message && <p>{message}</p>}
        <ul>
          {repos.map((r) => (
            <li key={r.full_name}>
              {r.full_name}{" "}
              <button onClick={() => void importRepo(r.full_name, r.default_branch)}>Import</button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
