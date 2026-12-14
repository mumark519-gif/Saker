import { useOnReturn } from "../lib/onReturn";
import { useEffect, useRef, useState } from "react";
import { Check } from "lucide-react";
import { BRAND } from "./brand";
import { workApi, type BillingStatus, type PlanInfo } from "./api";
import { useConfirm } from "./useConfirm";

// One Saker plan covers Saker Work and Saker Code. Cards show what each plan lets you do, like Claude's plans page;
// prices come from the API. Choosing a plan stays in Saker Work: the payment form opens and comes straight back.
const DESCRIBE: Record<string, { name: string; line: string; benefits: string[] }> = {
  free: { name: "Free", line: "Chat with Saker.",
          benefits: ["Chat on the web and on your phone", "Writing, analysis, planning and coding help", "Web search with sources",
                     "Understands the files and images you share"] },
  pro: { name: "Pro", line: "Saker does the work for you.",
         benefits: ["Everything in Free", "Its own computer and browser, live, and you can take over",
                    "Real documents, spreadsheets, decks and websites", "Coding agents that edit, test and open pull requests",
                    "Gmail, Calendar and Drive, with your approval", "Scheduled tasks and Saker Care"] },
  max: { name: "Max", line: "For people who rely on Saker every day.",
         benefits: ["Everything in Pro", "5x more usage than Pro", "Claude Fable, Claude Opus, GPT-6.2 Astra and every frontier model",
                    "Up to 8 tasks working at once", "Priority access when demand is high"] },
  ultra: { name: "Ultra", line: "For people who run their work on Saker.",
           benefits: ["Everything in Max", "10x more usage than Pro", "Up to 16 tasks working at once",
                      "First access to new models and features", "Priority support"] },
  business: { name: "Team", line: "For teams working together.",
              benefits: ["Everything in Pro for every person", "More usage for every seat", "Shared projects, skills and schedules",
                         "Central billing, admin and audit log", "Single sign-on"] },
  enterprise: { name: "Enterprise", line: "For organizations with their own rules.",
                benefits: ["Custom usage and spend controls", "Your company's own model keys", "Provisioning, audit logs and invoices",
                           "Dedicated support and an SLA"] },
};
const ORDER = ["free", "pro", "max", "ultra", "business", "enterprise"];
const RANK: Record<string, number> = { free: 0, pro: 1, business: 2, max: 3, ultra: 4, enterprise: 5 };

import { inStoreApp, STORE_APP_PLAN_NOTE } from "../lib/storeApp";

