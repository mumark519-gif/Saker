import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import type { Plugin } from "vite";
import { PUBLIC_PAGES, renderPageShell } from "./src/lib/siteMeta";

// Each public page gets its own copy of the app shell (pricing.html, work.html…) with its title, description,
// canonical address and link-preview tags already in place, plus a readable fallback for anything that doesn't run
// JavaScript. nginx serves /pricing from pricing.html; the app then takes over as usual.
function publicPageShells(): Plugin {
  let outDir = "dist";
  return {
    name: "saker-public-page-shells",
    apply: "build",
    configResolved(config) { outDir = resolve(config.root, config.build.outDir); },
    writeBundle() {
      const indexPath = resolve(outDir, "index.html");
      const shell = readFileSync(indexPath, "utf8");
      for (const path of Object.keys(PUBLIC_PAGES)) {
        writeFileSync(path === "/" ? indexPath : resolve(outDir, `${path.slice(1)}.html`), renderPageShell(shell, path));
      }
    },
  };
}

export default defineConfig({
  plugins: [react(), publicPageShells()],
  // monaco-vim asks for Monaco's files by their old addresses.
  resolve: { alias: [{ find: /^monaco-editor\/esm\/vs\/(.*)$/, replacement: "monaco-editor/$1" }] },
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      "/api": { target: "http://127.0.0.1:8000", changeOrigin: true, ws: true },
      "/health": "http://127.0.0.1:8000",
      "/ready": "http://127.0.0.1:8000",
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    exclude: ["e2e/**", "node_modules/**"],
  },
});
