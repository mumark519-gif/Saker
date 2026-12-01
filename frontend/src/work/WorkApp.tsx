import { useCallback, useEffect, useState } from "react";
import { ApiError, getUsernameFromToken, logout } from "../lib/api";
import { BRAND } from "./brand";
import { workApi, type Metrics, type Project, type WorkMode } from "./api";
import ModeSwitch from "./ModeSwitch";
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
  | { name: "routines" } | { name: "files" } | { name: "plan" } | { name: "connections" };

const MODE_KEY = "saker_work_mode";
const THEME_KEY = "saker_theme";
type Theme = "light" | "dark";

// Saker Code links here with #/?mode=together (Cowork) or #/?mode=autonomous (Work).
function modeFromLink(): WorkMode | null {
  const query = window.location.hash.split("?")[1];
  const mode = query ? new URLSearchParams(query).get("mode") : null;
  return mode === "together" || mode === "autonomous" ? mode : null;
}

function initialTheme(): Theme {
  const saved = localStorage.getItem(THEME_KEY);
  if (saved === "light" || saved === "dark") return saved;
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function parse(hash: string): Route {
  const [, first, second] = hash.replace(/^#/, "").split("?")[0].split("/");
  if (first === "run" && second && /^[a-f0-9]{32}$/.test(second)) return { name: "run", id: second };
  if (first === "runs" || first === "proof" || first === "routines" || first === "files" || first === "plan" || first === "connections") return { name: first };
  if (window.location.pathname.startsWith("/billing/")) return { name: "plan" };
  return { name: "home" };
}

export function go(path: string) { window.location.hash = path; }

const NAV: { route: Route["name"]; path: string; label: string; hint: string }[] = [
  { route: "home", path: "#/", label: "New task", hint: "Hand Saker something to do" },
  { route: "runs", path: "#/runs", label: "Runs", hint: "Everything Saker is doing or did" },
  { route: "proof", path: "#/proof", label: "Proof", hint: "Receipts for verified work" },
  { route: "routines", path: "#/routines", label: "Routines", hint: "Work that repeats on a schedule" },
  { route: "files", path: "#/files", label: "Files", hint: "Files Saker can use" },
  { route: "connections", path: "#/connections", label: "Connections", hint: "Gmail, Calendar and Drive" },
  { route: "plan", path: "#/plan", label: "Plan", hint: "Your plan and billing" },
];

export default function WorkApp({ onSignOut }: { onSignOut: () => void }) {
  const [route, setRoute] = useState<Route>(() => parse(window.location.hash));
  const [project, setProject] = useState<Project | null>(null);
  const [projectError, setProjectError] = useState<string | null>(null);
  const [defaultMode, setDefaultMode] = useState<WorkMode>(
    () => modeFromLink() ?? (localStorage.getItem(MODE_KEY) === "together" ? "together" : "autonomous"));
  const [theme, setTheme] = useState<Theme>(initialTheme);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem(THEME_KEY, theme);
  }, [theme]);
  // When a run is open, the switch steers that run; RunView registers how.
  const [runMode, setRunMode] = useState<{ mode: WorkMode; set: (m: WorkMode) => void; busy: boolean } | null>(null);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [needsYou, setNeedsYou] = useState(0);
  const [plan, setPlan] = useState<string | null>(null);
  useEffect(() => { workApi.billing().then(b => setPlan(b.plan)).catch(() => undefined); }, []);
  const [navOpen, setNavOpen] = useState(false);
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
        <a className="fw-brand" href="#/">
          <SakerMark />
          <span>{BRAND.ai}</span>
        </a>
        <nav>
          {NAV.map(item => (
            <a key={item.route} href={item.path} title={item.hint}
               className={route.name === item.route || (item.route === "runs" && route.name === "run") ? "is-active" : ""}>
              {item.label}
              {item.route === "runs" && needsYou > 0 && <span className="fw-count" aria-label={`${needsYou} need you`}>{needsYou}</span>}
            </a>
          ))}
        </nav>
        <div className="fw-nav-foot">
          <button type="button" className="fw-theme" onClick={() => setTheme(t => (t === "dark" ? "light" : "dark"))}
                  aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}>
            <span aria-hidden className="fw-theme-icon" data-theme-icon={theme} />
            {theme === "dark" ? "Light theme" : "Dark theme"}
          </button>
          <div className="fw-user">
            <span className="fw-avatar" aria-hidden>{user.slice(0, 1).toUpperCase()}</span>
            <span className="fw-user-name">{user}</span>
            <button type="button" className="fw-link" onClick={() => { logout(); onSignOut(); }}>Sign out</button>
          </div>
        </div>
      </aside>

      <div className="fw-main">
        <header className="fw-top">
          <button type="button" className="fw-menu" aria-label="Open navigation" onClick={() => setNavOpen(v => !v)}>
            <span /><span /><span />
          </button>
          <div className="fw-top-center">
            <ModeSwitch value={switchValue} onChange={onSwitch} busy={route.name === "run" && !!runMode?.busy}
                        scope={route.name === "run" ? "run" : "default"} />
          </div>
          <div className="fw-top-right">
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
        </main>
      </div>
    </div>
  );
}

export function SakerMark({ size = 22 }: { size?: number }) {
  // A stooping falcon reduced to three strokes: wings, body, and the cere.
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden className="fw-mark">
      <path d="M2 7c4 0 7 1.5 10 5 3-3.5 6-5 10-5-3 2.5-5 5.5-6.5 9.5L12 22l-3.5-5.5C7 12.5 5 9.5 2 7z" fill="currentColor" />
      <circle cx="12" cy="11.2" r="1.4" className="fw-mark-cere" />
    </svg>
  );
}