export default function PlanView({ embedded = false }: { embedded?: boolean }) {
  const [status, setStatus] = useState<BillingStatus | null>(null);
  const [plans, setPlans] = useState<Record<string, PlanInfo> | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  useOnReturn(() => { setBusy(null); void load(); });
  const [error, setError] = useState<string | null>(null);
  const [yearly, setYearly] = useState(false);
  const { confirm, element: confirmDialog } = useConfirm();
  const paid = new URLSearchParams(window.location.hash.split("?")[1] ?? "").get("paid")
    || (window.location.pathname.startsWith("/billing/success") ? "yes" : null);
  const extraPaid = new URLSearchParams(window.location.hash.split("?")[1] ?? "").get("extra");
  const [notice, setNotice] = useState<string | null>(
    extraPaid ? `Thanks. $${extraPaid} of extra usage is being added to your account.`
      : paid ? "Thanks. Your plan is being activated; this takes a few seconds." : null);

  const load = () => workApi.billing().then(setStatus).catch(() => undefined);
  useEffect(() => {
    void load();
    workApi.plans().then(setPlans).catch(e => setError(e instanceof Error ? e.message : "Couldn't load plans."));
  }, []);
  // Just paid: check until the new plan shows, then say so.
  useEffect(() => {
    if (!paid) return;
    let tries = 0;
    const t = window.setInterval(async () => {
      tries += 1;
      const s = await workApi.billing().catch(() => null);
      if (s) setStatus(s);
      if (s && s.plan !== "free") { setNotice(`You're on ${DESCRIBE[s.plan]?.name ?? s.plan}. Enjoy.`); window.clearInterval(t); }
      if (tries > 20) window.clearInterval(t);
    }, 2000);
    return () => window.clearInterval(t);
  }, [paid]);

  const current = status?.plan ?? "free";
  // Arrived from the pricing page with a plan picked: go straight to paying for it.
  const buy = new URLSearchParams(window.location.hash.split("?")[1] ?? "").get("buy");
  const started = useRef(false);
  useEffect(() => {
    if (!buy || !status || !plans || started.current || !DESCRIBE[buy] || buy === "free" || buy === "enterprise") return;
    started.current = true;
    if (new URLSearchParams(window.location.hash.split("?")[1] ?? "").get("interval") === "year") setYearly(true);
    if (status.plan !== buy) void choose(buy, new URLSearchParams(window.location.hash.split("?")[1] ?? "").get("interval") === "year");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [buy, status, plans]);
  async function choose(plan: string, year = yearly) {
    const name = DESCRIBE[plan]?.name ?? plan;
    if (current !== "free" && !(await confirm(`Switch to ${name}?`, {
      body: "Your plan changes right away. The difference is prorated on your next bill.",
      confirmLabel: `Switch to ${name}`,
    }))) return;
    setBusy(plan); setError(null);
    try {
      const r = await workApi.checkout(plan, year ? "year" : "month");
      if ("switched" in r && r.switched) {
        setNotice(`Switching you to ${name}. It shows here in a few seconds.`);
        window.setTimeout(() => void load(), 4000);
        setBusy(null);
        return;
      }
      window.location.assign((r as { checkout_url: string }).checkout_url);
    } catch (e) {
      const message = e instanceof Error ? e.message : "";
      setError(/not (configured|available)/i.test(message) ? "Payments aren't switched on yet. Please try again later." : message || "Checkout didn't open. Try again.");
      setBusy(null);
    }
  }
  async function buyExtra(usd: number) {
    setBusy(`extra-${usd}`); setError(null);
    try { window.location.assign((await workApi.buyExtraUsage(usd)).checkout_url); }
    catch (e) { setError(e instanceof Error ? e.message : "Checkout didn't open. Try again."); setBusy(null); }
  }
  async function manage() {
    setBusy("portal"); setError(null);
    try { window.location.assign((await workApi.portal()).portal_url); }
    catch (e) { setError(e instanceof Error ? e.message : "Couldn't open billing."); setBusy(null); }
  }

  function price(code: string, plan: PlanInfo) {
    if (code === "enterprise") return { amount: "Custom", unit: "" };
    if (!plan.monthly_price) return { amount: "$0", unit: "" };
    const seat = code === "business" ? "/seat" : "";
    return yearly
      ? { amount: `$${Math.round((plan.monthly_price * 10) / 12)}`, unit: `${seat}/month, billed yearly` }
      : { amount: `$${plan.monthly_price}`, unit: `${seat}/month` };
  }

  if (inStoreApp()) {
    return (
      <div className={embedded ? "fw-plan-embedded" : "fw-page"}>
        <p className="fw-lede">You're on <strong>{DESCRIBE[current]?.name ?? current}</strong>. One plan covers {BRAND.workName} and {BRAND.codeName}.</p>
        <p className="fw-plan-fine">{STORE_APP_PLAN_NOTE}</p>
      </div>
    );
  }

  return (
    <div className={embedded ? "fw-plan-embedded" : "fw-page"}>
      <header className="fw-page-head">
        {embedded ? <span className="fw-page-spacer" /> : <h1>Plans</h1>}
        {current !== "free" && <button className="fw-btn" disabled={busy !== null} onClick={() => void manage()}>Card and invoices</button>}
      </header>
      {notice && <p className="fw-banner" role="status">{notice}</p>}
      <p className="fw-lede">You're on <strong>{DESCRIBE[current]?.name ?? current}</strong>. One plan covers {BRAND.workName} and {BRAND.codeName}.</p>
      <div className="fw-cycle" role="radiogroup" aria-label="Billing">
        <button type="button" role="radio" aria-checked={!yearly} onClick={() => setYearly(false)}>Monthly</button>
        <button type="button" role="radio" aria-checked={yearly} onClick={() => setYearly(true)}>Yearly <span>2 months free</span></button>
      </div>
      {error && <p className="fw-banner fw-banner-error" role="alert">{error}</p>}
      <div className="fw-plans">
        {plans && ORDER.filter(code => plans[code] && DESCRIBE[code]).map(code => {
          const plan = plans[code];
          const info = DESCRIBE[code];
          const isCurrent = code === current;
          const { amount, unit } = price(code, plan);
          const lower = (RANK[code] ?? 0) < (RANK[current] ?? 0);
          return (
            <article key={code} className="fw-plan" data-current={isCurrent || undefined} data-featured={code === "pro" || undefined}>
              {code === "pro" && <span className="fw-plan-badge">Most popular</span>}
              <h2>{info.name}</h2>
              <p className="fw-plan-line">{info.line}</p>
              <p className="fw-plan-price">{amount}{unit && <span>{unit}</span>}</p>
              {isCurrent ? <span className="fw-plan-current">Current plan</span>
                : code === "free" ? <span className="fw-plan-current fw-plan-muted">{current === "free" ? "Current plan" : "Included"}</span>
                : code === "enterprise" ? <a className="fw-btn" href={`${BRAND.siteUrl}/contact`}>Contact sales</a>
                : <button className={`fw-btn ${code === "pro" && !lower ? "fw-btn-primary" : ""}`} disabled={busy !== null}
                          onClick={() => void choose(code)}>
                    {busy === code ? "Opening…" : current === "free" ? `Get ${info.name}` : `Switch to ${info.name}`}
                  </button>}
              <ul>
                {info.benefits.map(item => <li key={item}><Check size={14} aria-hidden />{item}</li>)}
              </ul>
            </article>
          );
        })}
      </div>
      {current !== "free" && (
        <section className="fw-extra" aria-labelledby="fw-extra-h">
          <div>
            <h2 id="fw-extra-h">Extra usage</h2>
            <p>Keep working when you reach your 5-hour or weekly limit. Extra usage is only spent after a limit is reached, and it doesn't expire.</p>
          </div>
          <div className="fw-extra-packs">
            {[10, 25, 50, 100].map(usd => (
              <button key={usd} className="fw-btn" disabled={busy !== null} onClick={() => void buyExtra(usd)}>
                {busy === `extra-${usd}` ? "Opening…" : `Add $${usd}`}
              </button>
            ))}
          </div>
        </section>
      )}
      {confirmDialog}
      <p className="fw-plan-fine">Prices exclude tax, which is added at checkout where it applies. Cancel any time; your plan stays active until the end of the period you paid for.</p>
    </div>
  );
}
