import { useEffect, useRef, useState } from "react";
import { BRAND } from "./brand";
import { parseTime, type Usage } from "./api";

// Saker's usage dial: ten segments that empty as the month's allowance is
// used, shifting from green to gold to coral. It sits in the message bar so
// you see what's left at the moment you hand Saker more work.
const SEGMENTS = 10;

export function toneFor(left: number) {
  return left > 0.5 ? "ok" : left > 0.2 ? "mid" : "low";
}

export function Dial({ left, size = 22 }: { left: number; size?: number }) {
  const lit = Math.round(Math.max(0, Math.min(1, left)) * SEGMENTS);
  const r = size / 2 - 2.5;
  const c = size / 2;
  const gap = 0.34; // radians of space between segments
  const step = (Math.PI * 2) / SEGMENTS;
  const arcs = Array.from({ length: SEGMENTS }, (_, i) => {
    const a0 = -Math.PI / 2 + i * step + gap / 2;
    const a1 = a0 + step - gap;
    const p = (a: number) => `${(c + r * Math.cos(a)).toFixed(2)} ${(c + r * Math.sin(a)).toFixed(2)}`;
    return { d: `M ${p(a0)} A ${r} ${r} 0 0 1 ${p(a1)}`, on: i < lit };
  });
  return (
    <svg className="sk-dial" data-tone={toneFor(left)} width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden>
      {arcs.map((a, i) => <path key={i} d={a.d} className={a.on ? "on" : "off"} />)}
    </svg>
  );
}

export default function UsageDial({ usage, plan }: { usage: Usage | null; plan: string | null }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);

  // Only say the trial ended once we actually know: not while the plan or usage is still loading.
  const free = plan === "free" || (usage != null && usage.allowance === 0 && plan !== null && plan !== "trial");
  const used = usage ? (Number(usage.used ?? usage.verified) || 0) + (Number(usage.in_progress) || 0) : 0;
  const allowance = Number(usage?.allowance) || 0;
  // Until usage is known (or if it's incomplete), show it as full rather than as a broken number.
  const left = usage && !free ? (allowance > 0 ? Math.max(0, 1 - used / allowance) : 1) : free ? 0 : 1;
  const pct = Math.round(left * 100);
  const resets = usage ? parseTime(usage.resets_at).toLocaleDateString(undefined, { month: "short", day: "numeric" }) : "";
  const label = free ? "Your trial has ended: choose a plan to run tasks" : `${pct}% of this month's verified tasks left`;

  return (
    <div className="sk-dial-wrap" ref={root}>
      <button type="button" className="sk-usage-btn" aria-label={label} aria-expanded={open}
              onClick={() => setOpen(v => !v)}>
        <Dial left={left} size={16} />
        <span>{free ? "Trial ended" : `${pct}% of this month's tasks left`}</span>
      </button>
      {open && (
        <div className="sk-dial-pop" role="dialog" aria-label="Usage">
          <div className="sk-dial-head">
            <Dial left={left} size={52} />
            <div>
              <strong>{free ? "Trial ended" : `${pct}% left`}</strong>
              <span>{free ? "Tasks need a paid plan" : `Resets ${resets}`}</span>
            </div>
          </div>
          {usage && !free && (
            <dl className="sk-dial-rows">
              <div><dt>Verified tasks</dt><dd>{usage.used ?? usage.verified} of {usage.allowance}</dd></div>
              <div><dt>Running now</dt><dd>{usage.in_progress}</dd></div>
              <div><dt>Not counted</dt><dd>{usage.not_charged}</dd></div>
            </dl>
          )}
          <p className="sk-dial-note">
            Only tasks that finish with proof count. Your {BRAND.ai} plan also covers {BRAND.codeName}.
          </p>
          <a className="fw-btn fw-btn-primary sk-dial-cta" href="#/settings/billing" onClick={() => setOpen(false)}>
            {free ? "See plans" : "Plan and usage"}
          </a>
        </div>
      )}
    </div>
  );
}
