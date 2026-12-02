import { useCallback, useEffect, useState } from "react";
import { ApiError, getUsernameFromToken, logout } from "../lib/api";
import { BRAND } from "./brand";
import { workApi, type Account, type Metrics, type Project, type WorkMode } from "./api";
import { CalendarClock, FolderOpen, ListChecks, Plug, Plus, Search, ShieldCheck } from "lucide-react";
import ModeSwitch from "./ModeSwitch";
import AppSwitch from "./AppSwitch";
import AccountMenu, { type ThemePref } from "./AccountMenu";
import NotificationBell from "./NotificationBell";
import CommandPalette from "./CommandPalette";
import Settings, { SECTIONS, type SectionId } from "./Settings";
import Home from "./Home";
import RunsView from "./RunsView";
import RunView from "./RunView";
import ProofLibrary from "./ProofLibrary";
import Routines from "./Routines";
import FilesView from "./FilesView";
import PlanView from "./PlanView";
import Connections from "./Connections";

type Route =
  | { name: "home" } | { name: "runs" } | { name: "run"; id: string } | { name: "proof" }
  | { name: "routines" } | { name: "files" } | { name: "plan" } | { name: "connections" }
  | { name: "settings"; section: SectionId };

const MODE_KEY = "saker_work_mode";
const THEME_KEY = "saker_theme";
type Theme = "light" | "dark";

