import { useEffect, useState } from "react";
import { Check } from "lucide-react";
import { BRAND } from "./brand";
import { workApi, type BillingStatus, type PlanInfo } from "./api";

// One Saker plan covers Saker Work and Saker Code, with a 5-hour and a weekly usage limit like Claude's.
// Prices come from the API; usage multiples match Saker Code's plan catalog.
const DESCRIBE: Record<string, { name: string; line: string; usage: string; extras: string[] }> = {
  free: { name: "Free", line: "Try Saker Work and Saker Code.", usage: "Light usage", extras: [] },
  pro: { name: "Pro", line: "For everyday work.", usage: "Base usage, resets every 5 hours",
         extras: ["Gmail, Calendar and Drive", "Scheduled tasks", "Claude, GPT and your own API keys"] },
  max: { name: "Max", line: "For heavy daily use.", usage: "5x the usage of Pro",
         extras: ["Every frontier model, including Claude Opus", "Up to 8 agents at once", "Priority when Saker is busy"] },
  ultra: { name: "Ultra", line: "For people who run Saker all day.", usage: "10x the usage of Pro",
           extras: ["Up to 16 agents at once", "Earliest access to new models", "Priority support"] },
  business: { name: "Team", line: "For teams working together.", usage: "2x the usage of Pro per seat",
              extras: ["Central billing and admin", "Shared projects and scheduled tasks", "Single sign-on"] },
  enterprise: { name: "Enterprise", line: "Custom limits, single sign-on and a dedicated contact.", usage: "Custom usage limits",
                extras: ["Invoices and audit logs", "Your company's own model keys", "An SLA"] },
};
const ORDER = ["pro", "max", "ultra", "business", "enterprise"];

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
        {current !== "free" && <button className="fw-btn" disabled={busy !== null} onClick={() => void manage()}>Manage billing</button>}
      </header>
      {returned && <p className="fw-banner" role="status">Thanks. Your plan updates as soon as the payment is confirmed.</p>}
      <p className="fw-lede">You're on <strong>{DESCRIBE[current]?.name ?? current}</strong>. One plan covers {BRAND.workName} and
        {" "}{BRAND.codeName}{shared ? ", billed in one place" : ""}, with usage that resets every 5 hours and a weekly limit.</p>
      {error && <p className="fw-banner fw-banner-error" role="alert">{error}</p>}
      <div className="fw-plans">
        {plans && ORDER.filter(code => plans[code]).map(code => {
          const plan = plans[code];
          const info = DESCRIBE[code];
          const isCurrent = code === current;
          const team = code === "business";
          if (!info) return null;
          return (
            <article key={code} className="fw-plan" data-current={isCurrent || undefined} data-featured={code === "pro" || undefined}>
              <h2>{info.name}</h2>
              <p className="fw-plan-price">
                {code === "enterprise" ? "Custom" : plan.monthly_price === 0 ? "$0" : `$${plan.monthly_price}`}
                {code !== "enterprise" && plan.monthly_price > 0 && <span>{team ? "/seat/month" : "/month"}</span>}
              </p>
              <p>{info.line}</p>
              <ul>
                <li><Check size={14} aria-hidden /><strong>{info.usage}</strong></li>
                {info.extras.map(item => <li key={item}><Check size={14} aria-hidden />{item}</li>)}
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
