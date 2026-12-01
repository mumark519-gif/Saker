// One place for product naming, so a trademark change is a one-line edit.
export const BRAND = {
  family: "Falcon",
  name: "Falcon Build",
  sibling: "Falcon Work",
  // Falcon Work is deployed separately; set VITE_FALCON_WORK_URL per environment.
  siblingUrl: ((import.meta as { env?: Record<string, string> }).env?.VITE_FALCON_WORK_URL) || "https://work.falcon.ai",
} as const;
