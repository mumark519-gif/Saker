import { Fragment, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { BRAND } from "../../brand";
import { api } from "../../lib/api";

// Saker Work plans live in Saker Work's own billing catalog. The site reads them
// from the Work API when VITE_SAKER_WORK_API_URL is set; otherwise it shows this
// mirror of app/enterprise/commercial.py PLANS in the Work repository.
type WorkPlan = { monthly_price: number; monthly_requests: number; members: number };
const WORK_PLANS_FALLBACK: Record<string, WorkPlan> = {
  free: { monthly_price: 0, monthly_requests: 100, members: 1 },
  pro: { monthly_price: 20, monthly_requests: 5000, members: 5 },
  max: { monthly_price: 100, monthly_requests: 25000, members: 1 },
  business: { monthly_price: 99, monthly_requests: 50000, members: 50 },
  enterprise: { monthly_price: 0, monthly_requests: 1000000, members: 1000 },
};
const WORK_COPY: Record<string, { name: string; line: string; points: string[] }> = {
  free: { name: "Free", line: "Create your account and explore Saker.", points: ["Browse the app and examples", "Upgrade any time to run tasks"] },
  pro: { name: "Pro", line: "For people who hand Saker real work every week.", points: ["Work and Cowork modes", "Proof receipt on every finished task", "Routines on a schedule", "Project files"] },
  max: { name: "Max", line: "For heavy daily use.", points: ["Everything in Pro", "Five times the monthly capacity"] },
  business: { name: "Business", line: "For teams working in one shared workspace.", points: ["Up to 50 people", "Admin controls and audit log", "Shared routines and proof"] },
  enterprise: { name: "Enterprise", line: "For organizations with custom needs.", points: ["Custom limits", "Security review", "Dedicated contact"] },
};
const WORK_ORDER = ["free", "pro", "max", "business", "enterprise"];
const workApiUrl = ((import.meta as { env?: Record<string, string | undefined> }).env ?? {}).VITE_SAKER_WORK_API_URL;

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
  const [params, setParams] = useSearchParams();
  const product = params.get("product") === "work" ? "work" : "code";
  const [workPlans, setWorkPlans] = useState<Record<string, WorkPlan>>(WORK_PLANS_FALLBACK);
  useEffect(() => {
    if (!workApiUrl) return;
    fetch(`${workApiUrl.replace(/\/$/, "")}/commercial/plans`)
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then((d: { plans?: Record<string, WorkPlan> }) => { if (d.plans) setWorkPlans(d.plans); })
      .catch(() => undefined);
  }, []);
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
        Two products, one {BRAND.ai} account. {BRAND.workName} does everyday tasks with proof.
        {" "}{BRAND.name} builds and fixes software with proof.
      </p>
      <div className="product-tabs" role="tablist" aria-label="Product">
        <button type="button" role="tab" aria-selected={product === "work"} onClick={() => setParams({ product: "work" })}>{BRAND.workName}</button>
        <button type="button" role="tab" aria-selected={product === "code"} onClick={() => setParams({})}>{BRAND.name}</button>
      </div>

      {product === "work" ? (
        <div className="plan-grid">
          {WORK_ORDER.filter((code) => workPlans[code]).map((code) => {
            const plan = workPlans[code];
            const copy = WORK_COPY[code];
            return (
              <div key={code} className={`plan-card ${code === "pro" ? "recommended" : ""}`}>
                {code === "pro" && <div className="badge">Most popular</div>}
                <h3>{copy.name}</h3>
                <p className="muted">{copy.line}</p>
                <div className="plan-price">
                  {code === "enterprise" ? "Custom" : plan.monthly_price === 0 ? "$0" : `$${plan.monthly_price}/mo`}
                </div>
                <p className="muted">{plan.monthly_requests.toLocaleString()} requests / month</p>
                <ul>{copy.points.map((h) => <li key={h}>{h}</li>)}</ul>
                {code === "enterprise" ? (
                  <Link to="/contact"><button type="button">Contact sales</button></Link>
                ) : (
                  <a href={`${BRAND.workUrl}/#/plan`}><button className={code === "pro" ? "primary" : ""} type="button">
                    {code === "free" ? "Create free account" : `Choose ${copy.name}`}</button></a>
                )}
              </div>
            );
          })}
        </div>
      ) : (<>

      <div className="cta-row">
        <button type="button" className={tab === "individual" ? "primary" : ""} onClick={() => setTab("individual")}>Individual</button>
        <button type="button" className={tab === "business" ? "primary" : ""} onClick={() => setTab("business")}>Business</button>
        <span className="sep" />
        <button type="button" className={!yearly ? "primary" : ""} onClick={() => setYearly(false)}>Monthly</button>
        <button type="button" className={yearly ? "primary" : ""} onClick={() => setYearly(true)}>Yearly</button>
      </div>

      {!configured && (
        <p className="banner-warn">Checkout is fail-closed until a payment provider is configured for Saker Code. You can still review plans and create a free account.</p>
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
              <Link to="/signup"><button className={p.recommended ? "primary" : ""} type="button">Start {p.name}</button></Link>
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

      </>)}

      {product === "code" && notes.length > 0 && (
        <ul className="muted notes-list">
          {notes.map((n) => <li key={n}>{n}</li>)}
        </ul>
      )}
    </div>
  );
}
