import { defineConfig, devices } from "@playwright/test";

const WEB = process.env.KERNEL_WEB_URL || "http://127.0.0.1:5173";
const API = process.env.KERNEL_API_URL || "http://127.0.0.1:8000";

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  fullyParallel: false,
  retries: 0,
  use: {
    baseURL: WEB,
    trace: "on-first-retry",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  metadata: { api: API },
});
