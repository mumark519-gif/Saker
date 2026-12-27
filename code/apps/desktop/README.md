# Saker for desktop (Tauri 2)

One app for everything, like Claude's desktop app:

- **Saker Work** is the home screen (it loads https://work.saker.llc in the window).
- **Saker Code** opens from the "Code" switch or `saker://code`: https://code.saker.llc loads in the same window,
  so its pages are always the newest version (like Claude's desktop app loading claude.ai). Only that site may call
  the app's commands (`src-tauri/capabilities/code.json`): the folder picker, native terminals and linked folders.
- **The editor** starts at `/app/ide` (the Editor button in Code's top bar, Ctrl/⌘+Shift+E): open a folder on this
  computer, clone a repository or start a project. Opening a folder links it to the account from inside the app
  (`src-tauri/src/connect.rs`, the same protocol as `saker-connect.mjs`), so the editor, chat and agents all work on
  the real files, and the terminal opens there natively (`src-tauri/src/pty.rs`). Linked folders reconnect at start.
- **Quick Entry**: Ctrl+Alt+Space (Option+Space on macOS) opens a small box over any app
  (`apps/web/public/quick-entry.html`). Enter starts a new task; it can also take a screenshot or open Code.
- **Tray**: Open, New task, Quick Entry, Screenshot into a new task, Start at sign-in, Quit.
  Closing the window keeps Saker running in the tray.
- **Screenshots** (Windows, macOS): captured to the clipboard and a new task opens, ready for Ctrl+V.
- **saker:// links**: `saker://new?q=…`, `saker://code`, `saker://run/<id>`, `saker://quick`. One instance only:
  opening Saker again brings the window forward.
- Remembers window size and position. Sign-in and "connect your account" pop-ups stay in the app; other links
  open in the default browser. Saker Work gets no app commands (only the bundled pages do).
- Builds: Windows 10/11 x64 and arm64, macOS (Apple silicon and Intel), Linux x64 and arm64.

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

GitHub Actions builds every platform: **Actions → Saker Desktop Release → Run workflow** for test builds (download them from the run's Artifacts), or push a tag like `v0.1.0` to get a draft GitHub Release with all installers attached.

- Set the repository variable `SAKER_API_URL` to Saker Code's public address so the app knows where its API is.
- The app signs in with a bearer token (sent as `Authorization`, and as a WebSocket subprotocol for the terminal), because its webview origin (`tauri://localhost`, `http://tauri.localhost`) can't use the API's cookies. The API allows those origins for CORS automatically.
- Builds are **unsigned** until certificates are added: Windows shows a SmartScreen warning ("More info → Run anyway") and macOS needs right-click → Open the first time. To sign: an Apple Developer account ($99/year) for macOS notarization, and a Windows code-signing certificate (an EV or OV certificate, or Azure Trusted Signing). Add them as Actions secrets and Tauri's signing settings.
- After publishing a release, set `VITE_SAKER_DESKTOP_RELEASES_URL` on the website so the Download page links to it.

Updates: the pages update by themselves. For the app itself, `src-tauri/src/update.rs` checks the latest published
GitHub release at start and every 4 hours and asks once per version (Download, or the Store's updates page in the
Microsoft Store version); Code's top bar also shows "Update to x.y.z". Publish each release (not just a draft) so it's
seen, and bump the version in `package.json`, `src-tauri/tauri.conf.json` and `src-tauri/Cargo.toml`.

**Updating by itself.** With the Actions secret `TAURI_SIGNING_PRIVATE_KEY` set (the contents of `saker-updater.key`, no
password), release builds are signed for updates: the app downloads a new version in the background and offers
"Relaunch to update". The matching public key is in `.github/workflows/code-desktop.yml`. Keep a copy of the private
key somewhere safe and private: installed apps only accept updates signed with it, so if it's lost, everyone has to
download the app again by hand. The first signed version still has to be installed by hand; updates work from then on.
This is separate from the Windows and Apple certificates above, and the Microsoft Store version updates through the Store.

## Microsoft Store (MSIX)

`.github/workflows/windows-store.yml` builds the app for x64 and arm64, packs each MSIX (`msix/AppxManifest.xml`,
`msix/make-msix.ps1 -Arch`) and joins them into `Saker.msixbundle` (`msix/make-msixbundle.ps1`). The manifest also
declares the `saker://` protocol and a startup task ("start at sign-in", off until the person turns it on in
Settings → Apps → Startup; the tray item opens that page in the Store version).
The Store signs it after certification, so there's no certificate to buy, and registration for individual
developers is free.

1. partner.microsoft.com → Apps and games → New product → **MSIX or PWA app** → reserve the name "Saker".
2. Product identity: copy Package/Identity/Name, Publisher and Publisher display name into the repository variables
   `MSSTORE_IDENTITY_NAME`, `MSSTORE_PUBLISHER`, `MSSTORE_PUBLISHER_NAME`, then run the workflow.
3. Upload `Saker.msixbundle`. Pricing: free. Because Saker sells plans with Paddle, tick the box that says the app uses
   a third-party purchase API (non-game apps may).
4. Certification notes: "Win32 app (Tauri, WebView2). runFullTrust is needed to open local project folders and run a terminal."
