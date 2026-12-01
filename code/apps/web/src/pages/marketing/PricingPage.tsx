import { Fragment, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Check, Minus } from "lucide-react";
import { BRAND } from "../../brand";
import { Faq, FinalCta } from "./parts";
import { api } from "../../lib/api";

// Saker Work plans live in Saker Work's own billing catalog. The site reads them
// from the Work API when VITE_SAKER_WORK_API_URL is set; otherwise it shows this
// mirror of app/enterprise/commercial.py PLANS in the Work repository.
type WorkPlan = { monthly_price: number; monthly_requests: number; members: number; monthly_tasks?: number };
const WORK_PLANS_FALLBACK: Record<string, WorkPlan> = {
  free: { monthly_price: 0, monthly_requests: 100, members: 1, monthly_tasks: 0 },
  pro: { monthly_price: 20, monthly_requests: 5000, members: 5, monthly_tasks: 100 },
  max: { monthly_price: 100, monthly_requests: 25000, members: 1, monthly_tasks: 600 },
  business: { monthly_price: 99, monthly_requests: 50000, members: 50, monthly_tasks: 1000 },
  enterprise: { monthly_price: 0, monthly_requests: 1000000, members: 1000, monthly_tasks: 10000 },
};
const WORK_FAQ: [string, string][] = [
  ["What counts as a verified task?", "A task that finished with evidence for every step and passed an independent check. Tasks that fail verification, fail or are cancelled don't count."],
  ["What does a single task cost at most?", "Every task has a hard cap on time, model calls and compute (about $3), so one task can't run away with your plan."],
  ["Can I run tasks on the Free plan?", "Free lets you set up your workspace, connect Google and explore. Upgrade to Pro to run tasks."],
  ["Is one account enough for both products?", "Yes. The same Saker account signs you in to Saker Work and Saker Code."],
  ["Can I cancel any time?", "Yes. Cancelling stops the next renewal, and you keep access until the period ends."],
];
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
    <div className="mk-page mk-pricing">
      <section className="mk-pricing-head">
        <h1>Pricing that counts proven work.</h1>
        <p className="mk-lead">One {BRAND.ai} account for both products. Start free and upgrade when {BRAND.ai} is doing real work for you.</p>
        <div className="mk-seg" role="tablist" aria-label="Product">
          <button type="button" role="tab" aria-selected={product === "work"} onClick={() => setParams({ product: "work" })}>{BRAND.workName}</button>
          <button type="button" role="tab" aria-selected={product === "code"} onClick={() => setParams({})}>{BRAND.name}</button>
        </div>
      </section>

      {product === "work" ? (
        <>
          <section className="mk-section mk-pricing-section">
            <div className="mk-plans mk-plans-5">
              {WORK_ORDER.filter((code) => workPlans[code]).map((code) => {
                const plan = workPlans[code];
                const copy = WORK_COPY[code];
                const tasks = plan.monthly_tasks ?? 0;
                return (
                  <article key={code} className={`mk-plan ${code === "pro" ? "is-featured" : ""}`}>
                    {code === "pro" && <span className="mk-plan-badge">Most popular</span>}
                    <h2>{copy.name}</h2>
                    <p className="mk-plan-line">{copy.line}</p>
                    <p className="mk-plan-price">
                      {code === "enterprise" ? "Custom" : `$${plan.monthly_price}`}
                      {code !== "enterprise" && plan.monthly_price > 0 && <span>/month</span>}
                    </p>
                    <p className="mk-plan-allow">{tasks ? `${tasks.toLocaleString()} verified tasks a month` : "Explore and set up"}</p>
                    {code === "enterprise" ? (
                      <Link to="/contact" className="mk-btn mk-btn-secondary">Contact sales</Link>
                    ) : (
                      <a href={`${BRAND.workUrl}/#/plan`} className={`mk-btn ${code === "pro" ? "mk-btn-primary" : "mk-btn-secondary"}`}>
                        {code === "free" ? "Create free account" : `Choose ${copy.name}`}</a>
                    )}
                    <ul className="mk-plan-list">
                      {tasks > 0 && <li><Check size={15} />Tasks that fail verification are free</li>}
                      {copy.points.map((h) => <li key={h}><Check size={15} />{h}</li>)}
                      <li><Check size={15} />{plan.members === 1 ? "1 person" : `Up to ${plan.members.toLocaleString()} people`}</li>
                    </ul>
                  </article>
                );
              })}
            </div>
            <p className="mk-pricing-note">Prices in US dollars, excluding tax. Every task has a hard compute cap of about $3.</p>
          </section>
          <section className="mk-section mk-section-narrow">
            <div className="mk-section-head"><h2>Questions about pricing</h2></div>
            <Faq items={WORK_FAQ} />
          </section>
        </>
      ) : (
        <>
          <section className="mk-section mk-pricing-section">
            <div className="mk-pricing-toggles">
              <div className="mk-seg mk-seg-small" role="tablist" aria-label="Plan type">
                <button type="button" role="tab" aria-selected={tab === "individual"} onClick={() => setTab("individual")}>Individual</button>
                <button type="button" role="tab" aria-selected={tab === "business"} onClick={() => setTab("business")}>Business</button>
              </div>
              <div className="mk-seg mk-seg-small" role="tablist" aria-label="Billing period">
                <button type="button" role="tab" aria-selected={!yearly} onClick={() => setYearly(false)}>Monthly</button>
                <button type="button" role="tab" aria-selected={yearly} onClick={() => setYearly(true)}>Yearly</button>
              </div>
            </div>
            {error && <p className="error">{error}</p>}
            <div className={`mk-plans ${plans.length > 2 ? "mk-plans-4" : "mk-plans-2"}`}>
              {plans.map((p) => (
                <article key={p.code} className={`mk-plan ${p.recommended ? "is-featured" : ""}`}>
                  {p.recommended && <span className="mk-plan-badge">Recommended</span>}
                  <h2>{p.name}</h2>
                  <p className="mk-plan-line">{p.tagline}</p>
                  <p className="mk-plan-price">{(() => { const [amount, ...rest] = priceLabel(p).split("/"); return <>{amount}{rest.length > 0 && <span>/{rest.join(" / ").replace(/^mo\b/, "month").replace(/^yr\b/, "year")}</span>}</>; })()}</p>
                  <p className="mk-plan-allow">{p.monthly_credits == null ? "Custom credits" : `${p.monthly_credits.toLocaleString()} credits a month`}</p>
                  {p.contact_sales ? (
                    <Link to="/contact" className="mk-btn mk-btn-secondary">Contact sales</Link>
                  ) : (
                    <Link to="/signup" className={`mk-btn ${p.recommended ? "mk-btn-primary" : "mk-btn-secondary"}`}>Start {p.name}</Link>
                  )}
                  <ul className="mk-plan-list">{p.highlights.map((h) => <li key={h}><Check size={15} />{h}</li>)}</ul>
                </article>
              ))}
            </div>
            {notes.length > 0 && <p className="mk-pricing-note">{notes.join(" ")}</p>}
          </section>

          <section className="mk-section">
            <div className="mk-section-head"><h2>Compare plans</h2></div>
            <div className="mk-compare-wrap">
              <table className="mk-compare mk-matrix">
                <thead>
                  <tr>
                    <th scope="col"><span className="mk-sr">Feature</span></th>
                    {["Free", "Pro", "Max", "Ultra", "Team", "Enterprise"].map((h) => <th key={h} scope="col">{h}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {groups.map((g) => (
                    <Fragment key={`g-${g}`}>
                      <tr className="mk-matrix-group"><th colSpan={7} scope="colgroup">{g}</th></tr>
                      {matrix.filter((m) => m.group === g).map((m) => (
                        <tr key={`${g}-${m.feature}`}>
                          <th scope="row">{m.feature}</th>
                          {[m.free, m.pro, m.max, m.ultra ?? "—", m.team, m.enterprise].map((v, i) => <td key={i}><MatrixCell value={v} /></td>)}
                        </tr>
                      ))}
                    </Fragment>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="mk-section mk-section-narrow">
            <div className="mk-section-head"><h2>Questions about pricing</h2></div>
            <Faq items={faq.map((f) => [f.q, f.a] as [string, string])} />
          </section>
        </>
      )}
      <FinalCta />
    </div>
  );
}

function MatrixCell({ value }: { value: string }) {
  if (value === "Yes") return <span className="mk-yes"><Check size={16} strokeWidth={2.6} /><span className="mk-sr">Yes</span></span>;
  if (value === "—" || value === "-") return <span className="mk-no"><Minus size={16} /><span className="mk-sr">No</span></span>;
  return <span className="mk-partial">{value.replace(/\*$/, "")}</span>;
}
