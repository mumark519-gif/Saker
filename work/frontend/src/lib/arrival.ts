// Arriving from saker.llc: "Continue with Google", an email typed on the homepage, or "Try it in Saker" with a task.
// Read once at load (before sign-in can move the page away) and kept until it's used.
const KEY = "saker_arrival";
const FRESH_MS = 60 * 60 * 1000;

// attach=photo comes from the Android widget's camera button: the message box offers a photo in one tap.
// attach=shared: photos or files shared to Saker from another app (kept by the service worker for the message box).
export type Arrival = { start?: "google" | "github"; email?: string; signup?: boolean; task?: string; attach?: "photo" | "shared"; at: number };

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
    attach: p.get("attach") === "photo" || p.get("attach") === "shared" ? p.get("attach") as "photo" | "shared" : undefined,
    at: Date.now(),
  };
  if (!arrival.start && !arrival.email && !arrival.task && !arrival.attach) return;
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

function keepRest(a: Arrival, without: keyof Arrival) {
  const rest = { ...a, [without]: undefined };
  try {
    if (rest.start || rest.email || rest.task || rest.attach) localStorage.setItem(KEY, JSON.stringify(rest));
    else localStorage.removeItem(KEY);
  } catch { /* fine */ }
}

/** The task to put in the message box, used once. */
export function takeTask(): string | null {
  const a = read();
  if (!a?.task) return null;
  keepRest(a, "task");
  return a.task;
}

/** "photo" from the Android widget's camera button, or "shared" for files shared from another app; used once. */
export function takeAttach(): "photo" | "shared" | null {
  const a = read();
  if (!a?.attach) return null;
  keepRest(a, "attach");
  return a.attach;
}

/** Put a task in the message box on the home screen (used by "Ideas to try" in the library). Nothing is sent. */
export function queueTask(task: string): void {
  const a = read() ?? { at: Date.now() };
  try { localStorage.setItem(KEY, JSON.stringify({ ...a, task: task.slice(0, 4000), at: Date.now() })); } catch { /* fine */ }
}

/** The files shared to Saker from another app (Android share sheet), taken once. */
export async function takeSharedFiles(): Promise<File[]> {
  if (typeof caches === "undefined") return [];
  try {
    const cache = await caches.open("saker-shared");
    const keys = await cache.keys();
    const files: File[] = [];
    for (const key of [...keys].sort((a, b) => a.url.localeCompare(b.url))) {
      const res = await cache.match(key);
      if (!res) continue;
      const blob = await res.blob();
      const name = decodeURIComponent(res.headers.get("X-Name") || "shared-file");
      files.push(new File([blob], name, { type: res.headers.get("Content-Type") || blob.type }));
      await cache.delete(key);
    }
    return files;
  } catch { return []; }
}
