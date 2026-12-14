// The line that welcomes people on the home screen. It follows the clock,
// changes between visits, and keeps the falcon's voice without overdoing it.

const LINES: Record<"dawn" | "morning" | "afternoon" | "evening" | "night", string[]> = {
  dawn: ["Up before the sun, {name}", "Early flight, {name}", "First light, {name}"],
  morning: ["Good morning, {name}", "Morning, {name}. Clear skies ahead", "Fresh start, {name}"],
  afternoon: ["Good afternoon, {name}", "Back at it, {name}", "Afternoon, {name}. What's next?"],
  evening: ["Good evening, {name}", "Evening, {name}", "Winding down, {name}?"],
  night: ["Burning the midnight oil, {name}?", "Late flight, {name}", "The quiet hours, {name}"],
};

export function partOfDay(hour: number): keyof typeof LINES {
  if (hour >= 4 && hour < 6) return "dawn";
  if (hour >= 6 && hour < 12) return "morning";
  if (hour >= 12 && hour < 17) return "afternoon";
  if (hour >= 17 && hour < 22) return "evening";
  return "night";
}

export function greeting(name: string, now = new Date(), pick = Math.random()): string {
  const lines = LINES[partOfDay(now.getHours())];
  const line = lines[Math.floor(pick * lines.length) % lines.length];
  return line.replace("{name}", name);
}

const NAME_KEY = "saker_name";

// What Saker calls you: the name you set, else your first name from Google or GitHub sign-in,
// else a tidy version of your username.
export function displayName(username: string | null | undefined, accountName?: string | null): string {
  try {
    const saved = localStorage.getItem(NAME_KEY)?.trim();
    if (saved) return saved;
  } catch { /* storage unavailable */ }
  if (accountName?.trim()) return accountName.trim();
  const base = (username || "").split(/[@._\-\d]/).find(Boolean) || "there";
  return base === "there" ? base : base.charAt(0).toUpperCase() + base.slice(1);
}

export function saveDisplayName(name: string) {
  try {
    if (name.trim()) localStorage.setItem(NAME_KEY, name.trim().slice(0, 40));
    else localStorage.removeItem(NAME_KEY);
  } catch { /* storage unavailable */ }
}
