import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../lib/api";

type Plan = {
  code: string;
  name: string;
  tagline: string;
  price_month_cents: number | null;
  price_year_cents: number | null;
  monthly_credits: number | null;
  highlights: string[];
  recommended?: boolean;
  contact_sales?: boolean;
  per_seat?: boolean;
};

export default function PricingPage() {
  const [plans, setPlans] = useState<Plan[]>([]);
  const [yearly, setYearly] = useState(false);
  const [configured, setConfigured] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    void api.plans()
      .then((r) => {
        setPlans(r.plans as Plan[]);
        setConfigured(r.billing_configured);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load plans"));
  }, []);

  return (
    <div className="page marketing-page">
      <h1>Pricing</h1>
      <p className="lead muted">Plans and credits are loaded from the Kernel billing API — not hard-coded in the UI.</p>
      <div className="cta-row">
        <button type="button" className={!yearly ? "primary" : ""} onClick={() => setYearly(false)}>Monthly</button>
        <button type="button" className={yearly ? "primary" : ""} onClick={() => setYearly(true)}>Yearly</button>
      </div>
      {!configured && <p className="muted">Checkout is fail-closed until a payment provider is configured.</p>}
      {error && <p className="error">{error}</p>}
      <div className="plan-grid">
        {plans.map((p) => {
          const cents = yearly ? p.price_year_cents : p.price_month_cents;
          const price =
            p.contact_sales || cents == null
              ? "Contact sales"
              : cents === 0
                ? "$0"
                : `$${(cents / 100).toFixed(0)}${yearly ? "/yr" : "/mo"}${p.per_seat ? " / seat" : ""}`;
          return (
            <div key={p.code} className={`plan-card ${p.recommended ? "recommended" : ""}`}>
              {p.recommended && <div className="badge">Recommended</div>}
              <h3>{p.name}</h3>
              <p className="muted">{p.tagline}</p>
              <div className="plan-price">{price}</div>
              <p className="muted">
                {p.monthly_credits == null ? "Custom credits" : `${p.monthly_credits.toLocaleString()} credits / month`}
              </p>
              <ul>
                {p.highlights.map((h) => <li key={h}>{h}</li>)}
              </ul>
              {p.contact_sales ? (
                <Link to="/contact"><button type="button">Contact</button></Link>
              ) : (
                <Link to="/signup"><button className="primary" type="button">Start {p.name}</button></Link>
              )}
            </div>
          );
        })}
      </div>
      <h2>FAQ</h2>
      <p><strong>What happens when credits run out?</strong> New model/agent usage is blocked until the period resets or you purchase top-ups (when billing is configured).</p>
      <p><strong>Do credits roll over?</strong> Configurable per plan; default monthly grant does not roll over unused balance.</p>
      <p><strong>Can I cancel?</strong> Yes. Access continues through the paid period; no fabricated refunds.</p>
    </div>
  );
}
