import { useEffect, useRef, useState } from "react";
import { resendVerification, workRequest } from "../lib/api";
import { showChosen } from "../lib/showChosen";
import { pushState, testPush, turnOffPush, turnOnPush, type PushState } from "./pushNotify";
import { Bell, Brain, Check, AppWindow, MessagesSquare, Monitor, CreditCard, Gauge, KeyRound, Loader2, Palette, Pencil, Plug, Shield, Sparkles, Trash2, User, X } from "lucide-react";
import { useConfirm } from "./useConfirm";
import { applyReadingPrefs, readingPrefs, type ChatFont, type TextSize } from "./readingPrefs";
import { BRAND } from "./brand";
import { when, workApi, type Account, type AuthSessionRow, type Identity, type GoogleStatus, type Project, type SlackWorkspace, type WorkMode } from "./api";
import type { ThemePref } from "./AccountMenu";
import PlanView from "./PlanView";
import UsageMeter, { useUsage } from "./UsageMeter";
import { displayName, saveDisplayName } from "./greeting";

export const SECTIONS = [
  { id: "general", label: "General", icon: User },
  { id: "personalization", label: "Personalization", icon: Sparkles },
  { id: "memory", label: "Memory", icon: Brain },
  { id: "appearance", label: "Appearance", icon: Palette },
  { id: "notifications", label: "Notifications", icon: Bell },
  { id: "security", label: "Security", icon: Shield },
  { id: "connections", label: "Connections", icon: Plug },
  { id: "chrome", label: "Saker for Chrome", icon: AppWindow },
  { id: "computer", label: "Your computer", icon: Monitor },
  { id: "slack", label: "Slack", icon: MessagesSquare },
  { id: "billing", label: "Plan and billing", icon: CreditCard },
  { id: "usage", label: "Usage", icon: Gauge },
  { id: "privacy", label: "Privacy and data", icon: KeyRound },
] as const;
export type SectionId = (typeof SECTIONS)[number]["id"];

type Props = {
  section: SectionId; account: Account | null; onAccount: () => void;
  theme: ThemePref; onTheme: (t: ThemePref) => void;
  defaultMode: WorkMode; onDefaultMode: (m: WorkMode) => void; onSignOut: () => void;
};

export default function Settings(props: Props) {
  const current = SECTIONS.find(s => s.id === props.section) ?? SECTIONS[0];
  // On a phone the sections scroll sideways: keep the open one in view.
  const nav = useRef<HTMLElement>(null);
  // Slack only shows when this server has it: no menu entry that leads to "not available".
  const [slack, setSlack] = useState(false);
  useEffect(() => { workApi.slack().then(s => setSlack(s.available || s.workspaces.length > 0)).catch(() => undefined); }, []);
  useEffect(() => { showChosen(nav.current, '[aria-current="page"]'); }, [current.id]);
  return (
    <div className="fw-settings">
      <nav className="fw-settings-nav" aria-label="Settings" ref={nav}>
        <h1>Settings</h1>
        {SECTIONS.filter(s => s.id !== "slack" || slack || current.id === "slack").map(s => {
          const Icon = s.icon;
          return (
            <a key={s.id} href={`#/settings/${s.id}`} aria-current={s.id === current.id ? "page" : undefined}>
              <Icon size={16} aria-hidden />{s.label}
            </a>
          );
        })}
      </nav>
      <div className="fw-settings-body">
        <h2 className="fw-settings-title">{current.label}</h2>
        {current.id === "general" && <General {...props} />}
        {current.id === "personalization" && <Personalization />}
        {current.id === "memory" && <MemorySettings />}
        {current.id === "appearance" && <Appearance {...props} />}
        {current.id === "notifications" && <Notifications />}
        {current.id === "security" && <Security account={props.account} onAccount={props.onAccount} onSignOut={props.onSignOut} />}
        {current.id === "connections" && <ConnectionsLink />}
        {current.id === "chrome" && <ChromeLink />}
        {current.id === "computer" && <ComputerLink />}
        {current.id === "slack" && <SlackSettings />}
        {current.id === "billing" && <Billing />}
        {current.id === "usage" && <UsageSection />}
        {current.id === "privacy" && <Privacy account={props.account} onSignOut={props.onSignOut} />}
      </div>
    </div>
  );
}

function Row({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="fw-row">
      <div className="fw-row-text"><span className="fw-row-label">{label}</span>{hint && <span className="fw-row-hint">{hint}</span>}</div>
      <div className="fw-row-control">{children}</div>
    </div>
  );
}

function Group({ title, children, danger }: { title?: string; children: React.ReactNode; danger?: boolean }) {
  return (
    <section className={`fw-group ${danger ? "fw-group-danger" : ""}`}>
      {title && <h3>{title}</h3>}
      <div className="fw-group-rows">{children}</div>
    </section>
  );
}

function Notice({ tone = "ok", children }: { tone?: "ok" | "error"; children: React.ReactNode }) {
  return <p className={`fw-banner ${tone === "error" ? "fw-banner-error" : ""}`} role={tone === "error" ? "alert" : "status"}>{children}</p>;
}

function errorText(e: unknown, fallback: string) { return e instanceof Error ? e.message : fallback; }

const CHROME_STORE = "https://chromewebstore.google.com/detail/saker-for-chrome/gfdbjblacfkgmodfknkgecoldkeepibl";

