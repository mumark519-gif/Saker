# Saker Code desktop (Tauri 2)

Desktop is the full Cursor-shaped product surface:

- **Agents Window** (top / `/app`) — chats, cloud agents, models, customize
- **Saker Code IDE** — project/repo picker, Monaco, terminal, sidebar agent
- Same React UI as web; native I/O only through Tauri adapters

Web remains **Agents-first**. Saker Code IDE is available only in the desktop shell and uses native local-folder I/O and PTY.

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
$env:VITE_SAKER_SURFACE = "desktop"
npm install
npm run tauri dev
```

`VITE_SAKER_SURFACE=desktop` marks the shell so project rows open IDE and the project picker appears.

## Build installer

```powershell
cd apps/desktop
$env:VITE_SAKER_SURFACE = "desktop"
npm run tauri build
```

Artifacts: `src-tauri/target/release/bundle/` (NSIS/MSI when icons + toolchain succeed).

Code signing and auto-update are **not** claimed until certificates and an update endpoint are configured.
