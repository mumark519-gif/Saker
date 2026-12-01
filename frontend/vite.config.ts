import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The backend already normalizes /api/* to its internal routes. Preserve that
// prefix in both development and production-preview proxies so auth
// and Work requests follow the same path as a deployed reverse proxy.
const backendTarget = process.env.VITE_BACKEND_URL || "http://127.0.0.1:8000";
export default defineConfig({
  plugins: [react()],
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