/** Link the Saker for Chrome extension, so tasks can work in your own signed-in Chrome (like Claude in Chrome). */
function ChromeLink() {
  const [devices, setDevices] = useState<{ id: string; name: string; online: boolean; last_seen_at: string | null }[] | null>(null);
  const [code, setCode] = useState<{ code: string; until: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { confirm, element: confirmDialog } = useConfirm();
  const load = () => workApi.chromeDevices().then(r => setDevices(r.devices.filter(d => d.kind !== "pc"))).catch(() => setDevices([]));
  useEffect(() => { void load(); }, []);
  // While a code is showing, check every few seconds whether the extension used it.
  useEffect(() => {
    if (!code) return;
    const t = window.setInterval(() => {
      if (Date.now() > code.until) { setCode(null); return; }
      void workApi.chromeDevices().then(r => {
        const mine = r.devices.filter(d => d.kind !== "pc");
        if (devices && mine.length > devices.length) { setCode(null); }
        setDevices(mine);
      }).catch(() => undefined);
    }, 3000);
    return () => window.clearInterval(t);
  }, [code, devices]);

  return (
    <>
      <Group title="Use Saker in your own Chrome">
        <p className="fw-group-note fw-group-intro">
          Saker opens in Chrome's side panel and works on the sites you're already signed in to. It asks before each new website and before
          it sends, buys or deletes anything, and it never types passwords or card numbers.
        </p>
        <Row label="1. Add Saker to Chrome" hint="Free, from the Chrome Web Store.">
          <a className="fw-btn" href={CHROME_STORE} target="_blank" rel="noopener noreferrer">Open the store</a>
        </Row>
        <Row label="2. Sign in" hint="Click the Saker icon in Chrome, then Sign in to Saker. It links by itself."><span /></Row>
        <Row label="Use a code instead" hint={code ? "In the Saker panel, choose Use a code instead and type this. It works for 10 minutes." : "If signing in doesn't open, link with a one-time code."}>
          {code
            ? <code className="sk-chrome-code" aria-live="polite">{code.code}</code>
            : <button type="button" className="fw-btn" disabled={busy} onClick={async () => {
                setBusy(true); setError(null);
                try { const r = await workApi.chromeCode(); setCode({ code: r.code, until: Date.now() + r.minutes * 60_000 }); }
                catch (e) { setError(errorText(e, "Couldn't make a code.")); }
                finally { setBusy(false); }
              }}>{busy ? <Loader2 size={14} className="sk-spin" /> : null}Get a code</button>}
        </Row>
      </Group>
      {error && <Notice tone="error">{error}</Notice>}
      <Group title="Linked browsers">
        {devices === null ? <Row label="Loading…"><span /></Row>
          : devices.length === 0 ? <Row label="None yet" hint="Sign in from the Saker panel in Chrome and it shows here."><span /></Row>
          : devices.map(d => (
            <Row key={d.id} label={d.name} hint={d.online ? "Online now" : d.last_seen_at ? `Last seen ${when(d.last_seen_at)}` : "Not seen yet"}>
              <button type="button" className="fw-btn fw-btn-quiet" onClick={async () => {
                if (!(await confirm(`Unlink ${d.name}?`, { body: "Tasks won't be able to use this Chrome until you link it again.", confirmLabel: "Unlink", danger: true }))) return;
                try { await workApi.chromeUnlink(d.id); await load(); } catch (e) { setError(errorText(e, "Couldn't unlink it.")); }
              }}>Unlink</button>
            </Row>
          ))}
      </Group>
      {confirmDialog}
    </>
  );
}

/** Computer use on your own computer through Saker for desktop, like Claude's: screen, mouse and keyboard in any app. */
function ComputerLink() {
  const desktop = typeof window !== "undefined" && !!(window as unknown as { __SAKER_DESKTOP__?: unknown }).__SAKER_DESKTOP__;
  const [devices, setDevices] = useState<{ id: string; name: string; online: boolean; last_seen_at: string | null }[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [waiting, setWaiting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { confirm, element: confirmDialog } = useConfirm();
  const load = () => workApi.chromeDevices().then(r => { const pcs = r.devices.filter(d => d.kind === "pc"); setDevices(pcs); return pcs; })
    .catch(() => { setDevices([]); return []; });
  useEffect(() => { void load(); }, []);
  useEffect(() => {
    if (!waiting) return;
    const before = devices?.length ?? 0;
    const t = window.setInterval(() => { void load().then(pcs => { if (pcs.length > before) setWaiting(false); }); }, 2500);
    const stop = window.setTimeout(() => setWaiting(false), 120_000);
    return () => { window.clearInterval(t); window.clearTimeout(stop); };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [waiting]);
  async function linkThis() {
    setBusy(true); setError(null);
    try {
      const r = await workApi.chromeCode("pc");
      setWaiting(true);
      // Saker for desktop catches this link, trades the code for its own key and starts listening for steps.
      window.location.href = `saker://computer-link?code=${encodeURIComponent(r.code)}`;
    } catch (e) { setError(errorText(e, "Couldn't link this computer.")); }
    finally { setBusy(false); }
  }
  return (
    <>
      <Group title="Let Saker use your computer">
        <p className="fw-group-note fw-group-intro">
          With Saker for desktop, {BRAND.ai} can work in any app on your computer the way you do: it sees the screen and uses
          the mouse and keyboard. You approve it once in each task, a bar shows while it works, and you can stop it any time
          with Ctrl+Alt+Esc or from the tray. It never types passwords or card numbers, and asks before it sends, buys,
          deletes or changes settings.
        </p>
        {desktop ? (
          <Row label="This computer" hint={waiting ? "Linking… allow it if your computer asks." : "Links Saker for desktop on this computer to your account."}>
            <button type="button" className="fw-btn fw-btn-primary" disabled={busy || waiting} onClick={() => void linkThis()}>
              {busy || waiting ? <Loader2 size={14} className="sk-spin" /> : null}Link this computer
            </button>
          </Row>
        ) : (
          <Row label="Get Saker for desktop" hint="For Windows, macOS and Linux. Open these settings in the app to link the computer.">
            <a className="fw-btn fw-btn-primary" href={`${BRAND.codeUrl.replace(/\/$/, "")}/download`} target="_blank" rel="noopener noreferrer">Download</a>
          </Row>
        )}
      </Group>
      {error && <Notice tone="error">{error}</Notice>}
      <Group title="Linked computers">
        {devices === null ? <Row label="Loading…"><span /></Row>
          : devices.length === 0 ? <Row label="None yet" hint="Link a computer above to let tasks use it."><span /></Row>
          : devices.map(d => (
            <Row key={d.id} label={d.name} hint={d.online ? "Ready now" : d.last_seen_at ? `Last seen ${when(d.last_seen_at)}` : "Not seen yet"}>
              <button type="button" className="fw-btn fw-btn-quiet" onClick={async () => {
                if (!(await confirm(`Unlink ${d.name}?`, { body: "Tasks won't be able to use this computer until you link it again.", confirmLabel: "Unlink", danger: true }))) return;
                try { await workApi.chromeUnlink(d.id); await load(); } catch (e) { setError(errorText(e, "Couldn't unlink it.")); }
              }}>Unlink</button>
            </Row>
          ))}
      </Group>
      {confirmDialog}
    </>
  );
}

function hashParam(name: string): string | null {
  const query = window.location.hash.split("?")[1];
  return query ? new URLSearchParams(query).get(name) : null;
}

function SlackSettings() {
  const [state, setState] = useState<{ available: boolean; workspaces: SlackWorkspace[] } | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(() => ({
    added: "Saker is in your Slack workspace. Mention @Saker in a channel, or send it a direct message.",
    cancelled: "Adding Saker to Slack was cancelled.",
  } as Record<string, string>)[hashParam("slack") ?? ""] ?? null);
  const [linkToken, setLinkToken] = useState<string | null>(() => hashParam("link"));
  const { confirm, element: confirmDialog } = useConfirm();
  const load = () => workApi.slack().then(setState).catch(() => setState({ available: false, workspaces: [] }));
  useEffect(() => {
    void load();
    workApi.projects().then(setProjects).catch(() => undefined);
    if (hashParam("slack") === "failed") setError("Slack didn't finish adding Saker. Try again.");
  }, []);
  async function add() {
    setBusy(true); setError(null);
    try { window.location.href = (await workApi.slackInstall()).url; }
    catch (e) { setError(errorText(e, "Couldn't open Slack.")); setBusy(false); }
  }
  async function connect() {
    if (!linkToken) return;
    setBusy(true); setError(null);
    try {
      const r = await workApi.slackLink(linkToken);
      setLinkToken(null);
      setNotice(`Your Slack account in ${r.team} is connected. Go back to Slack and mention @Saker again.`);
      window.history.replaceState(null, "", "#/settings/slack");
      await load();
    } catch (e) { setError(errorText(e, "Couldn't connect your Slack account.")); }
    finally { setBusy(false); }
  }
  return (
    <>
      {linkToken && (
        <Group title="Connect your Slack account">
          <Row label="Use Saker from Slack" hint="Your mentions of @Saker in that workspace will run as tasks in your Saker account, on your plan.">
            <button type="button" className="fw-btn fw-btn-primary" disabled={busy} onClick={() => void connect()}>
              {busy ? <Loader2 size={14} className="sk-spin" /> : null}Connect</button>
          </Row>
        </Group>
      )}
      {notice && <Notice>{notice}</Notice>}
      {error && <Notice tone="error">{error}</Notice>}
      <Group title="Saker in Slack">
        <p className="fw-group-note fw-group-intro">
          Add {BRAND.ai} to your Slack workspace and mention @Saker in any channel or thread, or message it directly. It reads
          the thread, does the work as a normal task, and replies in the thread with the answer and a link to open it here.
          Reply in the thread to keep going. Teammates connect their own Saker accounts the first time they mention it.
        </p>
        {state === null ? <Row label="Loading…"><span /></Row>
          : !state.available ? <Row label="Not available yet" hint="Slack isn't set up on this server yet."><span /></Row>
          : <Row label="Add to a workspace" hint="You'll pick the workspace and allow Saker in Slack.">
              <button type="button" className="fw-btn fw-btn-primary" disabled={busy} onClick={() => void add()}>
                {busy && !linkToken ? <Loader2 size={14} className="sk-spin" /> : null}Add to Slack</button>
            </Row>}
      </Group>
      {state && state.workspaces.length > 0 && (
        <Group title="Workspaces">
          {state.workspaces.map(w => (
            <div key={w.id}>
              <Row label={w.team} hint={`${w.people} ${w.people === 1 ? "person" : "people"} connected`}>
                <button type="button" className="fw-btn fw-btn-quiet" onClick={async () => {
                  if (!(await confirm(`Remove Saker from ${w.team}?`, { body: "Saker leaves the workspace and stops answering there. Tasks it already did stay in Saker.", confirmLabel: "Remove", danger: true }))) return;
                  try { await workApi.slackRemove(w.id); await load(); } catch (e) { setError(errorText(e, "Couldn't remove it.")); }
                }}>Remove</button>
              </Row>
              <Row label="Your tasks go to" hint="The project your Slack tasks are saved in.">
                <select className="fw-input" style={{ maxWidth: 240 }} value={w.project_id ?? ""} aria-label={`Project for ${w.team}`} onChange={async e => {
                  try { await workApi.slackProject(w.id, e.target.value || null); await load(); } catch (err) { setError(errorText(err, "Couldn't change it.")); }
                }}>
                  <option value="">Your latest project</option>
                  {projects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </Row>
            </div>
          ))}
        </Group>
      )}
      {confirmDialog}
    </>
  );
}

function General({ account, defaultMode, onDefaultMode }: Props) {
  const [sent, setSent] = useState("");
  return (
    <>
      <Group title="Account">
        <Row label="Username"><span className="fw-value">{account?.username ?? "…"}</span></Row>
        <Row label="Email" hint={sent || (account?.email_verified ? "Verified" : "Not verified yet. Check your inbox for the link.")}>
          <span className="fw-value">{account?.email ?? "Not set"}</span>
          {account?.email && !account.email_verified && !sent && (
            <button type="button" className="fw-btn fw-btn-small" onClick={() => void resendVerification(account.username).then(() => setSent("Sent. The link works for a short time, so open it soon."))
              .catch(e => setSent(errorText(e, "Couldn't send it. Try again in a minute.")))}>Send again</button>
          )}
        </Row>
        <Row label="Plan"><a className="fw-btn fw-btn-small" href="#/settings/billing">{account ? account.plan[0].toUpperCase() + account.plan.slice(1) : "…"}</a></Row>
      </Group>
      <Group title={`How ${BRAND.ai} works`}>
        <Row label={`What should ${BRAND.ai} call you?`} hint="Used in the welcome on your home screen.">
          <NameField fallback={account?.username ?? null} />
        </Row>
        <Row label="New tasks" hint="You can change this for any task from the + menu in the message bar.">
          <div className="fw-seg" role="radiogroup" aria-label="Default mode">
            {(["autonomous", "together"] as WorkMode[]).map(m => (
              <button key={m} role="radio" aria-checked={defaultMode === m} onClick={() => onDefaultMode(m)}>{BRAND.modes[m].label}</button>
            ))}
          </div>
        </Row>
      </Group>
    </>
  );
}

const REPLY_LANGUAGES = ["English", "Urdu", "Arabic", "Hindi", "Bengali", "Punjabi", "Pashto", "Persian", "Turkish", "Spanish",
  "Portuguese", "French", "German", "Italian", "Dutch", "Russian", "Ukrainian", "Polish", "Chinese (Simplified)",
  "Chinese (Traditional)", "Japanese", "Korean", "Indonesian", "Malay", "Vietnamese", "Thai", "Filipino", "Swahili"];

function Personalization() {
  const [text, setText] = useState("");
  const [saved, setSaved] = useState("");
  const [lang, setLang] = useState("auto");
  const [savedLang, setSavedLang] = useState("auto");
  const [state, setState] = useState<{ tone: "ok" | "error"; msg: string } | null>(null);
  useEffect(() => { workApi.preferences().then(p => {
    setText(p.custom_instructions); setSaved(p.custom_instructions); setLang(p.reply_language || "auto"); setSavedLang(p.reply_language || "auto");
  }).catch(() => undefined); }, []);
  async function save() {
    try {
      const r = await workApi.savePreferences(text, lang);
      setSaved(r.custom_instructions); setSavedLang(r.reply_language || "auto");
      setState({ tone: "ok", msg: "Saved. Saker applies this to every new step." });
    }
    catch (e) { setState({ tone: "error", msg: errorText(e, "Could not save.") }); }
  }
  return (
    <Group title={`What should ${BRAND.ai} know about you?`}>
      <div className="fw-row fw-row-stack">
        <div className="fw-row-text">
          <span className="fw-row-label">Personal instructions</span>
          <span className="fw-row-hint">Your role, how you like results written, sources to prefer or avoid. Applied to every task. Instructions never give {BRAND.ai} extra permissions.</span>
        </div>
        <textarea className="fw-input fw-textarea" rows={7} maxLength={4000} value={text} onChange={e => setText(e.target.value)}
                  placeholder="I run operations at a 20-person logistics company. Keep reports to one page, lead with the recommendation, and cite official sources." />
        <div className="fw-row-text">
          <span className="fw-row-label">Language</span>
          <span className="fw-row-hint">The language {BRAND.ai} replies and writes documents in.</span>
        </div>
        <select className="fw-input" value={lang} onChange={e => setLang(e.target.value)} aria-label="Reply language" style={{ maxWidth: 260 }}>
          <option value="auto">Same as my message</option>
          {REPLY_LANGUAGES.map(l => <option key={l} value={l}>{l}</option>)}
        </select>
        <div className="fw-row-actions">
          <span className="fw-row-hint">{text.length} / 4000</span>
          <button className="fw-btn fw-btn-primary" disabled={text === saved && lang === savedLang} onClick={() => void save()}>Save</button>
        </div>
        {state && <Notice tone={state.tone}>{state.msg}</Notice>}
      </div>
    </Group>
  );
}

function MemorySettings() {
  const [data, setData] = useState<{ enabled: boolean; items: { id: number; text: string }[] } | null>(null);
  const [adding, setAdding] = useState("");
  const [editing, setEditing] = useState<{ id: number; text: string } | null>(null);
  const [state, setState] = useState<{ tone: "ok" | "error"; msg: string } | null>(null);
  const { confirm, element } = useConfirm();
  const load = () => workApi.memory().then(setData).catch(e => setState({ tone: "error", msg: errorText(e, "Couldn't load memory.") }));
  useEffect(() => { void load(); }, []);
  async function run(fn: () => Promise<unknown>, done?: string) {
    try { await fn(); await load(); setState(done ? { tone: "ok", msg: done } : null); }
    catch (e) { setState({ tone: "error", msg: errorText(e, "That didn't work.") }); }
  }
  if (!data) return <p className="fw-row-hint">Loading…</p>;
  return (
    <>
      <Group>
        <Row label={`Let ${BRAND.ai} remember`} hint={`${BRAND.ai} keeps short, lasting facts you share (your role, projects, how you like answers) and uses them in new chats. Ask it to remember or forget anything.`}>
          <Switch checked={data.enabled} label="Memory" onChange={on => void run(() => workApi.setMemoryEnabled(on), on ? "Memory is on." : "Memory is off. Nothing new is saved and saved memories aren't used.")} />
        </Row>
      </Group>
      <Group title={`What ${BRAND.ai} remembers`}>
        {data.items.length === 0 && <p className="fw-row-hint fw-memory-empty">Nothing yet. Tell {BRAND.ai} something like “Remember that I lead a 10-person sales team.”</p>}
        <ul className="fw-memory">
          {data.items.map(m => (
            <li key={m.id}>
              {editing?.id === m.id ? (
                <>
                  <input className="fw-input" value={editing.text} maxLength={500} autoFocus aria-label="Edit memory"
                         onChange={e => setEditing({ id: m.id, text: e.target.value })}
                         onKeyDown={e => { if (e.key === "Enter") void run(() => workApi.editMemory(m.id, editing.text)).then(() => setEditing(null)); if (e.key === "Escape") setEditing(null); }} />
                  <button className="fw-icon" aria-label="Save" onClick={() => void run(() => workApi.editMemory(m.id, editing.text)).then(() => setEditing(null))}><Check size={15} /></button>
                  <button className="fw-icon" aria-label="Cancel" onClick={() => setEditing(null)}><X size={15} /></button>
                </>
              ) : (
                <>
                  <span>{m.text}</span>
                  <button className="fw-icon" aria-label={`Edit “${m.text}”`} onClick={() => setEditing({ id: m.id, text: m.text })}><Pencil size={14} /></button>
                  <button className="fw-icon" aria-label={`Delete “${m.text}”`} onClick={() => void run(() => workApi.deleteMemory(m.id))}><Trash2 size={14} /></button>
                </>
              )}
            </li>
          ))}
        </ul>
        <form className="fw-memory-add" onSubmit={e => { e.preventDefault(); if (adding.trim()) void run(() => workApi.addMemory(adding.trim())).then(() => setAdding("")); }}>
          <input className="fw-input" value={adding} maxLength={500} onChange={e => setAdding(e.target.value)} placeholder="Add something to remember" aria-label="Add a memory" />
          <button className="fw-btn" disabled={!adding.trim()}>Add</button>
        </form>
      </Group>
      {data.items.length > 0 && (
        <Group danger>
          <Row label="Clear all memories" hint={`${BRAND.ai} forgets everything above. This can't be undone.`}>
            <button className="fw-btn fw-btn-danger" onClick={async () => {
              if (await confirm("Clear all memories?", { body: `${BRAND.ai} will forget everything it remembers about you.`, confirmLabel: "Clear all", danger: true }))
                void run(() => workApi.clearMemory(), "Memory cleared.");
            }}>Clear all</button>
          </Row>
        </Group>
      )}
      {state && <Notice tone={state.tone}>{state.msg}</Notice>}
      {element}
    </>
  );
}

function Appearance({ theme, onTheme }: Props) {
  const options: { id: ThemePref; label: string; hint: string }[] = [
    { id: "light", label: "Light", hint: "Paper and ink" },
    { id: "dark", label: "Dark", hint: "Warm charcoal" },
    { id: "system", label: "System", hint: "Follows your device" },
  ];
  return (
    <>
    <Group title="Theme">
      <div className="fw-theme-cards" role="radiogroup" aria-label="Theme">
        {options.map(o => (
          <button key={o.id} role="radio" aria-checked={theme === o.id} className="fw-theme-card" data-preview={o.id} onClick={() => onTheme(o.id)}>
            <span className="fw-theme-preview" aria-hidden><i /><i /><i /></span>
            <strong>{o.label}</strong><span>{o.hint}</span>
          </button>
        ))}
      </div>
    </Group>
    <ReadingGroup />
    </>
  );
}

/** Chat font and text size, like Claude's appearance settings (this device). */
function ReadingGroup() {
  const [p, setP] = useState(readingPrefs);
  const set = (next: Partial<{ font: ChatFont; size: TextSize }>) => { applyReadingPrefs(next); setP(readingPrefs()); };
  return (
    <Group title="Reading">
      <Row label="Chat font" hint="For answers and your messages on this device.">
        <div className="fw-seg" role="radiogroup" aria-label="Chat font">
          {([["default", "Default"], ["system", "System"], ["serif", "Serif"], ["mono", "Mono"]] as const).map(([id, label]) => (
            <button key={id} type="button" role="radio" aria-checked={p.font === id} className={p.font === id ? "is-on" : ""} data-font={id}
                    onClick={() => set({ font: id })}>{label}</button>
          ))}
        </div>
      </Row>
      <Row label="Text size">
        <div className="fw-seg" role="radiogroup" aria-label="Text size">
          {([["small", "Small"], ["default", "Default"], ["large", "Large"]] as const).map(([id, label]) => (
            <button key={id} type="button" role="radio" aria-checked={p.size === id} className={p.size === id ? "is-on" : ""}
                    onClick={() => set({ size: id })}>{label}</button>
          ))}
        </div>
      </Row>
    </Group>
  );
}

function Notifications() {
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { workApi.notifications().then(r => setEnabled(r.work_enabled)).catch(() => undefined); }, []);
  async function toggle(next: boolean) {
    setEnabled(next);
    try { setEnabled((await workApi.setNotifications(next)).work_enabled); }
    catch (e) { setEnabled(!next); setError(errorText(e, "Could not save.")); }
  }
  return (
    <>
    <Group title="In-app notifications">
      <Row label="Task updates" hint={`Tell me when ${BRAND.ai} needs a decision, finishes a task, or can't finish one.`}>
        <Switch checked={!!enabled} disabled={enabled === null} onChange={toggle} label="Task updates" />
      </Row>
      {error && <Notice tone="error">{error}</Notice>}
    </Group>
    <PushGroup />
    <PhoneGroup />
    </>
  );
}

function PushGroup() {
  const [state, setState] = useState<PushState | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ tone: "error" | "ok"; text: string } | null>(null);
  useEffect(() => { pushState().then(setState).catch(() => setState("unsupported")); }, []);
  async function toggle(next: boolean) {
    setBusy(true); setNote(null);
    try { setState(next ? await turnOnPush() : await turnOffPush()); }
    catch (e) { setNote({ tone: "error", text: errorText(e, "Could not change notifications on this device.") }); }
    finally { setBusy(false); }
  }
  const hint = {
    unsupported: "This browser can't show notifications. On a phone, use the Saker app or add Saker to your home screen.",
    blocked: "Notifications are blocked for Saker on this device. Allow them in the browser or phone settings, then come back.",
    "not-set-up": "Notifications to phones aren't switched on for this Saker server yet.",
    off: `Get a notification on this device when ${BRAND.ai} needs you, finishes a task, or Saker Care finds something, even when Saker is closed.`,
    on: "This device gets Saker's notifications, even when Saker is closed.",
  }[state ?? "off"];
  return (
    <Group title="Notifications on this device">
      <Row label="Phone and computer notifications" hint={hint}>
        <Switch checked={state === "on"} disabled={state === null || busy || state === "unsupported" || state === "not-set-up" || state === "blocked"}
                onChange={toggle} label="Phone and computer notifications" />
      </Row>
      {state === "on" && (
        <Row label="Check it works" hint="Sends one notification to every device you've turned on.">
          <button type="button" className="fw-btn fw-btn-small" disabled={busy}
                  onClick={() => void testPush().then(() => setNote({ tone: "ok", text: "Sent. It should show up in a few seconds." }))
                    .catch(e => setNote({ tone: "error", text: errorText(e, "Could not send.") }))}>Send a test</button>
        </Row>
      )}
      {note && <Notice tone={note.tone}>{note.text}</Notice>}
    </Group>
  );
}

type PhoneStatus = { channels: ("whatsapp" | "sms")[]; contact: null | { phone: string; channel: "whatsapp" | "sms"; level: "important" | "everything"; verified: boolean; waiting_for_code: boolean } };

async function phoneCall<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const r = await workRequest(`/notifications/phone${path}`, { method, body: body === undefined ? undefined : JSON.stringify(body),
    headers: body === undefined ? undefined : { "Content-Type": "application/json" } });
  return (r.status === 204 ? null : await r.json()) as T;
}

function PhoneGroup() {
  const [status, setStatus] = useState<PhoneStatus | null>(null);
  const [phone, setPhone] = useState("");
  const [channel, setChannel] = useState<"whatsapp" | "sms">("whatsapp");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ tone: "error" | "ok"; text: string } | null>(null);
  useEffect(() => { phoneCall<PhoneStatus>("").then(s => { setStatus(s); if (s.channels[0]) setChannel(s.channels[0]); }).catch(() => setStatus({ channels: [], contact: null })); }, []);
  async function run(fn: () => Promise<PhoneStatus | null>, ok?: string) {
    setBusy(true); setNote(null);
    try { const next = await fn(); setStatus(next ?? { channels: status?.channels ?? [], contact: null }); if (ok) setNote({ tone: "ok", text: ok }); }
    catch (e) { setNote({ tone: "error", text: errorText(e, "That didn't work.") }); }
    finally { setBusy(false); }
  }
  if (!status || (status.channels.length === 0 && !status.contact)) return null; // not set up on this server: nothing to offer
  const contact = status.contact;
  const label = (c: "whatsapp" | "sms") => (c === "whatsapp" ? "WhatsApp" : "Text message");
  return (
    <Group title="WhatsApp and text messages">
      {status.channels.length === 0 ? (
        <Row label="Messages to your phone" hint="Texts and WhatsApp messages aren't switched on for this Saker server yet."><span /></Row>
      ) : contact?.verified ? (<>
        <Row label={`${label(contact.channel)} to ${contact.phone}`} hint="Saker messages you here when a site goes down, a change made things worse, or it needs you to decide, plus the morning brief.">
          <button type="button" className="fw-btn fw-btn-small" disabled={busy} onClick={() => void run(() => phoneCall<null>("", "DELETE"), "Removed. Saker won't message that number.")}>Remove</button>
        </Row>
        <Row label="Also when tasks finish" hint="Off: only alerts, decisions and the brief.">
          <Switch checked={contact.level === "everything"} disabled={busy} label="Also when tasks finish"
                  onChange={on => void run(() => phoneCall<PhoneStatus>("", "PATCH", { level: on ? "everything" : "important" }))} />
        </Row>
      </>) : contact?.waiting_for_code ? (
        <Row label={`Enter the code sent to ${contact.phone}`} hint={`Check your ${label(contact.channel)} messages. The code works for 10 minutes.`}>
          <form className="sk-phone-form" onSubmit={e => { e.preventDefault(); void run(() => phoneCall<PhoneStatus>("/verify", "POST", { code }), "Done. Saker will message you there."); }}>
            <input inputMode="numeric" autoComplete="one-time-code" aria-label="Code" placeholder="123456" value={code} onChange={e => setCode(e.target.value)} maxLength={8} />
            <button type="submit" className="fw-btn fw-btn-small fw-btn-primary" disabled={busy || code.trim().length < 6}>Confirm</button>
            <button type="button" className="fw-btn fw-btn-small" disabled={busy} onClick={() => void run(() => phoneCall<null>("", "DELETE"))}>Use another number</button>
          </form>
        </Row>
      ) : (
        <Row label="Messages to your phone" hint="Saker Care alerts, decisions it needs from you, and the morning brief, on WhatsApp or as texts. You'll confirm the number with a code.">
          <form className="sk-phone-form" onSubmit={e => { e.preventDefault(); void run(() => phoneCall<PhoneStatus>("", "POST", { phone, channel }), "Code sent."); }}>
            {status.channels.length > 1 && (
              <select aria-label="How to message you" value={channel} onChange={e => setChannel(e.target.value as "whatsapp" | "sms")}>
                {status.channels.map(c => <option key={c} value={c}>{label(c)}</option>)}
              </select>
            )}
            <input type="tel" autoComplete="tel" aria-label="Phone number with country code" placeholder="+92 300 1234567" value={phone} onChange={e => setPhone(e.target.value)} />
            <button type="submit" className="fw-btn fw-btn-small fw-btn-primary" disabled={busy || phone.trim().length < 8}>Send code</button>
          </form>
        </Row>
      )}
      {note && <Notice tone={note.tone}>{note.text}</Notice>}
    </Group>
  );
}

export function Switch({ checked, onChange, disabled, label }: { checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; label: string }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} className="fw-switch" disabled={disabled}
            onClick={() => onChange(!checked)}><span /></button>
  );
}

