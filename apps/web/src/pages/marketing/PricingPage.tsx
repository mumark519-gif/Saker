import { Fragment, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../lib/api";

type Plan = {
  code: string;
  name: string;
  tagline: string;
  audience?: string;
  price_month_cents: number | null;
  price_year_cents: number | null;
  monthly_credits: number | null;
  highlights: string[];
  recommended?: boolean;
  contact_sales?: boolean;
  per_seat?: boolean;
};

type MatrixRow = { group: string; feature: string; free: string; pro: string; max: string; ultra?: string; team: string; enterprise: string };
type Faq = { q: string; a: string };

export default function PricingPage() {
  const [tab, setTab] = useState<"individual" | "business">("individual");
  const [yearly, setYearly] = useState(false);
  const [individuals, setIndividuals] = useState<Plan[]>([]);
  const [business, setBusiness] = useState<Plan[]>([]);
  const [matrix, setMatrix] = useState<MatrixRow[]>([]);
  const [faq, setFaq] = useState<Faq[]>([]);
  const [notes, setNotes] = useState<string[]>([]);
  const [configured, setConfigured] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    void api.plans()
      .then((r) => {
        setIndividuals((r.individuals as Plan[]) || (r.plans as Plan[]).filter((p) => p.audience !== "business"));
        setBusiness((r.business as Plan[]) || (r.plans as Plan[]).filter((p) => p.audience === "business"));
        setMatrix((r.matrix as MatrixRow[]) || []);
        setFaq((r.faq as Faq[]) || []);
        setNotes((r.notes as string[]) || []);
        setConfigured(r.billing_configured);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load plans"));
  }, []);

  const plans = tab === "individual" ? individuals : business;
  const groups = useMemo(() => [...new Set(matrix.map((m) => m.group))], [matrix]);

  function priceLabel(p: Plan) {
    const cents = yearly ? p.price_year_cents : p.price_month_cents;
    if (p.contact_sales || cents == null) return "Contact sales";
    if (cents === 0) return "$0";
    return `$${(cents / 100).toFixed(0)}${yearly ? "/yr" : "/mo"}${p.per_seat ? " / seat" : ""}`;
  }

  return (
    <div className="page marketing-page pricing-page">
      <h1>Pricing</h1>
      <p className="lead muted">
        Individual plans for solo developers. Business plans for teams and enterprises.
        Every price and feature cell is served from Falcon Build’s billing catalog — not hard-coded marketing fiction.
      </p>

      <div className="cta-row">
        <button type="button" className={tab === "individual" ? "primary" : ""} onClick={() => setTab("individual")}>Individual</button>
        <button type="button" className={tab === "business" ? "primary" : ""} onClick={() => setTab("business")}>Business</button>
        <span className="sep" />
        <button type="button" className={!yearly ? "primary" : ""} onClick={() => setYearly(false)}>Monthly</button>
        <button type="button" className={yearly ? "primary" : ""} onClick={() => setYearly(true)}>Yearly</button>
      </div>

      {!configured && (
        <p className="banner-warn">Checkout is fail-closed until a payment provider is configured for Falcon Build. You can still review plans and create a free account.</p>
      )}
      {error && <p className="error">{error}</p>}

      <div className="plan-grid">
        {plans.map((p) => (
          <div key={p.code} className={`plan-card ${p.recommended ? "recommended" : ""}`}>
            {p.recommended && <div className="badge">Recommended</div>}
            <h3>{p.name}</h3>
            <p className="muted">{p.tagline}</p>
            <div className="plan-price">{priceLabel(p)}</div>
            <p className="muted">
              {p.monthly_credits == null ? "Custom credits" : `${p.monthly_credits.toLocaleString()} credits / month`}
            </p>
            <ul>{p.highlights.map((h) => <li key={h}>{h}</li>)}</ul>
            {p.contact_sales ? (
              <Link to="/contact"><button type="button">Contact sales</button></Link>
            ) : (
              <Link to="/signup"><button className="primary" type="button">Start {p.name}</button></Link>
            )}
          </div>
        ))}
      </div>

      <h2>Compare features</h2>
      <div className="matrix-wrap">
        <table className="feature-matrix">
          <thead>
            <tr>
              <th>Feature</th>
              <th>Free</th>
              <th>Pro</th>
              <th>Max</th>
              <th>Ultra</th>
              <th>Team</th>
              <th>Enterprise</th>
            </tr>
          </thead>
          <tbody>
            {groups.map((g) => (
              <Fragment key={`g-${g}`}>
                <tr className="matrix-group"><td colSpan={7}>{g}</td></tr>
                {matrix.filter((m) => m.group === g).map((m) => (
                  <tr key={`${g}-${m.feature}`}>
                    <td>{m.feature}</td>
                    <td>{m.free}</td>
                    <td>{m.pro}</td>
                    <td>{m.max}</td>
                    <td>{m.ultra ?? "—"}</td>
                    <td>{m.team}</td>
                    <td>{m.enterprise}</td>
                  </tr>
                ))}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>

      <h2>Pricing FAQ</h2>
      <div className="faq-list">
        {faq.map((item) => (
          <details key={item.q}>
            <summary>{item.q}</summary>
            <p>{item.a}</p>
          </details>
        ))}
      </div>

      {notes.length > 0 && (
        <ul className="muted notes-list">
          {notes.map((n) => <li key={n}>{n}</li>)}
        </ul>
      )}
    </div>
  );
}
