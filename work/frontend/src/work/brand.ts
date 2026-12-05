// One place for product naming. The AI is Saker; the company is Falcon.
const env = ((import.meta as any).env ?? {}) as Record<string, string | undefined>;

export const BRAND = {
  ai: "Saker",
  company: "Falcon",
  workName: "Saker Work",
  codeName: "Saker Code",
  // Saker Code is deployed separately; set VITE_SAKER_CODE_URL per environment.
  codeUrl: env.VITE_SAKER_CODE_URL || "https://code.saker.llc",
  siteUrl: env.VITE_SAKER_SITE_URL || "https://saker.llc",
  modes: {
    autonomous: { label: "Work", explain: "Saker plans the task and finishes it. It only stops for decisions that need you." },
    together: { label: "Cowork", explain: "Saker shows each step before it runs. Approve it, steer it, or take over at any point." },
  },
} as const;
