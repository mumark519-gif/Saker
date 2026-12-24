import { useOnReturn } from "../lib/onReturn";
import { useEffect, useState } from "react";
import BrandIcon from "../components/BrandIcon";
import { CONNECTOR_APPS, groupConnectorApps } from "../lib/connectors";
import { handoffToCode } from "../lib/api";
import { useConfirm } from "./useConfirm";
import { BRAND } from "./brand";
import { when, workApi, type GoogleStatus } from "./api";

const ABILITIES: { id: string; label: string; detail: string }[] = [
  { id: "gmail.send", label: "Send email", detail: "Only after you approve the exact recipients, subject and text." },
  { id: "calendar.list", label: "See your calendar", detail: "Upcoming events in the time window a task needs." },
  { id: "calendar.create", label: "Create events", detail: "Only after you approve the exact title, time and guests." },
  { id: "drive.read", label: "Read Drive files", detail: "Files Saker created or you opened with Saker, when a task needs one." },
  { id: "gmail.read", label: "Read your email", detail: "Only the conversations and attachments a task needs. Saker never sends, deletes or changes anything by reading." },
];

const RESULT: Record<string, string> = {
  connected: "Google is connected. Saker can use it in your tasks now.",
  denied: "Google wasn't connected because the permission screen was closed or declined.",
  failed: "Google couldn't be connected. Start again; the link is valid for 10 minutes.",
};

/** Drive access covers every file once inbox access is on for this server; until then only Saker's own files. */
const ALL_DRIVE = "The files a task needs from your Drive.";

export default function Connections({ embedded = false }: { embedded?: boolean }) {
  const [servers, setServers] = useState<string[] | null>(null);
  const [opening, setOpening] = useState<string | null>(null);
  const [appQuery, setAppQuery] = useState("");
  useEffect(() => { workApi.toolServers().then(r => setServers(r.servers.map(x => x.name))).catch(() => setServers([])); }, []);
  // Apps sign in through Saker Code, which keeps the keys; both products can then use them.
  async function connectApp(id: string) {
    setOpening(id);
    const path = `/app/customize/tools?connect=${encodeURIComponent(id)}&from=saker`;
    try { window.location.assign(await handoffToCode(path)); }
    catch { window.location.assign(`${BRAND.codeUrl.replace(/\/$/, "")}${path}`); }
  }
  const { confirm, element: confirmDialog } = useConfirm();
  const [google, setGoogle] = useState<GoogleStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useOnReturn(() => { setOpening(null); setBusy(false); void load(); });
  const outcome = new URLSearchParams(window.location.hash.split("?")[1] ?? "").get("google");

  const load = () => workApi.google().then(setGoogle).catch(e => setError(e instanceof Error ? e.message : "Could not load connections."));
  useEffect(() => { void load(); }, []);
  useEffect(() => { // connected from a task's Connect card: go back to that task
    if (outcome !== "connected") return;
    let back: string | null = null;
    try { back = sessionStorage.getItem("saker_after_connect"); sessionStorage.removeItem("saker_after_connect"); } catch { /* none */ }
    if (back && back.startsWith("#/run/")) window.location.hash = back.slice(1);
  }, [outcome]);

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

  const canAllowMore = Boolean(google?.connected && ABILITIES.some(a => google.available?.includes(a.id) && !google.capabilities.includes(a.id)));

  return (
    <div className={embedded ? "sk-embedded" : "fw-page"}>
      {confirmDialog}
      {!embedded && <header className="fw-page-head"><h1>Connections</h1></header>}
      <p className="fw-lede">Connect the accounts {BRAND.ai} may use in your tasks. Anything that sends or creates something always waits for your approval.</p>
      {outcome && RESULT[outcome] && <p className={`fw-banner ${outcome === "connected" ? "" : "fw-banner-error"}`} role="status">{RESULT[outcome]}</p>}
      {error && <p className="fw-banner fw-banner-error" role="alert">{error}</p>}
      <section className="fw-card fw-connection" aria-labelledby="google-title">
        <div className="fw-connection-head">
          <span className="sk-app-icon" aria-hidden><BrandIcon brand="google" size={22} /></span>
          <div>
            <h2 id="google-title">Google Workspace <span className="sk-app-subicons" aria-hidden>
              <BrandIcon brand="gmail" size={14} /><BrandIcon brand="calendar" size={14} /><BrandIcon brand="drive" size={14} /></span></h2>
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
        {canAllowMore && (
          <div className="fw-connection-note fw-connection-more">
            <span>{BRAND.ai} can do more with Google now. Reconnect to choose what to allow.</span>
            <button className="fw-btn fw-btn-small" disabled={busy} onClick={() => void connect()}>{busy ? "Opening Google…" : "Reconnect Google"}</button>
          </div>
        )}
        <ul className="fw-abilities">
          {ABILITIES.map(item => {
            const on = google?.connected && google.capabilities.includes(item.id);
            const possible = google?.available?.includes(item.id) ?? true;
            const detail = item.id === "drive.read" && google?.available?.includes("gmail.read") ? ALL_DRIVE : item.detail;
            return (
              <li key={item.id} data-on={on || undefined}>
                <span className="fw-ability-dot" aria-hidden />
                <span><strong>{item.label}</strong><span>{detail}</span></span>
                {google && (google.connected || !possible) && <em>{on ? "Allowed" : possible ? "Off" : "Not available yet"}</em>}
              </li>
            );
          })}
        </ul>
      </section>
      <section aria-labelledby="apps-title" className="sk-apps">
        <div className="sk-apps-head">
          <h2 id="apps-title" className="fw-section-title">Apps</h2>
          <p>Sign in once and {BRAND.ai} can use the app in any task. Looking things up runs on its own; anything that changes data waits for your OK.</p>
        </div>
        <input className="sk-apps-search" type="search" value={appQuery} onChange={e => setAppQuery(e.target.value)}
          placeholder={`Search ${CONNECTOR_APPS.length} apps, like Shopify or Vercel`} aria-label="Search apps" />
        {groupConnectorApps(appQuery).map(({ category, apps }) => (
          <div key={category} className="sk-apps-section">
            <h3 className="sk-apps-category">{category}</h3>
            <ul className="sk-apps-grid">
              {apps.map(app => {
                const connected = servers?.some(name => name === app.id);
                return (
                  <li key={app.id} className="sk-app-card">
                    <span className="sk-app-icon" aria-hidden><BrandIcon brand={app.brand} size={22} /></span>
                    <span className="sk-app-main"><strong>{app.name}</strong><small>{app.blurb}</small>
                      {app.note && !connected && <small className="sk-app-note">{app.note}</small>}</span>
                    {connected
                      ? <span className="sk-app-on">Connected</span>
                      : <button className="fw-btn fw-btn-small" disabled={opening === app.id} onClick={() => void connectApp(app.id)}>
                          {opening === app.id ? "Opening…" : "Connect"}</button>}
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
        {groupConnectorApps(appQuery).length === 0 && <p className="sk-apps-more">No app matches that.</p>}
        <p className="sk-apps-more">Need something else? Add any MCP server under <a href={`${BRAND.codeUrl.replace(/\/$/, "")}/app/customize/tools`}>Tool servers</a>.</p>
      </section>
    </div>
  );
}
