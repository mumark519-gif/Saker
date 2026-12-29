// One place for product naming.
const env = ((import.meta as { env?: Record<string, string | undefined> }).env ?? {});

export const BRAND = {
  ai: "Saker",
  company: "Saker",
  name: "Saker Code",
  workName: "Saker Work",
  // Saker Work is deployed separately; set VITE_SAKER_WORK_URL per environment.
  workUrl: env.VITE_SAKER_WORK_URL || "https://work.saker.llc",
  // Legal entity and contact addresses, set per deployment.
  legalName: env.VITE_SAKER_LEGAL_NAME || "Saker",
  supportEmail: env.VITE_SAKER_SUPPORT_EMAIL || "support@saker.llc",
  privacyEmail: env.VITE_SAKER_PRIVACY_EMAIL || "privacy@saker.llc",
  securityEmail: env.VITE_SAKER_SECURITY_EMAIL || "security@saker.llc",
  legalUpdated: env.VITE_SAKER_LEGAL_UPDATED || "December 24, 2026",
  // Saker for desktop is published: downloads and "open in the desktop app" show unless VITE_SAKER_DESKTOP=off.
  desktopApp: env.VITE_SAKER_DESKTOP !== "off",
  // Off where Saker Code can't run tests in a sandbox (e.g. Railway): hides proof labels on agent runs.
  codeProofs: env.VITE_SAKER_CODE_PROOFS === "on",
  // Public social profiles, set per deployment. Empty ones are hidden.
  social: {
    x: env.VITE_SAKER_X_URL || "https://x.com/sakerllc",
    linkedin: env.VITE_SAKER_LINKEDIN_URL || "https://www.linkedin.com/in/saker-undefined-965aa2454/",
    instagram: env.VITE_SAKER_INSTAGRAM_URL || "https://www.instagram.com/saker.llc/",
    facebook: env.VITE_SAKER_FACEBOOK_URL || "",
    youtube: env.VITE_SAKER_YOUTUBE_URL || "https://www.youtube.com/@sakerllc",
  },
  // Backward-compatible aliases used by older components.
  sibling: "Saker Work",
  siblingUrl: env.VITE_SAKER_WORK_URL || "https://work.saker.llc",
} as const;

// How a plan code reads on screen. Accounts without a paid plan are on Free.
export function planLabel(plan: string | null | undefined, _trialActive?: boolean): string {
  if (!plan || plan === "free" || plan === "trial") return "Free";
  return plan[0].toUpperCase() + plan.slice(1);
}
