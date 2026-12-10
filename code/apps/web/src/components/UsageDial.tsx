import { inStoreApp } from "../lib/storeApp";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { limitTitle, resetText, tighter, usageLeft, type UsageStatus } from "../lib/usage";
import UsageBars from "./UsageBars";

// Saker's usage dial: ten segments that empty as the 5-hour or weekly limit is used (whichever is tighter),
// shifting from green to gold to coral. Same design as in Saker Work.
const SEGMENTS = 10;

let cache: { at: number; value: UsageStatus } | null = null;
async function loadUsage(force = false): Promise<UsageStatus> {
  if (!force && cache && Date.now() - cache.at < 30_000) return cache.value;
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

export default function UsageDial() {
  const nav = useNavigate();
  const [usage, setUsage] = useState<UsageStatus | null>(cache?.value ?? null);
  const [open, setOpen] = useState(false);
  const [down, setDown] = useState(true);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let alive = true;
    const load = (force: boolean) => void loadUsage(force).then((u) => { if (alive) setUsage(u); }).catch(() => undefined);
    load(open);
    const timer = window.setInterval(() => load(true), 60_000);
    return () => { alive = false; window.clearInterval(timer); };
  }, [open]);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);

  if (!usage?.session || !usage.weekly) return null;
  const left = usageLeft(usage);
  const title = limitTitle(usage);
  const label = `${title}. ${resetText(tighter(usage).resets_at, "")}`;

  return (
    <div className="sk-dial-wrap" ref={root}>
      <button type="button" className="sk-usage-btn" aria-label={label} aria-expanded={open} data-blocked={usage.blocked ? true : undefined}
              onClick={() => { setDown((root.current?.getBoundingClientRect().top ?? 0) < window.innerHeight * 0.55); setOpen((v) => !v); }}>
        <Dial left={left} size={16} />
        <span>{title}</span>
      </button>
      {open && (
        <div className={`sk-dial-pop ${down ? "down" : ""}`} role="dialog" aria-label="Usage">
          <div className="sk-dial-head">
            <Dial left={left} size={52} />
            <div>
              <strong>{title}</strong>
              <span>{usage.plan_name || "Your"} plan</span>
            </div>
          </div>
          <UsageBars usage={usage} />
          <button type="button" className="primary sk-dial-cta" onClick={() => { setOpen(false); nav(usage.blocked ? "/app/settings/plans" : "/app/settings/usage"); }}>
            {usage.blocked && !inStoreApp() ? "Upgrade or see plans" : "Plan and usage"}
          </button>
        </div>
      )}
    </div>
  );
}