function systemTheme(): Theme {
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

// Saker Code links here with #/?mode=together (Cowork) or #/?mode=autonomous (Work).
function modeFromLink(): WorkMode | null {
  const query = window.location.hash.split("?")[1];
  const mode = query ? new URLSearchParams(query).get("mode") : null;
  return mode === "together" || mode === "autonomous" ? mode : null;
}

function initialTheme(): ThemePref {
  const saved = localStorage.getItem(THEME_KEY);
  return saved === "light" || saved === "dark" ? saved : "system";
}

function parse(hash: string): Route {
  const [, first, second] = hash.replace(/^#/, "").split("?")[0].split("/");
  if (first === "settings") {
    const section = SECTIONS.find(x => x.id === second)?.id ?? "general";
    return { name: "settings", section };
  }
  if (first === "run" && second && /^[a-f0-9]{32}$/.test(second)) return { name: "run", id: second };
  if (first === "runs" || first === "proof" || first === "routines" || first === "files" || first === "plan" || first === "connections") return { name: first };
  if (window.location.pathname.startsWith("/billing/")) return { name: "plan" };
  return { name: "home" };
}

export function go(path: string) { window.location.hash = path; }

const NAV: { route: Route["name"]; path: string; label: string; hint: string; icon: typeof Plus }[] = [
  { route: "home", path: "#/", label: "New task", hint: "Hand Saker something to do", icon: Plus },
  { route: "runs", path: "#/runs", label: "Runs", hint: "Everything Saker is doing or did", icon: ListChecks },
  { route: "proof", path: "#/proof", label: "Proof", hint: "Receipts for verified work", icon: ShieldCheck },
  { route: "routines", path: "#/routines", label: "Routines", hint: "Work that repeats on a schedule", icon: CalendarClock },
  { route: "files", path: "#/files", label: "Files", hint: "Files Saker can use", icon: FolderOpen },
  { route: "connections", path: "#/connections", label: "Connections", hint: "Gmail, Calendar and Drive", icon: Plug },
];

export default function WorkApp({ onSignOut }: { onSignOut: () => void }) {
  const [route, setRoute] = useState<Route>(() => parse(window.location.hash));
  const [project, setProject] = useState<Project | null>(null);
  const [projectError, setProjectError] = useState<string | null>(null);
  const [defaultMode, setDefaultMode] = useState<WorkMode>(
    () => modeFromLink() ?? (localStorage.getItem(MODE_KEY) === "together" ? "together" : "autonomous"));
  const [theme, setTheme] = useState<ThemePref>(initialTheme);
  useEffect(() => {
    const apply = () => { document.documentElement.dataset.theme = theme === "system" ? systemTheme() : theme; };
    apply();
    if (theme === "system") localStorage.removeItem(THEME_KEY); else localStorage.setItem(THEME_KEY, theme);
    const media = window.matchMedia?.("(prefers-color-scheme: dark)");
    if (theme !== "system" || !media) return;
    media.addEventListener?.("change", apply);
    return () => media.removeEventListener?.("change", apply);
  }, [theme]);
  const [plan, setPlan] = useState<string | null>(null);
  const [account, setAccount] = useState<Account | null>(null);
  const loadAccount = useCallback(() => { workApi.me().then(a => { setAccount(a); setPlan(a.plan); }).catch(() => undefined); }, []);
  useEffect(() => { loadAccount(); }, [loadAccount]);
  const signOut = () => { logout(); onSignOut(); };
  // When a run is open, the switch steers that run; RunView registers how.
  const [runMode, setRunMode] = useState<{ mode: WorkMode; set: (m: WorkMode) => void; busy: boolean } | null>(null);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [needsYou, setNeedsYou] = useState(0);
  const [navOpen, setNavOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPaletteOpen(v => !v); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const user = getUsernameFromToken() ?? "you";

  useEffect(() => {
    const onHash = () => {
      setRoute(parse(window.location.hash)); setNavOpen(false);
      const linked = modeFromLink();
      if (linked) setDefaultMode(linked);
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => { localStorage.setItem(MODE_KEY, defaultMode); }, [defaultMode]);
  useEffect(() => {
    const names: Record<string, string> = {
      home: "New task", runs: "Runs", run: "Task", proof: "Proof", routines: "Routines",
      files: "Files", plan: "Plan", connections: "Connections", settings: "Settings",
    };
    document.title = route.name === "home" ? "Saker Work" : `${names[route.name]} · Saker Work`;
  }, [route.name]);

  // Work always happens inside a Project. New accounts get a personal one.
  useEffect(() => {
    let live = true;
    let timer = 0;
    const open = (attempt: number) => workApi.projects()
      .then(list => list.length ? list[0] : workApi.createProject("Personal"))
      .then(p => { if (live) setProject(p); })
      .catch(e => {
        // A busy server answers 429; wait and try again before showing an error.
        if (live && e instanceof ApiError && e.status === 429 && attempt < 4) {
          timer = window.setTimeout(() => void open(attempt + 1), (e.retryAfterSeconds ?? 2) * 1000);
        } else if (live) setProjectError(e instanceof Error ? e.message : "Could not load your workspace.");
      });
    void open(0);
    return () => { live = false; window.clearTimeout(timer); };
  }, []);

  const refreshPulse = useCallback(() => {
    workApi.metrics().then(setMetrics).catch(() => undefined);
    workApi.decisions().then(d => setNeedsYou(d.length)).catch(() => undefined);
  }, []);
  useEffect(() => {
    refreshPulse();
    const timer = window.setInterval(refreshPulse, 15000);
    return () => window.clearInterval(timer);
  }, [refreshPulse, route]);

  const switchValue = route.name === "run" && runMode ? runMode.mode : defaultMode;
  const onSwitch = (mode: WorkMode) => {
    if (route.name === "run" && runMode) runMode.set(mode);
    else setDefaultMode(mode);
  };
  const rate = metrics?.proven_success_rate;

  return (
    <div className="fw-app">
      <aside className={`fw-nav ${navOpen ? "is-open" : ""}`} aria-label={BRAND.workName}>
        <AppSwitch />
        <button type="button" className="fw-nav-search" onClick={() => setPaletteOpen(true)}>
          <Search size={15} aria-hidden /><span>Search</span><kbd>{/Mac|iPhone|iPad/.test(navigator.platform) ? "⌘K" : "Ctrl K"}</kbd>
        </button>
        <nav className="fw-nav-list">
          {NAV.map(item => {
            const Icon = item.icon;
            const active = route.name === item.route || (item.route === "runs" && route.name === "run");
            return (
              <a key={item.route} href={item.path} title={item.hint} className={active ? "is-active" : ""} aria-current={active ? "page" : undefined}>
                <Icon size={16} aria-hidden />
                <span className="fw-nav-label">{item.label}</span>
                {item.route === "runs" && needsYou > 0 && <span className="fw-count" aria-label={`${needsYou} need you`}>{needsYou}</span>}
              </a>
            );
          })}
        </nav>
        <div className="fw-nav-foot">
          <AccountMenu account={account} fallbackName={user} theme={theme} onTheme={setTheme} onSignOut={signOut} />
        </div>
      </aside>

      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} onMode={onSwitch} onTheme={setTheme} />
      <div className="fw-main">
        <header className="fw-top">
          <button type="button" className="fw-menu" aria-label="Open navigation" onClick={() => setNavOpen(v => !v)}>
            <span /><span /><span />
          </button>
          <div className="fw-top-center">
            {/* Work and Cowork only matter where a task starts or runs. */}
            {(route.name === "home" || route.name === "run") && (
              <ModeSwitch value={switchValue} onChange={onSwitch} busy={route.name === "run" && !!runMode?.busy}
                          scope={route.name === "run" ? "run" : "default"} />
            )}
          </div>
          <div className="fw-top-right">
            <NotificationBell />
            <a className="fw-reliability" href="#/proof"
               title={metrics?.definition ?? "Share of finished runs that passed verification"}>
              <span className="fw-reliability-value">{rate == null ? "—" : `${Math.round(rate * 100)}%`}</span>
              <span className="fw-reliability-label">proven<br />success</span>
            </a>
          </div>
        </header>

        <main className="fw-content" id="main">
          {projectError && <p className="fw-banner fw-banner-error">{projectError} Reload to try again.</p>}
          {!project && !projectError && <div className="fw-loading" aria-live="polite">Opening your workspace…</div>}
          {project && route.name === "home" && <Home project={project} mode={defaultMode} onStarted={refreshPulse} plan={plan} />}
          {project && route.name === "runs" && <RunsView />}
          {project && route.name === "run" && (
            <RunView key={route.id} jobId={route.id} registerMode={setRunMode} onChange={refreshPulse} />
          )}
          {project && route.name === "proof" && <ProofLibrary metrics={metrics} />}
          {project && route.name === "routines" && <Routines project={project} />}
          {project && route.name === "files" && <FilesView project={project} />}
          {route.name === "plan" && <PlanView />}
          {route.name === "connections" && <Connections />}
          {route.name === "settings" && (
            <Settings section={route.section} account={account} onAccount={loadAccount} theme={theme} onTheme={setTheme}
                      defaultMode={defaultMode} onDefaultMode={setDefaultMode} onSignOut={signOut} />
          )}
        </main>
      </div>
    </div>
  );
}