function Security({ account, onAccount, onSignOut }: { account: Account | null; onAccount: () => void; onSignOut: () => void }) {
  return (
    <>
      <PasswordGroup onSignOut={onSignOut} />
      <MfaGroup enabled={!!account?.mfa_enabled} onChange={onAccount} />
      <SessionsGroup />
      <IdentitiesGroup />
    </>
  );
}

function PasswordGroup({ onSignOut }: { onSignOut: () => void }) {
  const [open, setOpen] = useState(false);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function save(e: React.FormEvent) {
    e.preventDefault(); setError(null);
    try { await workApi.changePassword(current, next); setDone(true); window.setTimeout(onSignOut, 1800); }
    catch (err) { setError(errorText(err, "Could not change the password.")); }
  }
  return (
    <Group title="Password">
      <Row label="Change password" hint="Changing it signs you out everywhere.">
        {!open && <button className="fw-btn fw-btn-small" onClick={() => setOpen(true)}>Change</button>}
      </Row>
      {open && (
        <form className="fw-form" onSubmit={save}>
          <label>Current password<input className="fw-input" type="password" autoComplete="current-password" value={current} onChange={e => setCurrent(e.target.value)} required /></label>
          <label>New password<input className="fw-input" type="password" autoComplete="new-password" minLength={10} value={next} onChange={e => setNext(e.target.value)} required />
            <span className="fw-row-hint">At least 10 characters.</span></label>
          {error && <Notice tone="error">{error}</Notice>}
          {done && <Notice>Password changed. Signing you out so you can sign in with it…</Notice>}
          <div className="fw-row-actions"><button type="button" className="fw-btn fw-btn-quiet" onClick={() => setOpen(false)}>Cancel</button>
            <button className="fw-btn fw-btn-primary" disabled={done}>Change password</button></div>
        </form>
      )}
    </Group>
  );
}

