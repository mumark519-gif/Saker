# Kernel AI Desktop (Tauri 2)

Windows-first native shell over the shared `apps/web` React UI.

## Prerequisites

- Rust toolchain (`rustup`)
- WebView2 (Windows)
- Node.js

## Develop

```powershell
cd apps/web
npm run dev
```

```powershell
cd apps/desktop
npm install
npm run tauri dev
```

## Build installer

```powershell
cd apps/desktop
npm run tauri build
```

Artifacts: `src-tauri/target/release/bundle/` (NSIS/MSI when icons + toolchain succeed).

Code signing and auto-update are **not** claimed until certificates and an update endpoint are configured.
