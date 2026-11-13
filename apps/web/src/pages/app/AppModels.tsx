import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { EmptyState } from "../../components/ui/EmptyState";

export default function AppModels() {
  const [models, setModels] = useState<{ id: string; name: string; provider: string; configured: boolean; roles: string[] }[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    void api.models()
      .then((r) => setModels(r.models))
      .catch((e) => setError(e instanceof Error ? e.message : "Failed"));
  }, []);

  return (
    <div className="app-page">
      <h1>Models</h1>
      <p className="muted">Availability reflects real backend configuration — never pretended as connected.</p>
      {error && <p className="error">{error}</p>}
      <div className="plan-grid">
        {models.length === 0 && <EmptyState title="No models returned" />}
        {models.map((m) => (
          <div key={m.id} className="plan-card">
            <h3>{m.name}</h3>
            <p className="muted">{m.provider} · {m.id}</p>
            <span className="status-pill">{m.configured ? "configured" : "unavailable"}</span>
            <p className="muted">Roles: {(m.roles || []).join(", ") || "—"}</p>
          </div>
        ))}
      </div>
    </div>
  );
}