function MfaGroup({ enabled, onChange }: { enabled: boolean; onChange: () => void }) {
  const [setup, setSetup] = useState<{ secret: string; otpauth: string } | null>(null);
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [disabling, setDisabling] = useState(false);
  async function begin() { setError(null); try { setSetup(await workApi.mfaSetup()); } catch (e) { setError(errorText(e, "Could not start setup.")); } }
  async function confirm(e: React.FormEvent) {
    e.preventDefault(); setError(null);
    try { const r = await workApi.mfaEnable(code.trim()); setCodes(r.recovery_codes); setSetup(null); setCode(""); onChange(); }
    catch (err) { setError(errorText(err, "That code didn't work. Try the newest code.")); }
  }
  async function disable(e: React.FormEvent) {
    e.preventDefault(); setError(null);
    try { await workApi.mfaDisable(code.trim()); setDisabling(false); setCode(""); onChange(); }
    catch (err) { setError(errorText(err, "That code didn't work.")); }
  }
  return (
    <Group title="Two-step verification">
      <Row label="Authenticator app" hint={enabled ? "On. You'll enter a code from your authenticator app when you sign in." : "Add a second step at sign-in with an app like Google Authenticator or 1Password."}>
        {enabled
          ? !disabling && <button className="fw-btn fw-btn-small" onClick={() => setDisabling(true)}>Turn off</button>
          : !setup && <button className="fw-btn fw-btn-small fw-btn-primary" onClick={() => void begin()}>Turn on</button>}
      </Row>
      {setup && (
        <form className="fw-form" onSubmit={confirm}>
          <p className="fw-row-hint">In your authenticator app, add an account with this key, then enter the 6-digit code it shows.</p>
          <code className="fw-secret">{setup.secret.replace(/(.{4})/g, "$1 ").trim()}</code>
          <label>Code<input className="fw-input fw-input-code" inputMode="numeric" autoComplete="one-time-code" value={code} onChange={e => setCode(e.target.value)} required /></label>
          {error && <Notice tone="error">{error}</Notice>}
          <div className="fw-row-actions"><button type="button" className="fw-btn fw-btn-quiet" onClick={() => setSetup(null)}>Cancel</button><button className="fw-btn fw-btn-primary">Verify and turn on</button></div>
        </form>
      )}
      {disabling && (
        <form className="fw-form" onSubmit={disable}>
          <label>Enter a code from your authenticator app to turn this off<input className="fw-input fw-input-code" inputMode="numeric" value={code} onChange={e => setCode(e.target.value)} required /></label>
          {error && <Notice tone="error">{error}</Notice>}
          <div className="fw-row-actions"><button type="button" className="fw-btn fw-btn-quiet" onClick={() => setDisabling(false)}>Cancel</button><button className="fw-btn fw-btn-danger">Turn off</button></div>
        </form>
      )}
      {codes && (
        <div className="fw-form">
          <p><strong>Save your recovery codes.</strong> Each one works once if you lose your phone. They won't be shown again.</p>
          <ul className="fw-codes">{codes.map(c => <li key={c}><code>{c}</code></li>)}</ul>
          <div className="fw-row-actions"><button className="fw-btn" onClick={() => void navigator.clipboard?.writeText(codes.join("\n"))}>Copy codes</button>
            <button className="fw-btn fw-btn-primary" onClick={() => setCodes(null)}>I've saved them</button></div>
        </div>
      )}
    </Group>
  );
}

