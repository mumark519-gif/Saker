import type { CareRun } from "./api";

/** When something happens next, in plain words: "at 14:30", "tomorrow at 09:00", "on Friday, Jan 2". */
export function nextTime(iso: string | null, now = new Date()): string {
  if (!iso) return "soon";
  const at = new Date(iso);
  if (Number.isNaN(at.getTime()) || at.getTime() <= now.getTime() + 60_000) return "in a moment";
  const time = at.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((day(at) - day(now)) / 86_400_000);
  if (days === 0) return `at ${time}`;
  if (days === 1) return `tomorrow at ${time}`;
  return `on ${at.toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" })}`;
}

/** What to tell the person about a look for ideas that didn't finish, or null when there's nothing to say. */
export function careRunText(run: CareRun | null | undefined, now = new Date()): string | null {
  if (!run) return null;
  const next = nextTime(run.next_at, now);
  if (run.state === "retrying") return `The last look for ideas didn't finish. Saker tries again ${next}.`;
  if (run.state === "limited") return `Your usage limit paused the last look for ideas. It picks up again ${next}.`;
  return `Looking for ideas didn't finish after a few tries. Saker looks again ${next}.`;
}
