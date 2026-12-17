import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

// Each build has an id. The app compares it with /version.json now and then, and offers a reload when a newer
// Saker is out (open tabs otherwise keep the old version until someone reloads).
const buildId = process.env.SAKER_BUILD_ID || process.env.RAILWAY_GIT_COMMIT_SHA || `${Date.now()}`;
const versionFile: Plugin = {
  name: "saker-version",
  generateBundle() {
    this.emitFile({ type: "asset", fileName: "version.json", source: JSON.stringify({ build: buildId }) });
  },
};

// The backend already normalizes /api/* to its internal routes. Preserve that
// prefix in both development and production-preview proxies so auth
// and Work requests follow the same path as a deployed reverse proxy.
const backendTarget = process.env.VITE_BACKEND_URL || "http://127.0.0.1:8000";
export default defineConfig({
  plugins: [react(), versionFile],
  define: { __SAKER_BUILD__: JSON.stringify(buildId) },
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: backendTarget,
        changeOrigin: true,
      },
    },
  },
  preview: {
    port: 4174,
    proxy: { "/api": { target: backendTarget, changeOrigin: true } },
  },
});
