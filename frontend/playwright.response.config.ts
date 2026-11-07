import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests/e2e",
  testMatch: "response.spec.ts",
  workers: 1,
  reporter: "line",
  expect: { timeout: 15_000 },
  use: {
    baseURL: "http://127.0.0.1:5184",
    channel: "msedge",
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
  webServer: [
    {
      command: "..\\.venv\\Scripts\\python.exe -u ..\\tests\\fixtures\\run_response_qa.py",
      url: "http://127.0.0.1:8014/system/health",
      reuseExistingServer: false,
      // Cold imports and isolated schema setup reached a healthy HTTP 200 at the
      // former 120s boundary on Windows. Allow startup headroom, not weaker tests.
      timeout: 240_000,
    },
    {
      command: "npm run build && npm run preview -- --host 127.0.0.1 --port 5184 --strictPort",
      env: { VITE_BACKEND_URL: "http://127.0.0.1:8014" },
      url: "http://127.0.0.1:5184",
      reuseExistingServer: false,
      timeout: 180_000,
    },
  ],
});
