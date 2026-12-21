// One Saker sign-in for Saker Work and Saker Code.
//
// People always sign in here, on the Saker Work sign-in screen. Saker Code sends
// them to  #/continue/code?next=/app  and, once signed in, Saker Work hands them
// back with a one-time link. Links from Code arrive as  #/handoff?token=…  and
// signing out of either app arrives as  #/signout?from=code.

export type Incoming =
  | { kind: "handoff"; token: string }
  | { kind: "continue"; next: string; mode: "login" | "register" }
  | { kind: "signout"; from: string }
  | { kind: "desktop"; state: string }
  | null;

const PENDING_KEY = "saker_continue_to_code";

export function readIncoming(hash = window.location.hash): Incoming {
  const [path, query = ""] = hash.replace(/^#/, "").split("?");
  const params = new URLSearchParams(query);
  if (path === "/handoff" && params.get("token")) return { kind: "handoff", token: params.get("token")! };
  if (path === "/continue/code") {
    const next = params.get("next") || "/app";
    return {
      kind: "continue",
      next: next.startsWith("/") && !next.startsWith("//") ? next : "/app",
      mode: params.get("mode") === "register" ? "register" : "login",
    };
  }
  if (path === "/signout") return { kind: "signout", from: params.get("from") || "" };
  // Saker for desktop opened the browser to sign in.
  if (path === "/desktop-signin" && /^[A-Za-z0-9_-]{16,128}$/.test(params.get("state") || "")) return { kind: "desktop", state: params.get("state")! };
  return null;
}

export function clearIncoming() {
  window.history.replaceState({}, "", `${window.location.pathname}#/`);
}

// Kept in session storage so it survives the round trip through Google or GitHub.
export function savePendingCode(next: string) {
  sessionStorage.setItem(PENDING_KEY, next);
}

export function takePendingCode(): string | null {
  const next = sessionStorage.getItem(PENDING_KEY);
  sessionStorage.removeItem(PENDING_KEY);
  return next;
}

export function hasPendingCode() {
  return sessionStorage.getItem(PENDING_KEY) !== null;
}

// In production both apps sign out together. Local development often runs Work alone.
export const sharedSignIn = Boolean((import.meta as any).env?.PROD) && (import.meta as any).env?.VITE_SAKER_SHARED_SIGNIN !== "false";

const DESKTOP_KEY = "saker_desktop_signin";
// Survives the trip through Google or GitHub, like the Code hand-off above.
export function savePendingDesktop(state: string) { sessionStorage.setItem(DESKTOP_KEY, state); }
export function peekPendingDesktop(): string | null { return sessionStorage.getItem(DESKTOP_KEY); }
export function clearPendingDesktop() { sessionStorage.removeItem(DESKTOP_KEY); }
