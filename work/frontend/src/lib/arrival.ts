// Arriving from saker.llc: "Continue with Google", an email typed on the homepage, or "Try it in Saker" with a task.
// Read once at load (before sign-in can move the page away) and kept until it's used.
const KEY = "saker_arrival";
const FRESH_MS = 60 * 60 * 1000;

export type Arrival = { start?: "google" | "github"; email?: string; signup?: boolean; task?: string; at: number };

export function captureArrival(): void {
  if (typeof window === "undefined") return;
  const query = window.location.hash.split("?")[1];
  if (!query) return;
  const p = new URLSearchParams(query);
  const start = p.get("start");
  const arrival: Arrival = {
    start: start === "google" || start === "github" ? start : undefined,
    email: (p.get("email") || "").trim().slice(0, 254) || undefined,
    signup: p.get("signup") === "1" || undefined,
    task: (p.get("q") || "").trim().slice(0, 4000) || undefined,
    at: Date.now(),
  };
  if (!arrival.start && !arrival.email && !arrival.task) return;
  try { localStorage.setItem(KEY, JSON.stringify(arrival)); } catch { /* private mode: fine */ }
  // Keep the address clean, so a reload doesn't start sign-in again.
  window.history.replaceState({}, "", window.location.pathname + "#/");
}

function read(): Arrival | null {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return null;
    const a = JSON.parse(raw) as Arrival;
    if (Date.now() - a.at > FRESH_MS) { localStorage.removeItem(KEY); return null; }
    return a;
  } catch { return null; }
}

/** The sign-in part (Google, GitHub or an email), used once. */
export function takeSignIn(): Pick<Arrival, "start" | "email" | "signup"> | null {
  const a = read();
  if (!a || (!a.start && !a.email)) return null;
  try { localStorage.setItem(KEY, JSON.stringify({ ...a, start: undefined, email: undefined, signup: undefined })); } catch { /* fine */ }
  return { start: a.start, email: a.email, signup: a.signup };
}

/** The task to put in the message box, used once. */
export function takeTask(): string | null {
  const a = read();
  if (!a?.task) return null;
  try { localStorage.removeItem(KEY); } catch { /* fine */ }
  return a.task;
}
