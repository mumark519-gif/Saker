import { inStoreApp, STORE_APP_PLAN_NOTE } from "../../lib/storeApp";
import { useOnReturn } from "../../lib/onReturn";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft, Check, Loader2, Lock, ShieldCheck } from "lucide-react";
import { api } from "../../lib/api";
import { applySearchMeta } from "../../lib/pageTitle";
import { BRAND } from "../../brand";
import { SakerMark } from "../../components/SakerMark";

// Saker's checkout. Paddle's "default payment link" points here and adds ?_ptxn=<transaction>.
// Paddle.js opens that transaction inline in our page (not a pop-up); its events give us the live
// order summary. The plan only changes when Paddle's signed webhook reaches the API.

type PaddleEventData = {
  currency_code?: string;
  totals?: { subtotal?: number; tax?: number; total?: number; discount?: number };
  recurring_totals?: { total?: number };
  items?: { price_name?: string; product?: { name?: string }; billing_cycle?: { interval?: string; frequency?: number } | null }[];
  customer?: { email?: string };
};
type PaddleEvent = { name?: string; data?: PaddleEventData };
type PaddleJs = {
  Environment: { set: (env: string) => void };
  Initialize: (opts: Record<string, unknown>) => void;
};
type Plan = { code: string; name: string; tagline?: string; highlights?: string[]; price_month_cents?: number; price_year_cents?: number };

const FRAME = "saker-checkout-frame";

function loadPaddle(): Promise<PaddleJs> {
  const w = window as unknown as { Paddle?: PaddleJs };
  if (w.Paddle) return Promise.resolve(w.Paddle);
  return new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = "https://cdn.paddle.com/paddle/v2/paddle.js";
    s.async = true;
    s.onload = () => (w.Paddle ? resolve(w.Paddle) : reject(new Error("Paddle didn't load")));
    s.onerror = () => reject(new Error("Paddle didn't load"));
    document.head.appendChild(s);
  });
}

function money(amount: number | undefined, currency = "USD") {
  if (amount == null || Number.isNaN(amount)) return "—";
  try { return new Intl.NumberFormat(undefined, { style: "currency", currency }).format(amount); }
  catch { return `$${amount.toFixed(2)}`; }
}

export default function CheckoutPage() {
  // No buying inside the Google Play app (Play requires its own billing there).
  if (inStoreApp()) return <main className="mk-main"><section className="mk-section"><p>{STORE_APP_PLAN_NOTE}</p></section></main>;
  return <Checkout />;
}

