import { useEffect, useState } from "react";
import { api } from "../../lib/api";

export default function AppUsage() {
  const [credits, setCredits] = useState<Record<string, unknown> | null>(null);
  const [usage, setUsage] = useState<Record<string, unknown> | null>(null);
  const [tx, setTx] = useState<Record<string, unknown>[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    void Promise.all([api.credits(), api.usage(), api.creditTransactions()])
      .then(([c, u, t]) => {
        setCredits(c);
        setUsage(u);
        setTx(t.transactions || []);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Failed"));
  }, []);

  return (
    <div className="app-page">
      <h1>Usage & credits</h1>
      {error && <p className="error">{error}</p>}
      <div className="dash-grid">
        <div className="panel">
          <h3>Wallet</h3>
          <pre>{JSON.stringify(credits, null, 2)}</pre>
        </div>
        <div className="panel">
          <h3>Token usage</h3>
          <pre>{JSON.stringify(usage, null, 2)}</pre>
        </div>
      </div>
      <div className="panel" style={{ marginTop: "1rem" }}>
        <h3>Credit ledger</h3>
        {tx.length === 0 && <p className="muted">No transactions yet.</p>}
        {tx.map((row) => (
          <div key={String(row.id)} className="list-row">
            <div>
              <strong>{String(row.kind)}</strong>
              <div className="muted">{String(row.created_at)}</div>
            </div>
            <div>{Number(row.amount).toLocaleString()} → {Number(row.balance_after).toLocaleString()}</div>
          </div>
        ))}
      </div>
    </div>
  );
}
