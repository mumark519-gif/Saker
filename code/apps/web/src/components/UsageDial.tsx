import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { BRAND } from "../brand";
import { api } from "../lib/api";

// Saker's usage dial: ten segments that empty as the month's credits are used,
// shifting from green to gold to coral. Same design as in Saker Work.
const SEGMENTS = 10;
type Credits = { balance: number; monthly_grant: number; plan: string; period_end?: string | null };

let cache: { at: number; value: Credits } | null = null;
async function loadCredits(): Promise<Credits> {
  if (cache && Date.now() - cache.at < 30_000) return cache.value;
  const value = await api.credits();
  cache = { at: Date.now(), value };
  return value;
}

const tone = (left: number) => (left > 0.5 ? "ok" : left > 0.2 ? "mid" : "low");

export function Dial({ left, size = 22 }: { left: number; size?: number }) {
  const lit = Math.round(Math.max(0, Math.min(1, left)) * SEGMENTS);
  const r = size / 2 - 2.5;
  const c = size / 2;
  const gap = 0.34;
  const step = (Math.PI * 2) / SEGMENTS;
  const p = (a: number) => `${(c + r * Math.cos(a)).toFixed(2)} ${(c + r * Math.sin(a)).toFixed(2)}`;
  return (
    <svg className="sk-dial" data-tone={tone(left)} width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden>
      {Array.from({ length: SEGMENTS }, (_, i) => {
        const a0 = -Math.PI / 2 + i * step + gap / 2;
        return <path key={i} d={`M ${p(a0)} A ${r} ${r} 0 0 1 ${p(a0 + step - gap)}`} className={i < lit ? "on" : "off"} />;
      })}
    </svg>
  );
}

const fmt = (n: number) => (n >= 1_000_000 ? `${(n / 1_000_000).toFixed(1).replace(/\.0$/, "")}M` : n >= 1000 ? `${Math.round(n / 1000)}k` : `${n}`);

export default function UsageDial() {
  const nav = useNavigate();
  const [credits, setCredits] = useState<Credits | null>(cache?.value ?? null);
  const [open, setOpen] = useState(false);
  const [down, setDown] = useState(true);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => { void loadCredits().then(setCredits).catch(() => undefined); }, [open]);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);

  if (!credits) return null;
  const left = Math.max(0, Math.min(1, credits.balance / Math.max(1, credits.monthly_grant)));
  const pct = Math.round(left * 100);
  const resets = credits.period_end ? new Date(credits.period_end).toLocaleDateString(undefined, { month: "short", day: "numeric" }) : null;
  const label = `${pct}% of this month's credits left`;
  const plan = credits.plan ? credits.plan[0].toUpperCase() + credits.plan.slice(1) : "Free";

  return (
    <div className="sk-dial-wrap" ref={root}>
      <button type="button" className="sk-usage-btn" aria-label={label} aria-expanded={open} onClick={() => { setDown((root.current?.getBoundingClientRect().top ?? 0) < window.innerHeight * 0.55); setOpen((v) => !v); }}>
        <Dial left={left} size={16} />
        <span>{pct}% of this month's credits left</span>
      </button>
      {open && (
        <div className={`sk-dial-pop ${down ? "down" : ""}`} role="dialog" aria-label="Usage">
          <div className="sk-dial-head">
            <Dial left={left} size={52} />
            <div>
              <strong>{pct}% left</strong>
              <span>{plan} plan{resets ? `, resets ${resets}` : ""}</span>
            </div>
          </div>
          <dl className="sk-dial-rows">
            <div><dt>Credits left</dt><dd>{fmt(credits.balance)}</dd></div>
            <div><dt>Monthly credits</dt><dd>{fmt(credits.monthly_grant)}</dd></div>
          </dl>
          <p className="sk-dial-note">Credits are used only after the work happens. Requests on your own API key are free. Your {BRAND.ai} plan also covers {BRAND.workName}.</p>
          <button type="button" className="primary sk-dial-cta" onClick={() => { setOpen(false); nav("/app/settings/plans"); }}>Plan and usage</button>
        </div>
      )}
    </div>
  );
}
