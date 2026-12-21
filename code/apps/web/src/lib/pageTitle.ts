import { useEffect } from "react";
import { DEFAULT_DESCRIPTION, PRIVATE_TITLES, PUBLIC_PAGES, SITE_ORIGIN, normalizePath } from "./siteMeta";

export { SITE_ORIGIN };

const SITE: Record<string, string> = {
  ...Object.fromEntries(Object.entries(PUBLIC_PAGES).map(([path, page]) => [path, page.title])),
  ...PRIVATE_TITLES,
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

// The one address search engines should list is on saker.llc (SITE_ORIGIN): saker.llc and code.saker.llc serve the
// same pages, so every copy points there. Public pages are listed in siteMeta.ts.

/** What search engines should do with a path: list it under its own address, or leave it out. */
export function searchMeta(pathname: string): { canonical: string | null; noindex: boolean } {
  const path = normalizePath(pathname);
  if (Object.hasOwn(PUBLIC_PAGES, path)) return { canonical: SITE_ORIGIN + path, noindex: false };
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
  const page = Object.hasOwn(PUBLIC_PAGES, normalizePath(pathname)) ? PUBLIC_PAGES[normalizePath(pathname)] : undefined;
  const description = page?.description ?? DEFAULT_DESCRIPTION;
  const meta = (attr: "name" | "property", key: string) => () => { const m = document.createElement("meta"); m.setAttribute(attr, key); return m; };
  setHeadTag('meta[name="description"]', meta("name", "description"), "content", description);
  setHeadTag('meta[property="og:description"]', meta("property", "og:description"), "content", description);
  setHeadTag('meta[property="og:title"]', meta("property", "og:title"), "content", page?.title ?? PUBLIC_PAGES["/"].title);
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
    document.title = SITE[normalizePath(pathname)] || "Page not found · Saker";
  }, [pathname, override]);
}
