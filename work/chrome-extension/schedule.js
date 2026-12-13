// When a scheduled shortcut runs next. Kept apart from background.js so it can be tested in Node.
const DAY_MS = 24 * 60 * 60 * 1000;

/** The next run after `from`: daily, weekdays (Mon–Fri) or weekly (day 0–6, Sunday = 0), at "HH:MM" local time. */
export function nextRun(schedule, from = new Date()) {
  const [h, m] = String(schedule.time || "09:00").split(":").map((n) => parseInt(n, 10) || 0);
  for (let i = 0; i < 8; i++) {
    const d = new Date(from.getTime() + i * DAY_MS);
    d.setHours(h, m, 0, 0);
    if (d <= from) continue;
    const day = d.getDay();
    if (schedule.freq === "weekdays" && (day === 0 || day === 6)) continue;
    if (schedule.freq === "weekly" && day !== Number(schedule.day ?? 1)) continue;
    return d.getTime();
  }
  return from.getTime() + DAY_MS;
}
