import { useEffect, useState } from "react";
import { BRAND } from "../brand";

type Ready = {
  ready: boolean;
  database: { ok: boolean };
  redis: { ok: boolean };
  ai: { any_provider_configured: boolean };
  sandbox: { cloud?: boolean; docker_available?: boolean; status?: string };
};

type State = "operational" | "degraded" | "checking";

// Public status: what customers rely on, in their words. Internal setup details
// (billing, email, debugger configuration) belong in operator dashboards, not here.
export default function StatusPage() {
  const [ready, setReady] = useState<Ready | null>(null);
  const [failed, setFailed] = useState(false);
  const [checkedAt, setCheckedAt] = useState<Date | null>(null);

  useEffect(() => {
    void fetch("/ready", { credentials: "include" })
      .then((res) => res.json() as Promise<Ready>)
      .then((data) => { setReady(data); setCheckedAt(new Date()); })
      .catch(() => { setFailed(true); setCheckedAt(new Date()); });
  }, []);

  const state = (ok: boolean | undefined): State => (failed ? "degraded" : ready ? (ok ? "operational" : "degraded") : "checking");
  const services: { name: string; detail: string; state: State }[] = [
    { name: `${BRAND.name} app`, detail: "Sign-in, projects and settings", state: state(ready?.database.ok) },
    { name: "Background agents", detail: "Agent queue and cloud workers", state: state(ready?.redis.ok) },
    { name: "AI models", detail: "Chat, planning and agent steps", state: state(ready?.ai.any_provider_configured) },
    { name: "Test sandboxes", detail: "Isolated test runs for agent changes", state: state(ready?.sandbox.cloud || (ready?.sandbox.docker_available ?? ready?.sandbox.status === "ready")) },
  ];
  const allOk = services.every((s) => s.state === "operational");
  const checking = services.some((s) => s.state === "checking");

  return (
    <div className="mk-page">
      <section className="mk-pricing-head">
        <h1>System status</h1>
        <p className={`mk-status-banner ${checking ? "" : allOk ? "is-ok" : "is-warn"}`}>
          <span className="mk-status-dot" aria-hidden />
          {checking ? "Checking services…" : allOk ? "All systems operational" : "Some services are degraded"}
        </p>
      </section>
      <section className="mk-section mk-section-narrow mk-pricing-section">
        <div className="mk-status-list">
          {services.map((s) => (
            <div key={s.name} className="mk-status-row">
              <div><strong>{s.name}</strong><span>{s.detail}</span></div>
              <span className={`mk-status-pill is-${s.state}`}>{s.state === "operational" ? "Operational" : s.state === "degraded" ? "Degraded" : "Checking"}</span>
            </div>
          ))}
        </div>
        {checkedAt && <p className="mk-pricing-note">Last checked {checkedAt.toLocaleTimeString()}. Report a problem at <a href={`mailto:${BRAND.supportEmail}`}>{BRAND.supportEmail}</a>.</p>}
      </section>
    </div>
  );
}
