import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Check } from "lucide-react";
import { BRAND } from "../../brand";

// A product screenshot in a quiet app window.
export function Frame({ src, alt, url, tall = false, width = 1440, height = 900 }: { src: string; alt: string; url?: string; tall?: boolean; width?: number; height?: number }) {
  return (
    <figure className={`mk-frame ${tall ? "mk-frame-tall" : ""}`}>
      <div className="mk-frame-bar" aria-hidden>
        <i /><i /><i />
        {url && <span>{url}</span>}
      </div>
      <img src={src} alt={alt} loading="lazy" decoding="async" width={width} height={height} />
    </figure>
  );
}

const RECEIPT_STEPS = [
  { title: "Gather requirements for a 10-person team", evidence: 3 },
  { title: "Compare pricing and features of six tools", evidence: 8 },
  { title: "Check every claim against its source", evidence: 8 },
  { title: "Write the one-page recommendation", evidence: 1 },
];

// The signature moment: a receipt that checks each step, then stamps "Proven".
// Plays once; people who prefer reduced motion see the finished receipt.
export function LiveReceipt() {
  const reduce = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const [done, setDone] = useState(reduce ? RECEIPT_STEPS.length + 1 : 0);
  useEffect(() => {
    if (reduce || done > RECEIPT_STEPS.length) return;
    const t = window.setTimeout(() => setDone((d) => d + 1), done === 0 ? 700 : 850);
    return () => window.clearTimeout(t);
  }, [done, reduce]);
  const proven = done > RECEIPT_STEPS.length;
  const evidence = RECEIPT_STEPS.slice(0, done).reduce((n, s) => n + s.evidence, 0);
  return (
    <div className="mk-receipt" aria-label="Example proof receipt">
      <div className="mk-receipt-head">
        <span className="mk-receipt-task">Compare CRM tools for our team</span>
        <span className={`mk-receipt-status ${proven ? "is-proven" : ""}`}>{proven ? "Proven" : done >= RECEIPT_STEPS.length ? "Checking" : "Working"}</span>
      </div>
      <ol className="mk-receipt-steps">
        {RECEIPT_STEPS.map((step, i) => {
          const state = i < done ? "done" : i === done ? "active" : "todo";
          return (
            <li key={step.title} data-state={state}>
              <span className="mk-receipt-dot" aria-hidden>{state === "done" && <Check size={12} strokeWidth={3} />}</span>
              <span className="mk-receipt-title">{step.title}</span>
              <span className="mk-receipt-ev">{state === "done" ? `${step.evidence} evidence` : ""}</span>
            </li>
          );
        })}
      </ol>
      <div className="mk-receipt-foot">
        <div>
          <span>Evidence records</span><strong>{evidence}</strong>
        </div>
        <div>
          <span>Independent check</span><strong>{proven ? "Passed" : "Pending"}</strong>
        </div>
        <div>
          <span>Fingerprint</span><strong className="mk-mono">{proven ? "9c41·e07a·5b2d" : "··· ··· ···"}</strong>
        </div>
      </div>
      <div className={`mk-seal ${proven ? "is-on" : ""}`} aria-hidden>
        <span>Proven</span>
      </div>
    </div>
  );
}

export function Faq({ items }: { items: [string, string][] }) {
  return (
    <div className="mk-faq">
      {items.map(([q, a]) => (
        <details key={q}>
          <summary>{q}</summary>
          <p>{a}</p>
        </details>
      ))}
    </div>
  );
}

export function FinalCta({ title = "Hand Saker your next task.", lead = "Start free. Upgrade when Saker is doing real work for you." }: { title?: string; lead?: string }) {
  return (
    <section className="mk-final">
      <div className="mk-final-inner">
        <h2>{title}</h2>
        <p>{lead}</p>
        <div className="mk-cta-row">
          <Link to="/signup" className="mk-btn mk-btn-gold mk-btn-lg">Sign up free</Link>
          <Link to="/contact" className="mk-btn mk-btn-ghost-light mk-btn-lg">Talk to us</Link>
        </div>
        <p className="mk-final-note">One account for {BRAND.workName} and {BRAND.name}.</p>
      </div>
    </section>
  );
}
