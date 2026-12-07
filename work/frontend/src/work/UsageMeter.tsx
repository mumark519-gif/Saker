import { useEffect, useState } from "react";
import { parseTime, workApi, type Usage } from "./api";

// "You only pay for verified work": the meter counts tasks that finished with
// proof. Tasks that didn't pass verification are shown, but never counted.
export function useUsage(refreshKey?: unknown) {
  const [usage, setUsage] = useState<Usage | null>(null);
  useEffect(() => { workApi.usage().then(setUsage).catch(() => undefined); }, [refreshKey]);
  return usage;
}

export default function UsageMeter({ usage, compact = false }: { usage: Usage | null; compact?: boolean }) {
  if (!usage) return null;
  const used = (Number(usage.used ?? usage.verified) || 0) + (Number(usage.in_progress) || 0);
  const pct = Math.min(100, Math.round((used / Math.max(Number(usage.allowance) || 0, 1)) * 100));
  const resets = parseTime(usage.resets_at).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  return (
    <div className={`fw-usage ${compact ? "fw-usage-compact" : ""}`} data-low={usage.remaining <= Math.ceil(usage.allowance * 0.1) || undefined}>
      <div className="fw-usage-row">
        <span><strong>{usage.used ?? usage.verified}</strong> of {usage.allowance} verified tasks used</span>
        {!compact && <span className="fw-usage-reset">Resets {resets}</span>}
      </div>
      <div className="fw-usage-bar" role="meter" aria-valuemin={0} aria-valuemax={usage.allowance} aria-valuenow={used}
           aria-label="Verified tasks used this month"><i style={{ width: `${pct}%` }} /></div>
      {!compact && (
        <p className="fw-usage-note">
          {usage.in_progress > 0 && <>{usage.in_progress} running. </>}
          {usage.not_charged > 0
            ? <>{usage.not_charged === 1 ? "1 task didn't pass verification and wasn't counted. " : `${usage.not_charged} tasks didn't pass verification and weren't counted. `}</>
            : <>Tasks that don't pass verification aren't counted. </>}
          A task counts as one if it used up to ${(usage.task_unit_usd || 0.15).toFixed(2)}; a bigger one counts as up to {Math.round(usage.task_cap.max_total_cost_usd / (usage.task_unit_usd || 0.15))}, by what it actually used.
        </p>
      )}
    </div>
  );
}
