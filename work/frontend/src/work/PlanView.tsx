import { useEffect, useState } from "react";
import { Check } from "lucide-react";
import { BRAND } from "./brand";
import { workApi, type BillingStatus, type PlanInfo } from "./api";

// One Saker plan covers Saker Work and Saker Code. Prices and limits come from the API.
const DESCRIBE: Record<string, { name: string; line: string; code: string }> = {
  free: { name: "No plan", line: "Your trial has ended.", code: "" },
  trial: { name: "Trial", line: "7 days to try everything.", code: "" },
  pro: { name: "Pro", line: "For people who hand Saker real work every week.", code: "60k Saker Code credits ($6 of model use) a month" },
  max: { name: "Max", line: "For heavy daily use across both products.", code: "350k Saker Code credits ($35 of model use) a month" },
  business: { name: "Team", line: "A shared workspace with admin controls.", code: "120k Saker Code credits ($12 of model use) per seat" },
  enterprise: { name: "Enterprise", line: "Custom limits, single sign-on and a dedicated contact.", code: "Custom Saker Code credit pools" },
};
// The trial isn't something you buy, so only paid plans are listed.
const ORDER = ["pro", "max", "business", "enterprise"];

export default function PlanView({ embedded = false }: { embedded?: boolean }) {
  const [status, setStatus] = useState<BillingStatus | null>(null);
  const [plans, setPlans] = useState<Record<string, PlanInfo> | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const returned = window.location.pathname.startsWith("/billing/success");
  const shared = status?.managed_by === "saker";
  const billingHome = `${BRAND.codeUrl}/app/settings/plans`;

  useEffect(() => {
    workApi.billing().then(setStatus).catch(() => undefined);
    workApi.plans().then(setPlans).catch(e => setError(e instanceof Error ? e.message : "Could not load plans."));
  }, []);

  async function upgrade(plan: string) {
    if (shared) { window.location.assign(billingHome); return; }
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
    if (shared) { window.location.assign(billingHome); return; }
    setBusy("portal"); setError(null);
    try { window.location.assign((await workApi.portal()).portal_url); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not open billing."); setBusy(null); }
  }

  const current = status?.plan ?? "free";
  return (
    <div className={embedded ? "fw-plan-embedded" : "fw-page"}>
      <header className="fw-page-head">
        {embedded ? <span className="fw-page-spacer" /> : <h1>Plan</h1>}
        {current !== "free" && current !== "trial" && <button className="fw-btn" disabled={busy !== null} onClick={() => void manage()}>Manage billing</button>}
      </header>
      {returned && <p className="fw-banner" role="status">Thanks. Your plan updates as soon as the payment is confirmed.</p>}
      <p className="fw-lede">{current === "trial" ? <>You're on the <strong>7-day trial</strong>. Pick a plan any time; the trial ends on its own.</>
        : current === "free" ? <><strong>Your trial has ended.</strong> Choose a plan to keep using {BRAND.ai}.</>
        : <>You're on <strong>{DESCRIBE[current]?.name ?? current}</strong>.</>} One plan
        covers {BRAND.ai} and {BRAND.codeName}{shared ? ", billed in one place" : ""}.</p>
      {error && <p className="fw-banner fw-banner-error" role="alert">{error}</p>}
      <div className="fw-plans">
        {plans && ORDER.filter(code => plans[code]).map(code => {
          const plan = plans[code];
          const info = DESCRIBE[code];
          const isCurrent = code === current;
          const team = code === "business";
          return (
            <article key={code} className="fw-plan" data-current={isCurrent || undefined} data-featured={code === "pro" || undefined}>
              <h2>{info.name}</h2>
              <p className="fw-plan-price">
                {code === "enterprise" ? "Custom" : plan.monthly_price === 0 ? "$0" : `$${plan.monthly_price}`}
                {code !== "enterprise" && plan.monthly_price > 0 && <span>{team ? "/seat/month" : "/month"}</span>}
              </p>
              <p>{info.line}</p>
              <ul>
                <li><Check size={14} aria-hidden />{plan.monthly_tasks
                  ? `${plan.monthly_tasks.toLocaleString()} ${BRAND.ai} tasks a month${team ? " per seat" : ""}`
                  : `${BRAND.ai} tasks included`}</li>
                <li><Check size={14} aria-hidden />{info.code}</li>
                {plan.monthly_tasks ? <li><Check size={14} aria-hidden />Tasks that fail verification are free</li> : null}
              </ul>
              {isCurrent ? <span className="fw-plan-current">Current plan</span>
                : code === "enterprise" ? <a className="fw-btn" href={`${BRAND.siteUrl}/contact`}>Contact sales</a>
                : <button className={`fw-btn ${code === "pro" ? "fw-btn-primary" : ""}`} disabled={busy !== null}
                          onClick={() => void upgrade(code)}>{busy === code ? "Opening checkout…" : `Choose ${info.name}`}</button>}
            </article>
          );
        })}
      </div>
    </div>
  );
}
