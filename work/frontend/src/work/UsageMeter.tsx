import { useEffect, useState } from "react";
import { parseTime, workApi, type Usage, type UsageWindow } from "./api";
import { BRAND } from "./brand";

// Usage works like Claude's: a 5-hour session limit and a weekly limit, shared with Saker Code.
export function useUsage(refreshKey?: unknown) {
  const [usage, setUsage] = useState<Usage | null>(null);
  useEffect(() => {
    let alive = true;
    const load = () => workApi.usage().then((u) => { if (alive) setUsage(u); }).catch(() => undefined);
    void load();
    const timer = window.setInterval(load, 60_000);  // countdowns and the session window move on their own
    return () => { alive = false; window.clearInterval(timer); };
  }, [refreshKey]);
  return usage;
}

/** "Resets in 3 hr 12 min" within a day, otherwise "Resets Mon 9:00 AM". */
export function resetText(at: string | null | undefined, idle = "Starts with your next message"): string {
  if (!at) return idle;
  const when = parseTime(at);
  const minutes = Math.max(0, Math.round((when.getTime() - Date.now()) / 60_000));
  if (minutes < 60) return `Resets in ${Math.max(1, minutes)} min`;
  if (minutes < 24 * 60) {
    const h = Math.floor(minutes / 60), m = minutes % 60;
    return `Resets in ${h} hr${m ? ` ${m} min` : ""}`;
  }
  return `Resets ${when.toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" })}`;
}

/** How much is left overall: the tighter of the two limits. */
export function usageLeft(usage: Usage | null): number {
  if (!usage?.session || !usage.weekly) return 1;
  return Math.max(0, 1 - Math.max(usage.session.percent, usage.weekly.percent) / 100);
}

function Bar({ label, window: w, idle }: { label: string; window: UsageWindow; idle?: string }) {
  const tone = w.percent >= 100 ? "low" : w.percent >= 80 ? "mid" : "ok";
  return (
    <div className="fw-usage-limit">
      <div className="fw-usage-row">
        <span><strong>{label}</strong></span>
        <span className="fw-usage-pct">{w.percent}% used</span>
      </div>
      <div className="fw-usage-bar" data-tone={tone} role="meter" aria-valuemin={0} aria-valuemax={100}
           aria-valuenow={w.percent} aria-label={`${label}: ${w.percent}% used`}><i style={{ width: `${w.percent}%` }} /></div>
      <span className="fw-usage-reset">{resetText(w.resets_at, idle)}</span>
    </div>
  );
}

export default function UsageMeter({ usage, compact = false }: { usage: Usage | null; compact?: boolean }) {
  if (!usage?.session || !usage.weekly) return null;
  if (compact) {
    const tighter = usage.weekly.percent > usage.session.percent ? usage.weekly : usage.session;
    return (
      <div className="fw-usage fw-usage-compact" data-low={usage.blocked ? true : undefined}>
        <div className="fw-usage-row">
          <span>{usage.blocked ? "Limit reached" : `${100 - tighter.percent}% left`}</span>
          <span className="fw-usage-reset">{resetText(tighter.resets_at, "")}</span>
        </div>
        <div className="fw-usage-bar" data-tone={tighter.percent >= 80 ? "mid" : "ok"}><i style={{ width: `${tighter.percent}%` }} /></div>
      </div>
    );
  }
  return (
    <div className="fw-usage" data-low={usage.blocked ? true : undefined}>
      {usage.message && <p className="fw-usage-alert" role="status">{usage.message}</p>}
      <Bar label="Current session" window={usage.session} />
      <Bar label="This week" window={usage.weekly} idle="Resets weekly" />
      <p className="fw-usage-note">
        One plan covers {BRAND.workName} and {BRAND.codeName}. Bigger tasks, many web pages and the most capable models use more;
        lighter models go further. {usage.extra_credits > 0 && <>You also have {usage.extra_credits.toLocaleString()} extra credits for when you reach a limit. </>}
        {usage.in_progress > 0 && <>{usage.in_progress} running now.</>}
      </p>
    </div>
  );
}
