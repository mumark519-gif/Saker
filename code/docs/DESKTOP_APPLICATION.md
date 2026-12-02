# Saker Code — Desktop Application

## Stack

- **Tauri 2** + shared Vite/React frontend (`apps/web`)
- Platform adapters in `apps/desktop/src-tauri`

## Native capabilities (Windows first)

| Capability | Status target |
|---|---|
| Open local folder | Implemented via Tauri command + allowlisted paths |
| Read/write files | Implemented with path sandbox under opened root |
| Native dialogs | `rfd` / Tauri dialog plugin |
| Secure token storage | OS keyring via Tauri plugin (when configured) |
| Integrated terminal | PARTIAL — host PTY deferred; cloud sandbox remains primary for untrusted code |
| Auto-update / code signing | BLOCKED until certificates + update endpoint configured |

## Builds

```powershell
cd apps/desktop
npm install
npm run tauri build
```

Installer artifacts land under `apps/desktop/src-tauri/target/release/bundle/` when the Rust toolchain and WebView2 are available.
