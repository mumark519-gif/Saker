// Usage limits like Claude's: a 5-hour session limit and a weekly limit, shared by Saker Code and Saker Work.
export type UsageWindow = { used: number; limit: number; percent: number; resets_at: string | null };
export type UsageStatus = {
  plan: string; plan_name?: string; session: UsageWindow; weekly: UsageWindow; extra_credits: number;
  balance: number; blocked: "session" | "weekly" | null; limited?: string | null; message: string | null;
};

/** "Resets in 3 hr 12 min" within a day, otherwise "Resets Mon 9:00 AM". */
export function resetText(at: string | null | undefined, idle = "Starts with your next message"): string {
  if (!at) return idle;
  const when = new Date(at);
  const minutes = Math.max(0, Math.round((when.getTime() - Date.now()) / 60_000));
  if (minutes < 60) return `Resets in ${Math.max(1, minutes)} min`;
  if (minutes < 24 * 60) {
    const h = Math.floor(minutes / 60), m = minutes % 60;
    return `Resets in ${h} hr${m ? ` ${m} min` : ""}`;
  }
  return `Resets ${when.toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" })}`;
}

/** The tighter of the two limits. */
export function tighter(u: UsageStatus): UsageWindow {
  return u.weekly.percent > u.session.percent ? u.weekly : u.session;
}

export function usageLeft(u: UsageStatus | null): number {
  return u ? Math.max(0, 1 - tighter(u).percent / 100) : 1;
}

export function limitTitle(u: UsageStatus): string {
  return u.blocked === "weekly" ? "Weekly limit reached" : u.blocked === "session" ? "5-hour limit reached" : `${Math.round(usageLeft(u) * 100)}% left`;
}
