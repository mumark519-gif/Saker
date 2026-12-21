import { Fragment, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { BadgeCheck, Check, KeyRound, Minus } from "lucide-react";
import { BRAND } from "../../brand";
import { Faq, FinalCta } from "./parts";
import { api } from "../../lib/api";

// One Saker plan covers Saker Work and Saker Code. The catalog comes from the API.
type Plan = {
  code: string;
  name: string;
  tagline: string;
  price_month_cents: number | null;
  price_year_cents: number | null;
  usage_label: string;
  session_usage: number;
  weekly_usage: number;
  highlights: string[];
  recommended?: boolean;
  contact_sales?: boolean;
  per_seat?: boolean;
};

type MatrixRow = { group: string; feature: string; free: string; pro: string; max: string; ultra?: string; team: string; enterprise: string };
type FaqRow = { q: string; a: string };
type Promise_ = { id: string; title: string; text: string };
const PROMISE_ICON: Record<string, JSX.Element> = {
  "finished-work": <BadgeCheck size={22} />,
  "own-key": <KeyRound size={22} />,
};


export default function PricingPage() {
  const [yearly, setYearly] = useState(false);
  const [plans, setPlans] = useState<Plan[]>([]);
  const [matrix, setMatrix] = useState<MatrixRow[]>([]);
  const [faq, setFaq] = useState<FaqRow[]>([]);
  const [notes, setNotes] = useState<string[]>([]);
  const [promises, setPromises] = useState<Promise_[]>([]);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    let retry: ReturnType<typeof setTimeout> | undefined;
    const load = (tries: number) => {
      api.plans()
        .then((r) => {
          if (cancelled) return;
          setError(false);
          setPlans(r.plans as Plan[]);
          setMatrix((r.matrix as MatrixRow[]) || []);
          setFaq((r.faq as FaqRow[]) || []);
          setNotes((r.notes as string[]) || []);
          setPromises(((r as { promises?: Promise_[] }).promises) || []);
        })
        .catch(() => {
          if (cancelled) return;
          // A deploy or a network blip usually clears in a moment: try once more on our own before asking.
          if (tries > 0) retry = setTimeout(() => load(tries - 1), 1500);
          else setError(true);
        });
    };
    load(attempt === 0 ? 1 : 0);
    return () => { cancelled = true; clearTimeout(retry); };
  }, [attempt]);

  const groups = useMemo(() => [...new Set(matrix.map((m) => m.group))], [matrix]);

  function price(p: Plan) {
    const cents = yearly ? p.price_year_cents : p.price_month_cents;
    if (p.contact_sales || cents == null) return { amount: "From $60", unit: "/seat/month" };
    if (cents === 0) return { amount: "$0", unit: "" };
    const monthly = yearly ? cents / 12 : cents;
    return { amount: `$${(monthly / 100).toFixed(0)}`, unit: `${p.per_seat ? "/seat" : ""}/month${yearly ? ", billed yearly" : ""}` };
  }

  return (
    <div className="mk-page mk-pricing">
      <section className="mk-pricing-head">
        <h1>Plans for every kind of work.</h1>
        <p className="mk-lead">One plan covers {BRAND.workName} and {BRAND.name}. Chat with {BRAND.ai} for free, and upgrade when you want it to do the work for you.</p>
        <div className="mk-seg mk-seg-small" role="tablist" aria-label="Billing period">
          <button type="button" role="tab" aria-selected={!yearly} onClick={() => setYearly(false)}>Monthly</button>
          <button type="button" role="tab" aria-selected={yearly} onClick={() => setYearly(true)}>Yearly <span className="mk-save">2 months free</span></button>
        </div>
      </section>

      {promises.length > 0 && (
        <section className="mk-promises" aria-label="How you pay">
          {promises.map((pr) => (
            <article key={pr.id} className="mk-promise">
              <span className="mk-promise-icon" aria-hidden>{PROMISE_ICON[pr.id] ?? <Check size={22} />}</span>
              <div><h2>{pr.title}</h2><p>{pr.text}</p></div>
            </article>
          ))}
        </section>
      )}

      <section className="mk-section mk-pricing-section">
        {error && (
          <div className="mk-pricing-error" role="alert">
            <p>Plans didn't load. Check your connection and try again.</p>
            <button type="button" className="mk-btn mk-btn-secondary" onClick={() => { setError(false); setAttempt((n) => n + 1); }}>Try again</button>
          </div>
        )}
        <div className={`mk-plans ${plans.length >= 6 ? "mk-plans-6" : "mk-plans-5"}`}>
          {plans.map((p) => {
            const { amount, unit } = price(p);
            return (
              <article key={p.code} className={`mk-plan ${p.recommended ? "is-featured" : ""}`}>
                {p.recommended && <span className="mk-plan-badge">Most popular</span>}
                <h2>{p.name}</h2>
                <p className="mk-plan-line">{p.tagline}</p>
                <p className="mk-plan-price">{amount}{unit && <span>{unit}</span>}</p>
                {p.contact_sales ? (
                  <Link to="/contact" className="mk-btn mk-btn-secondary">Contact sales</Link>
                ) : (
                  p.code === "free"
                  ? <Link to="/signup" className="mk-btn mk-btn-secondary">Start free</Link>
                  : <a href={`${BRAND.workUrl}/#/plan?buy=${p.code === "team" ? "business" : p.code}&interval=${yearly ? "year" : "month"}`}
                       className={`mk-btn ${p.recommended ? "mk-btn-primary" : "mk-btn-secondary"}`}>{`Get ${p.name}`}</a>
                )}
                <ul className="mk-plan-list">{p.highlights.map((h) => <li key={h}><Check size={15} />{h}</li>)}</ul>
              </article>
            );
          })}
        </div>
        {notes.length > 0 && <p className="mk-pricing-note">{notes.join(" ")}</p>}
      </section>

      {matrix.length > 0 && <section className="mk-section">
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
      </section>}

      {faq.length > 0 && <section className="mk-section mk-section-narrow">
        <div className="mk-section-head"><h2>Questions about pricing</h2></div>
        <Faq items={faq.map((f) => [f.q, f.a] as [string, string])} />
      </section>}
      <FinalCta />
    </div>
  );
}

function MatrixCell({ value }: { value: string }) {
  if (value === "Yes") return <span className="mk-yes"><Check size={16} strokeWidth={2.6} /><span className="mk-sr">Yes</span></span>;
  if (value === "—" || value === "-") return <span className="mk-no"><Minus size={16} /><span className="mk-sr">No</span></span>;
  return <span className="mk-partial">{value.replace(/\*$/, "")}</span>;
}
