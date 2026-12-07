import { useEffect } from "react";

const SITE: Record<string, string> = {
  "/": "Saker: AI that hands back finished, proven work",
  "/work": "Saker Work",
  "/code": "Saker Code",
  "/pricing": "Pricing · Saker",
  "/checkout": "Checkout · Saker",
  "/download": "Download · Saker Code",
  "/enterprise": "Enterprise · Saker",
  "/security": "Security · Saker",
  "/privacy": "Privacy policy · Saker",
  "/terms": "Terms of service · Saker",
  "/acceptable-use": "Acceptable use · Saker",
  "/subprocessors": "Subprocessors · Saker",
  "/documentation": "Documentation · Saker",
  "/changelog": "Changelog · Saker",
  "/status": "Status · Saker",
  "/contact": "Contact · Saker",
  "/login": "Sign in · Saker Code",
  "/signup": "Create your account · Saker",
  "/reset-password": "Reset your password · Saker",
  "/verify-email": "Verify your email · Saker",
};

const APP: [RegExp, string][] = [
  [/^\/app\/agents/, "Agents"],
  [/^\/app\/projects/, "Projects"],
  [/^\/app\/automations/, "Automations"],
  [/^\/app\/customize/, "Skills and tools"],
  [/^\/app\/models/, "Models"],
  [/^\/app\/(usage|billing)/, "Usage and billing"],
  [/^\/app\/settings\/plans/, "Plans and billing"],
  [/^\/app\/settings\/usage/, "Usage"],
  [/^\/app\/settings/, "Settings"],
];

/** Sets the browser tab title from the current path. */
export function usePageTitle(pathname: string, override?: string | null) {
  useEffect(() => {
    if (override) { document.title = override; return; }
    if (pathname.startsWith("/app")) {
      const hit = APP.find(([re]) => re.test(pathname));
      document.title = hit ? `${hit[1]} · Saker Code` : "Saker Code";
      return;
    }
    document.title = SITE[pathname] || "Page not found · Saker";
  }, [pathname, override]);
}
