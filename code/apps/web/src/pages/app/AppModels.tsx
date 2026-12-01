import { useEffect, useMemo, useState } from "react";
import { api } from "../../lib/api";
import { EmptyState } from "../../components/ui/EmptyState";

type Model = {
  id: string;
  name: string;
  provider: string;
  configured: boolean;
  roles: string[];
  popular?: boolean;
  tier?: string;
  capabilities?: string[];
};

export default function AppModels() {
  const [models, setModels] = useState<Model[]>([]);
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  const [provider, setProvider] = useState("all");

  useEffect(() => {
    void api.models()
      .then((r) => setModels(r.models as Model[]))
      .catch((e) => setError(e instanceof Error ? e.message : "Failed"));
  }, []);

  const providers = useMemo(() => ["all", ...new Set(models.map((m) => m.provider))], [models]);
  const filtered = models.filter((m) => {
    if (provider !== "all" && m.provider !== provider) return false;
    const s = q.trim().toLowerCase();
    if (!s) return true;
    return m.name.toLowerCase().includes(s) || m.id.toLowerCase().includes(s);
  });

  return (
    <div className="app-page">
      <header className="app-page-head">
        <div>
          <p className="eyebrow">Models</p>
          <h1>Frontier catalogue</h1>
          <p className="muted">Availability is live from the server. Unconfigured providers stay unavailable — never pretended live.</p>
        </div>
      </header>

      <div className="models-toolbar">
        <input placeholder="Search models…" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="k-tabs">
          {providers.map((p) => (
            <button key={p} type="button" className={provider === p ? "active" : ""} onClick={() => setProvider(p)}>{p}</button>
          ))}
        </div>
      </div>

      {error && <p className="error">{error}</p>}
      <div className="model-grid">
        {filtered.length === 0 && <EmptyState title="No models match" />}
        {filtered.map((m) => (
          <div key={m.id} className={`model-card ${m.popular ? "featured" : ""}`}>
            <div className="model-card-top">
              {m.popular && <span className="badge">Popular</span>}
              {m.tier && <span className="status-pill">{m.tier}</span>}
              <span className={`status-pill ${m.configured ? "ok" : ""}`}>{m.configured ? "configured" : "unavailable"}</span>
            </div>
            <h3>{m.name}</h3>
            <p className="muted">{m.provider}</p>
            <p className="micro muted">{m.id}</p>
            <p className="muted">Roles: {(m.roles || []).join(", ") || "—"}</p>
            {!m.configured && <p className="banner-warn micro">Add your own {m.provider} key in Settings to use this model.</p>}
          </div>
        ))}
      </div>
    </div>
  );
}
