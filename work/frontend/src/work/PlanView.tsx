import { useEffect, useState } from "react";
import { BRAND } from "./brand";
import { workApi, type BillingStatus, type PlanInfo } from "./api";

// What each plan means in Saker Work. Prices and limits come from the API.
const DESCRIBE: Record<string, { name: string; line: string }> = {
  free: { name: "Free", line: "Explore Saker. Running tasks needs a paid plan." },
  pro: { name: "Pro", line: `Work and Cowork with ${BRAND.ai}, routines, files and proof receipts.` },
  max: { name: "Max", line: "Everything in Pro with five times the monthly task capacity." },
  business: { name: "Business", line: "Shared workspace for teams, with admin controls." },
  enterprise: { name: "Enterprise", line: "Custom limits, security review and a dedicated contact." },
};
const ORDER = ["free", "pro", "max", "business", "enterprise"];

export default function PlanView({ embedded = false }: { embedded?: boolean }) {
  const [status, setStatus] = useState<BillingStatus | null>(null);
  const [plans, setPlans] = useState<Record<string, PlanInfo> | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const returned = window.location.pathname.startsWith("/billing/success");

  useEffect(() => {
    workApi.billing().then(setStatus).catch(() => undefined);
    workApi.plans().then(setPlans).catch(e => setError(e instanceof Error ? e.message : "Could not load plans."));
  }, []);

  async function upgrade(plan: string) {
    setBusy(plan); setError(null);
    try { window.location.assign((await workApi.checkout(plan)).checkout_url); }
    catch (e) {
      const message = e instanceof Error ? e.message : "";
      setError(/not configured/i.test(message)
        ? "Online payment isn't set up on this server yet. Contact the workspace administrator to upgrade."
        : message || "Could not start checkout.");
      setBusy(null);
    }
  }
  async function manage() {
    setBusy("portal"); setError(null);
    try { window.location.assign((await workApi.portal()).portal_url); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not open billing."); setBusy(null); }
  }

  const current = status?.plan ?? "free";
  return (
    <div className={embedded ? "fw-plan-embedded" : "fw-page"}>
      <header className="fw-page-head">
        {embedded ? <span className="fw-page-spacer" /> : <h1>Plan</h1>}
        {current !== "free" && <button className="fw-btn" disabled={busy !== null} onClick={() => void manage()}>Manage billing</button>}
      </header>
      {returned && <p className="fw-banner" role="status">Thanks. Your plan updates as soon as the payment is confirmed.</p>}
      <p className="fw-lede">You're on <strong>{DESCRIBE[current]?.name ?? current}</strong>.
        The same account works in {BRAND.workName} and {BRAND.codeName}.</p>
      {error && <p className="fw-banner fw-banner-error" role="alert">{error}</p>}
      <div className="fw-plans">
        {plans && ORDER.filter(code => plans[code]).map(code => {
          const plan = plans[code];
          const info = DESCRIBE[code];
          const isCurrent = code === current;
          return (
            <article key={code} className="fw-plan" data-current={isCurrent || undefined} data-featured={code === "pro" || undefined}>
              <h2>{info.name}</h2>
              <p className="fw-plan-price">
                {code === "enterprise" ? "Custom" : plan.monthly_price === 0 ? "$0" : `$${plan.monthly_price}`}
                {code !== "enterprise" && plan.monthly_price > 0 && <span>/month</span>}
              </p>
              <p>{info.line}</p>
              <ul>
                {plan.monthly_tasks ? <>
                  <li>{plan.monthly_tasks.toLocaleString()} verified tasks a month</li>
                  <li>Tasks that fail verification are free</li>
                </> : <li>Browse and set up; upgrade to run tasks</li>}
                <li>{plan.members === 1 ? "1 person" : `Up to ${plan.members.toLocaleString()} people`}</li>
              </ul>
              {isCurrent ? <span className="fw-plan-current">Current plan</span>
                : code === "free" ? null
                : code === "enterprise" ? <a className="fw-btn" href={`${BRAND.siteUrl}/contact`}>Contact sales</a>
                : <button className={`fw-btn ${code === "pro" ? "fw-btn-primary" : ""}`} disabled={busy !== null}
                          onClick={() => void upgrade(code)}>{busy === code ? "Opening checkout…" : `Upgrade to ${info.name}`}</button>}
            </article>
          );
        })}
      </div>
    </div>
  );
}
