// One place for product naming. The AI is Saker; the company is Falcon.
const env = ((import.meta as { env?: Record<string, string | undefined> }).env ?? {});

export const BRAND = {
  ai: "Saker",
  company: "Falcon",
  name: "Saker Code",
  workName: "Saker Work",
  // Saker Work is deployed separately; set VITE_SAKER_WORK_URL per environment.
  workUrl: env.VITE_SAKER_WORK_URL || "https://work.saker.ai",
  // Backward-compatible aliases used by older components.
  sibling: "Saker Work",
  siblingUrl: env.VITE_SAKER_WORK_URL || "https://work.saker.ai",
} as const;