function device(agent: string | null) {
  if (!agent) return "Unknown device";
  const browser = /Edg\//.test(agent) ? "Edge" : /Chrome\//.test(agent) ? "Chrome" : /Firefox\//.test(agent) ? "Firefox" : /Safari\//.test(agent) ? "Safari" : "Browser";
  const os = /Windows/.test(agent) ? "Windows" : /Mac OS X/.test(agent) ? "macOS" : /Android/.test(agent) ? "Android" : /iPhone|iPad/.test(agent) ? "iOS" : /Linux/.test(agent) ? "Linux" : "";
  return os ? `${browser} on ${os}` : browser;
}

function SessionsGroup() {
  const [rows, setRows] = useState<AuthSessionRow[] | null>(null);
  const load = () => workApi.sessions().then(r => setRows(r.filter(s => s.active))).catch(() => setRows([]));
  useEffect(() => { void load(); }, []);
  return (
    <Group title="Where you're signed in">
      {rows === null ? <p className="fw-empty">Loading…</p> : rows.map(s => (
        <Row key={s.id} label={device(s.user_agent)} hint={`${s.current ? "This device" : `Last active ${when(s.last_seen_at || s.created_at)}`}${s.ip_address ? ` · ${s.ip_address}` : ""}`}>
          {s.current ? <span className="fw-tag">Current</span>
            : <button className="fw-btn fw-btn-small" onClick={() => void workApi.revokeSession(s.id).then(load)}>Sign out</button>}
        </Row>
      ))}
      {rows && rows.length > 1 && (
        <Row label="Sign out of all other devices">
          <button className="fw-btn fw-btn-small" onClick={() => void workApi.revokeOtherSessions().then(load)}>Sign out others</button>
        </Row>
      )}
    </Group>
  );
}

