// One place for product naming.
const env = ((import.meta as any).env ?? {}) as Record<string, string | undefined>;

export const BRAND = {
  ai: "Saker",
  company: "Saker",
  workName: "Saker Work",
  codeName: "Saker Code",
  // Saker Code is deployed separately; set VITE_SAKER_CODE_URL per environment.
  codeUrl: env.VITE_SAKER_CODE_URL || "https://code.saker.llc",
  siteUrl: env.VITE_SAKER_SITE_URL || "https://saker.llc",
  modes: {
    autonomous: { label: "Auto", explain: "Saker works on its own. It asks before anything that publishes, sends, pays or changes your apps." },
    together: { label: "Ask first", explain: "Saker checks with you before every change. Approve it, steer it, or stop it." },
  },
} as const;

// How a plan code reads on screen. "free" means no plan: the trial ended and none was chosen.
export function planLabel(plan: string | null | undefined): string {
  if (!plan || plan === "free") return "No plan";
  if (plan === "trial") return "Trial";
  if (plan === "business") return "Team";
  return plan[0].toUpperCase() + plan.slice(1);
}
