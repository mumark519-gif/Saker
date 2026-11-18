import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";

export default function Billing() {
  const [sub, setSub] = useState<Record<string, unknown> | null>(null);
  const [usage, setUsage] = useState<Record<string, unknown> | null>(null);
  const [credits, setCredits] = useState<Record<string, unknown> | null>(null);
  const [history, setHistory] = useState<Record<string, unknown>[]>([]);
  const [plans, setPlans] = useState<Record<string, unknown>[]>([]);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    void api.billingSubscription().then(setSub).catch(() => setSub(null));
    void api.usage().then(setUsage);
    void api.credits().then(setCredits);
    void api.plans().then((r) => setPlans(r.plans));
    void api.billingHistory().then((h) => setHistory(h.events || [])).catch(() => setHistory([]));
  }, []);

  async function checkout(plan: string) {
    setError("");
    setMessage("");
    try {
      const res = await api.checkout(plan);
      const url = typeof res.checkout_url === "string" ? res.checkout_url : "";
      if (url) {
        window.location.assign(url);
        return;
      }
      setMessage(
        typeof res.message === "string"
          ? res.message
          : "Checkout session created but no redirect URL (provider may be misconfigured).",
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Checkout failed");
    }
  }

  return (
    <div className="app-page">
      <h1>Billing</h1>
      <p className="muted">Checkout fails closed until a merchant provider is configured. No simulated payment success.</p>
      <div className="dash-grid">
        <div className="panel">
          <h3>Subscription</h3>
          <p>
            <strong>{String(sub?.plan || "free")}</strong> · {String(sub?.status || "active")}
          </p>
          <p className="muted">Provider: {String(sub?.provider || "none")}</p>
          {sub?.current_period_end ? <p className="muted">Period ends {String(sub.current_period_end)}</p> : null}
        </div>
        <div className="panel">
          <h3>Credits</h3>
          <p style={{ fontSize: "1.5rem", margin: 0 }}>{String(credits?.balance ?? "—")}</p>
          <p className="muted">Monthly grant {String(credits?.monthly_grant ?? "—")}</p>
        </div>
        <div className="panel">
          <h3>Usage</h3>
          <p className="muted">Tokens in {String(usage?.tokens_in ?? 0)}</p>
          <p className="muted">Tokens out {String(usage?.tokens_out ?? 0)}</p>
        </div>
      </div>
      <h2>Plans</h2>
      <div className="plan-grid">
        {plans.map((p) => (
          <div key={String(p.code)} className="plan-card">
            <h3>{String(p.name)}</h3>
            <p className="muted">{String(p.tagline)}</p>
            <button type="button" onClick={() => void checkout(String(p.code))}>
              Checkout {String(p.name)}
            </button>
          </div>
        ))}
      </div>
      <h2>History</h2>
      {history.length === 0 && <p className="muted">No billing events yet.</p>}
      <ul>
        {history.slice(0, 20).map((e) => (
          <li key={String(e.id)}>
            {String(e.kind)} · {String(e.provider)} · {String(e.amount_cents || 0)}¢ · {String(e.created_at || "")}
          </li>
        ))}
      </ul>
      <p className="muted">
        <Link to="/pricing">Public pricing page →</Link>
      </p>
      {error && <p className="error">{error}</p>}
      {message && <p className="banner-ok">{message}</p>}
    </div>
  );
}