function IdentitiesGroup() {
  const [rows, setRows] = useState<Identity[] | null>(null);
  useEffect(() => { workApi.identities().then(setRows).catch(() => setRows([])); }, []);
  if (!rows || rows.length === 0) return null;
  return (
    <Group title="Sign-in methods">
      {rows.map(r => <Row key={r.id} label={r.provider === "google" ? "Google" : r.provider === "github" ? "GitHub" : r.provider} hint={r.email ?? undefined}><span className="fw-tag">Linked</span></Row>)}
    </Group>
  );
}

function ConnectionsLink() {
  const [google, setGoogle] = useState<GoogleStatus | null>(null);
  useEffect(() => { workApi.google().then(setGoogle).catch(() => undefined); }, []);
  return (
    <Group>
      <Row label="Google Workspace" hint={google?.connected
          ? `Connected${google.account ? ` as ${google.account}` : ""}. Gmail, Calendar and Drive; sending or creating anything waits for your approval.`
          : "Not connected. Gmail, Google Calendar and Google Drive; anything that sends or creates something waits for your approval."}>
        <a className={`fw-btn fw-btn-small${google && !google.connected ? " fw-btn-primary" : ""}`} href="#/connections">{google?.connected ? "Manage" : "Connect"}</a>
      </Row>
      <Row label="More apps" hint="Notion, Shopify, Linear and other apps Saker can work in, plus your own tool servers.">
        <a className="fw-btn fw-btn-small" href="#/customize/connectors">Browse</a>
      </Row>
      <Row label="Your own Chrome" hint="Let Saker work in your browser, where you're already signed in.">
        <a className="fw-btn fw-btn-small" href="#/settings/chrome">Set up</a>
      </Row>
    </Group>
  );
}

