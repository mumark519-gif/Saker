import { useEffect, useState } from "react";
import { api } from "../lib/api";

export default function Billing() {
  const [sub, setSub] = useState<Record<string, unknown> | null>(null);
  const [usage, setUsage] = useState<Record<string, unknown> | null>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    void api.subscription().then(setSub);
    void api.usage().then(setUsage);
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
    <div className="page">
      <h1>Subscription & usage</h1>
      <div className="card-grid" style={{ padding: 0 }}>
        <div className="card">
          <h3>Current plan</h3>
          <pre style={{ whiteSpace: "pre-wrap" }}>{JSON.stringify(sub, null, 2)}</pre>
        </div>
        <div className="card">
          <h3>Usage</h3>
          <pre style={{ whiteSpace: "pre-wrap" }}>{JSON.stringify(usage, null, 2)}</pre>
        </div>
      </div>
      <h2>Upgrade</h2>
      <p className="muted">Payment processing is provider-independent. Checkout fails closed until a billing provider is configured. Production never simulates successful payments.</p>
      <div className="cta-row">
        <button onClick={() => void checkout("pro")}>Pro</button>
        <button onClick={() => void checkout("max")}>Max</button>
        <button onClick={() => void checkout("enterprise")}>Enterprise</button>
      </div>
      {error && <p className="error">{error}</p>}
      {message && <pre>{message}</pre>}
    </div>
  );
}