function Checkout() {
  const params = useMemo(() => new URLSearchParams(window.location.search), []);
  const hasTransaction = params.has("_ptxn");
  // Buying extra usage (a one-time top-up), not a plan.
  const extraUsd = Number(params.get("extra") || 0) || 0;
  const [planCode, setPlanCode] = useState(params.get("plan") || "");
  const [interval, setInterval] = useState<"month" | "year">(params.get("interval") === "year" ? "year" : "month");
  const [plans, setPlans] = useState<Plan[]>([]);
  const [order, setOrder] = useState<PaddleEventData | null>(null);
  const [state, setState] = useState<"loading" | "open" | "paid" | "active" | "error">(hasTransaction ? "loading" : "error");
  const [switching, setSwitching] = useState(false);
  useOnReturn(() => setSwitching(false));
  const [problem, setProblem] = useState("");
  const started = useRef(false);
  // Came from Saker Work: go back there afterwards (only ever to Saker Work's own address).
  const back = useMemo(() => {
    const r = params.get("return") || "";
    return r && BRAND.workUrl && r.startsWith(BRAND.workUrl.replace(/\/$/, "") + "/") ? r : "";
  }, [params]);

  useEffect(() => {
    document.title = "Checkout · Saker";
    applySearchMeta("/checkout");
    void api.plans().then((r) => setPlans((r.plans || []) as unknown as Plan[])).catch(() => undefined);
  }, []);

  // Open Paddle's form inside our page.
  useEffect(() => {
    if (!hasTransaction || started.current) return;
    started.current = true;
    const dark = document.documentElement.dataset.theme !== "light";
    void Promise.all([api.paddleConfig(), loadPaddle()])
      .then(([cfg, Paddle]) => {
        if (!cfg.client_token) throw new Error("not configured");
        if (cfg.environment === "sandbox") Paddle.Environment.set("sandbox");
        Paddle.Initialize({
          token: cfg.client_token,
          checkout: {
            settings: {
              displayMode: "inline",
              variant: "one-page",
              frameTarget: FRAME,
              frameInitialHeight: 450,
              frameStyle: "width: 100%; min-width: 286px; background-color: transparent; border: none;",
              theme: dark ? "dark" : "light",
              allowLogout: false,
              showAddDiscounts: true,
            },
          },
          eventCallback: (e: PaddleEvent) => {
            if (e.data && (e.name === "checkout.loaded" || e.name === "checkout.updated" || e.name === "checkout.items.updated")) {
              setOrder(e.data);
              setState((s) => (s === "loading" ? "open" : s));
              const name = (e.data.items?.[0]?.product?.name || "").toLowerCase();
              const found = name.includes("extra usage") ? "" : ["ultra", "key", "pro", "max", "team"].find((c) => name.includes(c));
              if (found) setPlanCode((p) => p || found);
              const cyc = e.data.items?.[0]?.billing_cycle?.interval;
              if (cyc === "year" || cyc === "month") setInterval(cyc);
            }
            if (e.name === "checkout.completed") setState("paid");
            if (e.name === "checkout.error") setProblem("The payment form had a problem. Check your details and try again.");
          },
        });
      })
      .catch(() => setState("error"));
  }, [hasTransaction]);

  // After paying, wait until the plan is actually active (the webhook usually lands within seconds).
  useEffect(() => {
    if (state !== "paid" || extraUsd) return;
    let tries = 0;
    const timer = window.setInterval(async () => {
      tries += 1;
      try {
        const sub = await api.subscription();
        if (planCode && String(sub.plan) === planCode) { setState("active"); window.clearInterval(timer); }
      } catch { /* not signed in on this device: show paid */ }
      if (tries > 20) window.clearInterval(timer);
    }, 1500);
    return () => window.clearInterval(timer);
  }, [state, planCode, extraUsd]);

  useEffect(() => {
    if (!back || (state !== "paid" && state !== "active")) return;
    const t = window.setTimeout(() => window.location.assign(back), state === "active" ? 1500 : 4000);
    return () => window.clearTimeout(t);
  }, [back, state]);

  const plan = plans.find((p) => p.code === planCode);
  const currency = order?.currency_code || "USD";
  const item = order?.items?.[0];
  // One plan covers Saker and Saker Code, so it's "Saker Pro", not "Saker Code Pro".
  const productName = extraUsd ? "Extra usage" : plan?.name ? `Saker ${plan.name}` : item?.product?.name || "Your plan";
  const cycle = item?.billing_cycle?.interval || interval;
  const yearlySaving = plan?.price_month_cents && plan.price_year_cents
    ? Math.round((plan.price_month_cents * 12 - plan.price_year_cents) / 100) : 0;

  async function switchInterval(next: "month" | "year") {
    if (next === interval || !planCode || switching) return;
    setSwitching(true);
    try {
      const res = await api.checkout(planCode, next);
      const url = typeof res.checkout_url === "string" ? res.checkout_url : "";
      if (url) window.location.assign(`${url}&plan=${planCode}&interval=${next}`);
      else setSwitching(false);
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "Couldn't switch billing. Try again.");
      setSwitching(false);
    }
  }

  return (
    <div className="ck">
      <header className="ck-top">
        <Link to="/" className="ck-brand" aria-label="Saker home"><SakerMark size={22} /><span>Saker</span></Link>
        <span className="ck-secure"><Lock size={14} aria-hidden />Secure checkout</span>
      </header>

      {state === "error" ? (
        <main className="ck-main ck-single">
          <div className="ck-card ck-message">
            <h1>This checkout link isn't valid any more</h1>
            <p>Checkout links expire after a while. Start again from your plan and it opens right away.</p>
            <div className="ck-actions">
              {back ? <a className="ck-btn ck-btn-primary" href={back}>Choose a plan</a>
                : <Link className="ck-btn ck-btn-primary" to="/app/settings/plans">Choose a plan</Link>}
              <Link className="ck-btn" to="/pricing">Compare plans</Link>
            </div>
          </div>
        </main>
      ) : state === "paid" || state === "active" ? (
        <main className="ck-main ck-single">
          <div className="ck-card ck-message ck-done">
            <span className="ck-done-mark"><Check size={28} /></span>
            <h1>{extraUsd ? `$${extraUsd} of extra usage added` : state === "active" ? `You're on ${productName}` : "Payment received"}</h1>
            <p>
              {extraUsd ? "It's used only after you reach a 5-hour or weekly limit, in Saker Work and Saker Code. A receipt is on its way to your email."
                : state === "active"
                ? "Your plan is active in Saker Work and Saker Code. A receipt is on its way to your email."
                : <><Loader2 size={14} className="ck-spin" aria-hidden /> Activating your plan. This takes a few seconds.</>}
            </p>
            <div className="ck-actions">
              {back ? <a className="ck-btn ck-btn-primary" href={back}>Continue</a> : <>
                <a className="ck-btn ck-btn-primary" href={BRAND.workUrl}>Open {BRAND.workName}</a>
                <Link className="ck-btn" to="/app/chat">Open {BRAND.name}</Link>
              </>}
            </div>
            <p className="ck-fine">Manage your plan, card and receipts any time in Plans and billing.</p>
          </div>
        </main>
      ) : (
        <main className="ck-main">
          <section className="ck-summary" aria-label="Order summary">
            {back ? <a className="ck-back" href={back}><ArrowLeft size={14} aria-hidden />Back to plans</a>
              : <Link className="ck-back" to={extraUsd ? "/app/settings/usage" : "/app/settings/plans"}><ArrowLeft size={14} aria-hidden />{extraUsd ? "Back to usage" : "Back to plans"}</Link>}
            <h1 className="ck-plan">{productName}</h1>
            {extraUsd ? <p className="ck-tagline">Keeps you working after a 5-hour or weekly limit. Used only after a limit is reached, and it doesn't expire.</p>
              : plan?.tagline && <p className="ck-tagline">{plan.tagline}</p>}

            {planCode && !extraUsd && (
              <div className="ck-cycle" role="radiogroup" aria-label="Billing">
                <button type="button" role="radio" aria-checked={interval === "month"} disabled={switching} onClick={() => void switchInterval("month")}>Monthly</button>
                <button type="button" role="radio" aria-checked={interval === "year"} disabled={switching} onClick={() => void switchInterval("year")}>
                  Yearly{yearlySaving > 0 && <span className="ck-save">Save ${yearlySaving}</span>}
                </button>
              </div>
            )}

            <div className="ck-lines">
              <div><span>{extraUsd ? `$${extraUsd} of extra usage, one time` : `${productName}${cycle === "year" ? ", billed yearly" : ", billed monthly"}`}</span><span>{money(order?.totals?.subtotal, currency)}</span></div>
              {!!order?.totals?.discount && <div><span>Discount</span><span>−{money(order.totals.discount, currency)}</span></div>}
              <div><span>Tax</span><span>{order ? money(order.totals?.tax, currency) : "Worked out from your country"}</span></div>
              <div className="ck-total"><span>Due today</span><span>{switching || !order ? <Loader2 size={16} className="ck-spin" /> : money(order.totals?.total, currency)}</span></div>
              {!extraUsd && order?.recurring_totals?.total != null && (
                <p className="ck-then">Then {money(order.recurring_totals.total, currency)} every {cycle === "year" ? "year" : "month"}. Cancel any time.</p>
              )}
            </div>

            {!extraUsd && plan?.highlights && plan.highlights.length > 0 && (
              <ul className="ck-includes" aria-label="What's included">
                {plan.highlights.slice(0, 5).map((h) => <li key={h}><Check size={14} aria-hidden />{h}</li>)}
              </ul>
            )}

            <p className="ck-trust"><ShieldCheck size={15} aria-hidden />
              Payments are handled by Paddle, our reseller and merchant of record. They take care of tax, receipts and refunds.
            </p>
          </section>

          <section className="ck-pay" aria-label="Payment">
            <div className="ck-card ck-frame-card">
              {state === "loading" && <div className="ck-frame-loading"><Loader2 size={18} className="ck-spin" aria-hidden />Loading secure payment form…</div>}
              <div className={FRAME} />
            </div>
            {problem && <p className="ck-problem" role="alert">{problem}</p>}
            <p className="ck-fine">
              By paying you agree to the <Link to="/terms">terms</Link>. {extraUsd
                ? "This is a one-time payment. Extra usage is added to your account as soon as it's paid."
                : "You can cancel in Plans and billing; your plan stays active until the end of the period you paid for."}
            </p>
          </section>
        </main>
      )}
    </div>
  );
}