function Privacy({ account, onSignOut }: { account: Account | null; onSignOut: () => void }) {
  const [busy, setBusy] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  async function exportData() {
    setBusy(true);
    try {
      const blob = await workApi.exportData();
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob); link.download = "saker-account-export.json"; link.click();
      URL.revokeObjectURL(link.href);
    } finally { setBusy(false); }
  }
  async function remove(e: React.FormEvent) {
    e.preventDefault(); setError(null);
    try { await workApi.deleteAccount(password, confirm); onSignOut(); }
    catch (err) { setError(errorText(err, "Could not delete the account.")); }
  }
  return (
    <>
      <Group title="Your data">
        <Row label="Export your data" hint="Download your account, tasks, routines and settings as a JSON file.">
          <button className="fw-btn fw-btn-small" disabled={busy} onClick={() => void exportData()}>{busy ? "Preparing…" : "Export"}</button>
        </Row>
        <Row label="Model training" hint={`${BRAND.company} does not use your tasks or files to train models.`}><span className="fw-tag">Off</span></Row>
      </Group>
      <RetentionGroup />
      <Group title="Delete account" danger>
        <Row label="Delete your account" hint="Permanently deletes your account, tasks, files and connections. This can't be undone.">
          {!deleting && <button className="fw-btn fw-btn-small fw-btn-danger" onClick={() => setDeleting(true)}><Trash2 size={14} />Delete</button>}
        </Row>
        {deleting && (
          <form className="fw-form" onSubmit={remove}>
            <label>Current password<input className="fw-input" type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} required /></label>
            <label>Type <strong>{account?.username}</strong> to confirm<input className="fw-input" value={confirm} onChange={e => setConfirm(e.target.value)} required /></label>
            {error && <Notice tone="error">{error}</Notice>}
            <div className="fw-row-actions"><button type="button" className="fw-btn fw-btn-quiet" onClick={() => setDeleting(false)}>Cancel</button>
              <button className="fw-btn fw-btn-danger" disabled={confirm !== account?.username}>Delete my account</button></div>
          </form>
        )}
      </Group>
    </>
  );
}

