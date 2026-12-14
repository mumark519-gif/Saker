import { useEffect } from "react";

const SITE: Record<string, string> = {
  "/": "Saker: the AI that does the work for you",
  "/work": "Saker Work",
  "/code": "Saker Code",
  "/pricing": "Pricing · Saker",
  "/checkout": "Checkout · Saker",
  "/download": "Download · Saker Code",
  "/enterprise": "Enterprise · Saker",
  "/security": "Security · Saker",
  "/privacy": "Privacy policy · Saker",
  "/terms": "Terms of service · Saker",
  "/refunds": "Refund policy · Saker",
  "/acceptable-use": "Acceptable use · Saker",
  "/subprocessors": "Subprocessors · Saker",
  "/documentation": "Documentation · Saker",
  "/changelog": "Changelog · Saker",
  "/status": "Status · Saker",
  "/contact": "Contact · Saker",
  "/login": "Sign in · Saker",
  "/signup": "Create your account · Saker",
  "/reset-password": "Reset your password · Saker",
  "/verify-email": "Verify your email · Saker",
};

const APP: [RegExp, string][] = [
  [/^\/app\/agents/, "Agents"],
  [/^\/app\/projects/, "Projects"],
  [/^\/app\/automations/, "Automations"],
  [/^\/app\/customize/, "Customize"],
  [/^\/app\/models/, "Models"],
  [/^\/app\/(usage|billing)/, "Usage and billing"],
  [/^\/app\/settings\/plans/, "Plans and billing"],
  [/^\/app\/settings\/usage/, "Usage"],
  [/^\/app\/settings/, "Settings"],
];

// The one address search engines should list. saker.llc and code.saker.llc serve the same
// pages, so every copy points here.
export const SITE_ORIGIN = "https://saker.llc";

// Public pages that belong in search results (keep in step with public/sitemap.xml).
const INDEXABLE = new Set([
  "/", "/work", "/code", "/pricing", "/download", "/enterprise", "/security", "/privacy", "/terms",
  "/refunds", "/acceptable-use", "/subprocessors", "/documentation", "/changelog", "/status", "/contact",
]);

/** What search engines should do with a path: list it under its own address, or leave it out. */
export function searchMeta(pathname: string): { canonical: string | null; noindex: boolean } {
  const path = pathname.length > 1 ? pathname.replace(/\/+$/, "") : pathname;
  if (INDEXABLE.has(path)) return { canonical: SITE_ORIGIN + path, noindex: false };
  // Sign-in, checkout, shared chats, the app and "page not found" stay out of search.
  return { canonical: null, noindex: true };
}

function setHeadTag(selector: string, make: () => HTMLElement, attr: string, value: string | null) {
  let el = document.head.querySelector<HTMLElement>(selector);
  if (value === null) { el?.remove(); return; }
  if (!el) { el = make(); document.head.appendChild(el); }
  el.setAttribute(attr, value);
}

/** Points the canonical link and og:url at this page, and marks pages that shouldn't be listed. */
export function applySearchMeta(pathname: string) {
  const { canonical, noindex } = searchMeta(pathname);
  setHeadTag('link[rel="canonical"]', () => Object.assign(document.createElement("link"), { rel: "canonical" }), "href", canonical);
  setHeadTag('meta[property="og:url"]', () => { const m = document.createElement("meta"); m.setAttribute("property", "og:url"); return m; }, "content", canonical);
  setHeadTag('meta[name="robots"]', () => Object.assign(document.createElement("meta"), { name: "robots" }), "content", noindex ? "noindex" : null);
}

/** Sets the browser tab title from the current path, and the page's search tags. */
export function usePageTitle(pathname: string, override?: string | null) {
  useEffect(() => { applySearchMeta(pathname); }, [pathname]);
  useEffect(() => {
    if (override) { document.title = override; return; }
    if (pathname.startsWith("/app")) {
      const hit = APP.find(([re]) => re.test(pathname));
      document.title = hit ? `${hit[1]} · Saker Code` : "Saker Code";
      return;
    }
    document.title = SITE[pathname.length > 1 ? pathname.replace(/\/+$/, "") : pathname] || "Page not found · Saker";
  }, [pathname, override]);
}
