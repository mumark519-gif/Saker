import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";

export default function Billing() {
  const [sub, setSub] = useState<Record<string, unknown> | null>(null);
  const [usage, setUsage] = useState<Record<string, unknown> | null>(null);
  const [credits, setCredits] = useState<Record<string, unknown> | null>(null);
  const [plans, setPlans] = useState<Record<string, unknown>[]>([]);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    void api.subscription().then(setSub);
    void api.usage().then(setUsage);
    void api.credits().then(setCredits);
    void api.plans().then((r) => setPlans(r.plans));
  }, []);

  async function checkout(plan: string) {
    setError("");
    setMessage("");
    try {
      const res = await api.checkout(plan);
      setMessage(JSON.stringify(res));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Checkout failed");
    }
  }

  return (
    <div className="app-page">
      <h1>Billing</h1>
      <p className="muted">Checkout fails closed until a merchant provider is configured. No simulated payment success.</p>
      <div className="dash-grid">
        <div className="panel"><h3>Subscription</h3><pre>{JSON.stringify(sub, null, 2)}</pre></div>
        <div className="panel"><h3>Credits</h3><pre>{JSON.stringify(credits, null, 2)}</pre></div>
        <div className="panel"><h3>Usage</h3><pre>{JSON.stringify(usage, null, 2)}</pre></div>
      </div>
      <h2>Plans</h2>
      <div className="plan-grid">
        {plans.map((p) => (
          <div key={String(p.code)} className="plan-card">
            <h3>{String(p.name)}</h3>
            <p className="muted">{String(p.tagline)}</p>
            <button type="button" onClick={() => void checkout(String(p.code))}>Checkout {String(p.name)}</button>
          </div>
        ))}
      </div>
      <p className="muted"><Link to="/pricing">Public pricing page →</Link></p>
      {error && <p className="error">{error}</p>}
      {message && <pre>{message}</pre>}
    </div>
  );
}
