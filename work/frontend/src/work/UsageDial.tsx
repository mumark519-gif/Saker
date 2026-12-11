import { inStoreApp } from "../lib/storeApp";
import { useEffect, useRef, useState } from "react";
import type { Usage } from "./api";
import UsageMeter, { resetText, usageLeft } from "./UsageMeter";

// Saker's usage dial: ten segments that empty as the 5-hour or weekly limit is used
// (whichever is tighter), shifting from green to gold to coral. It sits below the message
// bar so you see what's left at the moment you hand Saker more work.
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

export default function UsageDial({ usage }: { usage: Usage | null; plan?: string | null }) {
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

  // Nothing to show until the limits are known (or when this server runs without shared billing).
  if (!usage?.session || !usage.weekly) return null;
  const left = usageLeft(usage);
  const pct = Math.round(left * 100);
  const tighter = usage.weekly.percent > usage.session.percent ? usage.weekly : usage.session;
  const short = usage.blocked ? (usage.blocked === "weekly" ? "Weekly limit reached" : "5-hour limit reached")
    : `${pct}% left`;
  const label = usage.blocked ? `${short}. ${resetText(tighter.resets_at)}` : `${pct}% of your usage left. ${resetText(tighter.resets_at, "")}`;

  return (
    <div className="sk-dial-wrap" ref={root}>
      <button type="button" className="sk-usage-btn" aria-label={label} aria-expanded={open}
              data-blocked={usage.blocked ? true : undefined} onClick={() => setOpen(v => !v)}>
        <Dial left={left} size={16} />
        <span>{short}</span>
      </button>
      {open && (
        <div className="sk-dial-pop" role="dialog" aria-label="Usage">
          <div className="sk-dial-head">
            <Dial left={left} size={52} />
            <div>
              <strong>{usage.blocked ? short : `${pct}% left`}</strong>
              <span>{usage.plan_name ? `${usage.plan_name} plan` : "Your plan"}</span>
            </div>
          </div>
          <UsageMeter usage={usage} />
          <a className="fw-btn fw-btn-primary sk-dial-cta" href="#/settings/billing" onClick={() => setOpen(false)}>
            {usage.blocked && !inStoreApp() ? "Upgrade or see plans" : "Plan and usage"}
          </a>
        </div>
      )}
    </div>
  );
}
