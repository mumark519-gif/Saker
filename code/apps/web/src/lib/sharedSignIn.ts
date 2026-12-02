// One Saker sign-in for Saker Work and Saker Code.
//
// Everyone signs in on the Saker sign-in screen (served by Saker Work, with Google,
// GitHub and email). Saker Work then hands them back here with a one-time link,
// which /auth/continue exchanges for a Saker Code session.
import { BRAND } from "../brand";
import { api } from "./api";

const env = ((import.meta as any).env ?? {}) as Record<string, string | boolean | undefined>;

// On in production builds. Local development can run Code alone with its own email sign-in;
// set VITE_SAKER_SHARED_SIGNIN=true to try the shared flow locally.
// The desktop app keeps its own sign-in until it has a browser-based flow that returns to the app.
const inDesktopApp = typeof window !== "undefined" && Boolean((window as any).__TAURI_INTERNALS__ || (window as any).__TAURI__);
export const sharedSignIn = !inDesktopApp &&
  (env.VITE_SAKER_SHARED_SIGNIN === "true" || (Boolean(env.PROD) && env.VITE_SAKER_SHARED_SIGNIN !== "false"));

export function safeNext(next: string | null | undefined) {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : "/app";
}

export function signInUrl(next = "/app", mode: "login" | "register" = "login") {
  const params = new URLSearchParams({ next: safeNext(next) });
  if (mode === "register") params.set("mode", "register");
  return `${BRAND.workUrl.replace(/\/$/, "")}/#/continue/code?${params.toString()}`;
}

export function signOutEverywhereUrl() {
  return `${BRAND.workUrl.replace(/\/$/, "")}/#/signout?from=code`;
}

/** Open Saker Work already signed in; falls back to the plain address. */
export async function openWork() {
  try {
    const { url } = await api.handoffToWork();
    window.location.assign(url);
  } catch {
    window.location.assign(BRAND.workUrl);
  }
}