function Billing() {
  return <PlanView embedded />;
}

// Like Claude's Usage page: the 5-hour session limit and the weekly limit, shared by Saker Work and Saker Code.
function UsageSection() {
  const [retry, setRetry] = useState(0);
  const usage = useUsage(retry);
  const [waited, setWaited] = useState(false);
  useEffect(() => { setWaited(false); const t = window.setTimeout(() => setWaited(true), 6000); return () => window.clearTimeout(t); }, [retry]);
  const ready = !!(usage?.session && usage.weekly);
  const code = BRAND.codeUrl.replace(/\/$/, "");
  return (
    <>
      <Group title="Plan usage limits">
        <div className="fw-row fw-row-stack">
          {ready ? <UsageMeter usage={usage} />
            : usage || waited ? (
              <div className="fw-row-actions" style={{ justifyContent: "space-between" }}>
                <span className="fw-row-hint">Your usage couldn't be loaded right now.</span>
                <button className="fw-btn fw-btn-small" onClick={() => setRetry(x => x + 1)}>Try again</button>
              </div>
            ) : <p className="fw-row-hint">Loading…</p>}
        </div>
      </Group>
      <Group title="Extra usage">
        <Row label="Keep going after a limit" hint="Add credit from $5 to $500 so Saker keeps working when you reach your 5-hour or weekly limit. It never expires and works in Saker Work and Saker Code.">
          <a className="fw-btn fw-btn-small" href={`${code}/app/settings/usage`} target="_blank" rel="noopener noreferrer">Add extra usage</a>
        </Row>
        <Row label="Use your own model key" hint="Requests on your own Anthropic, OpenAI or Google key don't count toward your limits.">
          <a className="fw-btn fw-btn-small" href={`${code}/app/settings/models`} target="_blank" rel="noopener noreferrer">Add a key</a>
        </Row>
      </Group>
      <p className="fw-row-hint">Saker Work and Saker Code share these limits. Need more? <a href="#/settings/billing">See plans</a>.</p>
    </>
  );
}

/** Delete old chats and tasks automatically, like Claude's data controls. */
function RetentionGroup() {
  const [days, setDays] = useState<number | null | undefined>(undefined);
  const [state, setState] = useState<{ tone: "ok" | "error"; msg: string } | null>(null);
  useEffect(() => { workApi.retention().then(r => setDays(r.days)).catch(() => setDays(null)); }, []);
  async function choose(value: string) {
    const next = value === "keep" ? null : Number(value);
    const before = days;
    setDays(next);
    try {
      await workApi.setRetention(next);
      setState({ tone: "ok", msg: next ? `Chats and tasks you haven't used for ${next} days will be deleted automatically.` : "Chats and tasks stay until you delete them." });
    } catch (e) { setDays(before); setState({ tone: "error", msg: errorText(e, "Couldn't save that.") }); }
  }
  return (
    <>
      <Group title="Keep chats and tasks">
        <Row label="Delete old chats and tasks" hint="Counted from when each was last used. Starred tasks, running tasks, projects, routines, memory and files in Artifacts are kept.">
          <select className="fw-input" style={{ maxWidth: 220 }} aria-label="Keep chats and tasks" disabled={days === undefined}
                  value={days === undefined ? "keep" : days === null ? "keep" : String(days)} onChange={e => void choose(e.target.value)}>
            <option value="keep">Until I delete them</option>
            <option value="30">After 30 days</option>
            <option value="90">After 90 days</option>
            <option value="180">After 6 months</option>
            <option value="365">After a year</option>
          </select>
        </Row>
      </Group>
      {state && <Notice tone={state.tone}>{state.msg}</Notice>}
    </>
  );
}

function NameField({ fallback }: { fallback: string | null }) {
  const [value, setValue] = useState(() => { try { return localStorage.getItem("saker_name") || ""; } catch { return ""; } });
  return (
    <input className="fw-input sk-name-input" value={value} maxLength={40} placeholder={displayName(fallback)} aria-label="Your name"
           onChange={e => { setValue(e.target.value); saveDisplayName(e.target.value); }} />
  );
}
