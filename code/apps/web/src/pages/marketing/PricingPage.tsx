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
  monthly_credits: number | null;
  work_tasks?: number | null;
  highlights: string[];
  recommended?: boolean;
  contact_sales?: boolean;
  per_seat?: boolean;
};

type MatrixRow = { group: string; feature: string; free: string; key?: string; pro: string; max: string; team: string; enterprise: string };
type FaqRow = { q: string; a: string };
type Promise_ = { id: string; title: string; text: string };
const PROMISE_ICON: Record<string, JSX.Element> = {
  "finished-work": <BadgeCheck size={22} />,
  "own-key": <KeyRound size={22} />,
};

const short = (n: number) => (n >= 1_000_000 ? `${n / 1_000_000}M` : n >= 1000 ? `${n / 1000}k` : `${n}`);

export default function PricingPage() {
  const [yearly, setYearly] = useState(false);
  const [plans, setPlans] = useState<Plan[]>([]);
  const [matrix, setMatrix] = useState<MatrixRow[]>([]);
  const [faq, setFaq] = useState<FaqRow[]>([]);
  const [notes, setNotes] = useState<string[]>([]);
  const [promises, setPromises] = useState<Promise_[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    void api.plans()
      .then((r) => {
        setPlans(r.plans as Plan[]);
        setMatrix((r.matrix as MatrixRow[]) || []);
        setFaq((r.faq as FaqRow[]) || []);
        setNotes((r.notes as string[]) || []);
        setPromises(((r as { promises?: Promise_[] }).promises) || []);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Couldn't load plans. Refresh to try again."));
  }, []);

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
        <h1>Pay for work that's done.</h1>
        <p className="mk-lead">One plan covers {BRAND.workName} and {BRAND.name}. You're charged only for work that actually happened, and your own API key costs you no credits at all.</p>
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
        {error && <p className="error">{error}</p>}
        <div className={`mk-plans ${plans.length >= 6 ? "mk-plans-6" : "mk-plans-5"}`}>
          {plans.map((p) => {
            const { amount, unit } = price(p);
            return (
              <article key={p.code} className={`mk-plan ${p.recommended ? "is-featured" : ""}`}>
                {p.recommended && <span className="mk-plan-badge">Most popular</span>}
                <h2>{p.name}</h2>
                <p className="mk-plan-line">{p.tagline}</p>
                <p className="mk-plan-price">{amount}{unit && <span>{unit}</span>}</p>
                <dl className="mk-plan-includes">
                  <div><dt>{BRAND.workName}</dt><dd>{p.work_tasks == null ? "Custom" : p.work_tasks === 0 ? "Not included" : p.code === "free" ? `${p.work_tasks} tasks to try` : `${p.work_tasks} verified tasks${p.per_seat ? " / seat" : ""}`}</dd></div>
                  <div><dt>{BRAND.name}</dt><dd>{p.monthly_credits == null ? "Custom" : `${short(p.monthly_credits)} credits${p.per_seat ? " / seat" : ""} ($${p.monthly_credits / 10_000} of model use)`}</dd></div>
                </dl>
                {p.contact_sales ? (
                  <Link to="/contact" className="mk-btn mk-btn-secondary">Contact sales</Link>
                ) : (
                  <Link to={p.code === "free" ? "/signup" : `/app/settings/plans?buy=${p.code}&interval=${yearly ? "year" : "month"}`}
                        className={`mk-btn ${p.recommended ? "mk-btn-primary" : "mk-btn-secondary"}`}>{p.code === "free" ? "Start 7-day trial" : `Get ${p.name}`}</Link>
                )}
                <ul className="mk-plan-list">{p.highlights.map((h) => <li key={h}><Check size={15} />{h}</li>)}</ul>
              </article>
            );
          })}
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
                {["Trial", "Key", "Pro", "Max", "Team", "Enterprise"].map((h) => <th key={h} scope="col">{h}</th>)}
              </tr>
            </thead>
            <tbody>
              {groups.map((g) => (
                <Fragment key={`g-${g}`}>
                  <tr className="mk-matrix-group"><th colSpan={7} scope="colgroup">{g}</th></tr>
                  {matrix.filter((m) => m.group === g).map((m) => (
                    <tr key={`${g}-${m.feature}`}>
                      <th scope="row">{m.feature}</th>
                      {[m.free, m.key ?? "—", m.pro, m.max, m.team, m.enterprise].map((v, i) => <td key={i}><MatrixCell value={v} /></td>)}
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
      <FinalCta />
    </div>
  );
}

function MatrixCell({ value }: { value: string }) {
  if (value === "Yes") return <span className="mk-yes"><Check size={16} strokeWidth={2.6} /><span className="mk-sr">Yes</span></span>;
  if (value === "—" || value === "-") return <span className="mk-no"><Minus size={16} /><span className="mk-sr">No</span></span>;
  return <span className="mk-partial">{value.replace(/\*$/, "")}</span>;
}
