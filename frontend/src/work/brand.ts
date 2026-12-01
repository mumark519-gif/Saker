// One place for product naming, so a trademark change is a one-line edit.
export const BRAND = {
  family: "Falcon",
  workName: "Falcon Work",
  buildName: "Falcon Build",
  // Falcon Build is deployed separately; set VITE_FALCON_BUILD_URL per environment.
  buildUrl: ((import.meta as any).env?.VITE_FALCON_BUILD_URL as string | undefined) || "https://build.falcon.ai",
  modes: {
    autonomous: { label: "Work for me", short: "For me", explain: "Falcon plans and finishes the task. It only stops for decisions that need you." },
    together: { label: "Work with me", short: "With me", explain: "Falcon shows each step before it runs. Approve, steer, or take over at any point." },
  },
} as const;
