// Saker's Android app (Google Play) opens this site with ?app=android. Google Play requires its own billing for
// anything bought inside an app, so in the app Saker never shows plans, prices or checkout: people with a plan just
// sign in and use it. Keep this file the same in work/frontend and code/apps/web.

const KEY = "saker_store_app";

function detect(): string | null {
  if (typeof window === "undefined") return null;
  try {
    const flag = new URLSearchParams(window.location.search).get("app");
    if (flag === "android") localStorage.setItem(KEY, "android");
    else if (document.referrer.startsWith("android-app://")) localStorage.setItem(KEY, "android");
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

const found = detect();

/** True inside the Google Play app: hide plans, prices and checkout. */
export function inStoreApp(): boolean {
  return found === "android";
}

/** Add the app marker to a link into the other Saker site, so it knows too. */
export function withStoreApp(url: string): string {
  if (!inStoreApp()) return url;
  return `${url}${url.includes("?") ? "&" : "?"}app=android`;
}

export const STORE_APP_PLAN_NOTE = "Plans can't be changed in the Android app.";
