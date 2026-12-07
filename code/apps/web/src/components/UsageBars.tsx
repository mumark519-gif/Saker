import { BRAND } from "../brand";
import { resetText, type UsageStatus, type UsageWindow } from "../lib/usage";

function Bar({ label, window: w, idle }: { label: string; window: UsageWindow; idle?: string }) {
  const tone = w.percent >= 100 ? "low" : w.percent >= 80 ? "mid" : "ok";
  return (
    <div className="sk-limit-bar">
      <div className="sk-limit-head"><strong>{label}</strong><span>{w.percent}% used</span></div>
      <div className="sk-limit-track" data-tone={tone} role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={w.percent}
           aria-label={`${label}: ${w.percent}% used`}><i style={{ width: `${w.percent}%` }} /></div>
      <span className="sk-limit-reset">{resetText(w.resets_at, idle)}</span>
    </div>
  );
}

// Claude-style usage: the current 5-hour session and the week, with when each resets.
export default function UsageBars({ usage, note = true }: { usage: UsageStatus; note?: boolean }) {
  return (
    <div className="sk-limits">
      {usage.message && <p className="sk-limit-alert" role="status">{usage.message}</p>}
      <Bar label="Current session" window={usage.session} />
      <Bar label="This week" window={usage.weekly} idle="Resets weekly" />
      {note && (
        <p className="sk-limit-note">
          One plan covers {BRAND.name} and {BRAND.workName}. Bigger tasks and the most capable models use more; lighter models
          go further. Requests on your own API key don't count.{usage.extra_credits > 0 ? ` You also have ${usage.extra_credits.toLocaleString()} extra credits for when you reach a limit.` : ""}
        </p>
      )}
    </div>
  );
}
