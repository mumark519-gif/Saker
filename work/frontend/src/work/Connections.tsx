import { useEffect, useState } from "react";
import { useConfirm } from "./useConfirm";
import { BRAND } from "./brand";
import { when, workApi, type GoogleStatus } from "./api";

const ABILITIES: { id: string; label: string; detail: string }[] = [
  { id: "gmail.send", label: "Send email", detail: "Only after you approve the exact recipients, subject and text." },
  { id: "calendar.list", label: "See your calendar", detail: "Upcoming events in the time window a task needs." },
  { id: "calendar.create", label: "Create events", detail: "Only after you approve the exact title, time and guests." },
  { id: "drive.search", label: "Find Drive files", detail: "Files Saker created or you opened with Saker. File names and links only." },
  { id: "gmail.search", label: "Read email summaries", detail: "Sender, subject, date and a short preview. Available once your workspace turns on inbox access." },
];

const RESULT: Record<string, string> = {
  connected: "Google is connected. Saker can use it in your tasks now.",
  denied: "Google wasn't connected because the permission screen was closed or declined.",
  failed: "Google couldn't be connected. Start again; the link is valid for 10 minutes.",
};

export default function Connections() {
  const { confirm, element: confirmDialog } = useConfirm();
  const [google, setGoogle] = useState<GoogleStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const outcome = new URLSearchParams(window.location.hash.split("?")[1] ?? "").get("google");

  const load = () => workApi.google().then(setGoogle).catch(e => setError(e instanceof Error ? e.message : "Could not load connections."));
  useEffect(() => { void load(); }, []);

  async function connect() {
    setBusy(true); setError(null);
    try { window.location.assign((await workApi.connectGoogle()).authorize_url); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not start Google sign-in."); setBusy(false); }
  }
  async function disconnect() {
    if (!(await confirm("Disconnect Google?", { body: "Saker loses access right away. Running tasks that need Google stop at that step.", confirmLabel: "Disconnect", danger: true }))) return;
    setBusy(true);
    try { await workApi.disconnectGoogle(); await load(); } finally { setBusy(false); }
  }

  return (
    <div className="fw-page">
      {confirmDialog}
      <header className="fw-page-head"><h1>Connections</h1></header>
      <p className="fw-lede">Connect the accounts {BRAND.ai} may use in your tasks. Anything that sends or creates something always waits for your approval.</p>
      {outcome && RESULT[outcome] && <p className={`fw-banner ${outcome === "connected" ? "" : "fw-banner-error"}`} role="status">{RESULT[outcome]}</p>}
      {error && <p className="fw-banner fw-banner-error" role="alert">{error}</p>}
      <section className="fw-card fw-connection" aria-labelledby="google-title">
        <div className="fw-connection-head">
          <span className="fw-connection-logo" aria-hidden>G</span>
          <div>
            <h2 id="google-title">Google Workspace</h2>
            <p>{google?.connected ? `Connected as ${google.account}${google.connected_at ? `, ${when(google.connected_at)}` : ""}` : "Gmail, Google Calendar and Google Drive"}</p>
          </div>
          {google?.connected
            ? <button className="fw-btn" disabled={busy} onClick={() => void disconnect()}>Disconnect</button>
            : <button className="fw-btn fw-btn-primary" disabled={busy || google?.configured === false} onClick={() => void connect()}>
                {busy ? "Opening Google…" : "Connect Google"}</button>}
        </div>
        {google?.configured === false && (
          <p className="fw-connection-note">Google connections aren't available in this workspace yet. Contact your administrator or Saker support.</p>
        )}
        <ul className="fw-abilities">
          {ABILITIES.map(item => {
            const on = google?.connected && google.capabilities.includes(item.id);
            return (
              <li key={item.id} data-on={on || undefined}>
                <span className="fw-ability-dot" aria-hidden />
                <span><strong>{item.label}</strong><span>{item.detail}</span></span>
                {google?.connected && <em>{on ? "Allowed" : "Off"}</em>}
              </li>
            );
          })}
        </ul>
      </section>
    </div>
  );
}
