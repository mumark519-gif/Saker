# Falcon desktop client (web shell)

This Vite/React client signs in to the canonical Falcon account and displays the same Hub/Work Runs as the web app. It supports MFA, Run creation, persisted steps, scoped Decisions and Proof inspection. The access token is held only in window memory; sign-out calls Falcon's server-side session revocation endpoint when connected. Expired/revoked sessions clear the local view.

Set `VITE_FALCON_API_URL` to the backend origin and run `npm install && npm run dev`. A native Tauri/Electron wrapper, OS permissions, local file/terminal bridge, signed installers and platform acceptance are **not implemented**; this is not yet a production desktop release.
