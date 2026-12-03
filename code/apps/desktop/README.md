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

## Releases

GitHub Actions builds every platform: **Actions → Saker Code Desktop Release → Run workflow** for test builds (download them from the run's Artifacts), or push a tag like `v0.1.0` to get a draft GitHub Release with all installers attached.

- Set the repository variable `SAKER_API_URL` to Saker Code's public address so the app knows where its API is.
- The app signs in with a bearer token (sent as `Authorization`, and as a WebSocket subprotocol for the terminal), because its webview origin (`tauri://localhost`, `http://tauri.localhost`) can't use the API's cookies. The API allows those origins for CORS automatically.
- Builds are **unsigned** until certificates are added: Windows shows a SmartScreen warning ("More info → Run anyway") and macOS needs right-click → Open the first time. To sign: an Apple Developer account ($99/year) for macOS notarization, and a Windows code-signing certificate (an EV or OV certificate, or Azure Trusted Signing). Add them as Actions secrets and Tauri's signing settings.
- After publishing a release, set `VITE_SAKER_DESKTOP_RELEASES_URL` on the website so the Download page links to it.

Auto-update isn't set up yet.
