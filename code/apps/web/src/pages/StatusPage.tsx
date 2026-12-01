import { useEffect, useState } from "react";

type Ready = {
  ready: boolean;
  database: { ok: boolean; error: string | null };
  redis: { ok: boolean; error: string | null };
  ai: { any_provider_configured: boolean };
  sandbox: { docker_available?: boolean; status?: string };
  billing_provider: string;
  github_oauth_configured: boolean;
  smtp_configured: boolean;
  node_dap_configured: boolean;
};

export default function StatusPage() {
  const [ready, setReady] = useState<Ready | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    void fetch("/ready", { credentials: "include" })
      .then(async (res) => ({ ok: res.ok, data: await res.json() as Ready }))
      .then(({ ok, data }) => {
        if (!ok) throw new Error("Readiness endpoint failed");
        setReady(data);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Status unavailable"));
  }, []);

  return (
    <div className="page marketing-page">
      <h1>System status</h1>
      {error && <p className="error">{error}</p>}
      {!ready && !error && <p className="muted">Checking services…</p>}
      {ready && (
        <>
          <div className={`banner-${ready.ready ? "ok" : "warn"}`}>
            {ready.ready ? "Core services ready" : "Core services degraded"}
          </div>
          <div className="plan-grid">
            <div className="plan-card"><h3>Database</h3><span className="status-pill">{ready.database.ok ? "ready" : "degraded"}</span></div>
            <div className="plan-card"><h3>Redis / worker queue</h3><span className="status-pill">{ready.redis.ok ? "ready" : "degraded"}</span></div>
            <div className="plan-card"><h3>AI providers</h3><span className="status-pill">{ready.ai.any_provider_configured ? "configured" : "none"}</span></div>
            <div className="plan-card"><h3>Sandbox</h3><span className="status-pill">{ready.sandbox.docker_available ? "ready" : "unavailable"}</span></div>
            <div className="plan-card"><h3>Billing</h3><span className="status-pill">{ready.billing_provider === "none" ? "not configured" : ready.billing_provider}</span></div>
            <div className="plan-card"><h3>GitHub OAuth</h3><span className="status-pill">{ready.github_oauth_configured ? "configured" : "not configured"}</span></div>
            <div className="plan-card"><h3>Email</h3><span className="status-pill">{ready.smtp_configured ? "configured" : "not configured"}</span></div>
            <div className="plan-card"><h3>Node debugger</h3><span className="status-pill">{ready.node_dap_configured ? "configured" : "not configured"}</span></div>
          </div>
        </>
      )}
    </div>
  );
}
