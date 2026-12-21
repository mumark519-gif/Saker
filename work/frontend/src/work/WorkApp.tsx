import { useOnReturn } from "../lib/onReturn";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, getUsernameFromToken, logout } from "../lib/api";
import { BRAND } from "./brand";
import { tone, WAITING_ON_YOU, workApi, type Account, type Job, type Project, type WorkMode } from "./api";
import { Blocks, CalendarClock, FolderClosed, HeartPulse, Layers, PanelLeftClose, PanelLeftOpen, Plus, Search, Sun, Zap } from "lucide-react";
import AppSwitch from "./AppSwitch";
import ChatRow from "./ChatRow";
import { ArtifactHost, openArtifact } from "./ArtifactViewer";
import UpdateNotice from "./UpdateNotice";
import ShortcutsDialog from "./ShortcutsDialog";
import { useConfirm } from "./useConfirm";
import AccountMenu, { type ThemePref } from "./AccountMenu";
import NotificationBell from "./NotificationBell";
import CommandPalette from "./CommandPalette";
import Settings, { SECTIONS, type SectionId } from "./Settings";
import Home from "./Home";
import RunsView from "./RunsView";
import TaskPage from "./TaskPage";
import ProofLibrary from "./ProofLibrary";
import Routines from "./Routines";
import Today from "./Today";
import FilesView from "./FilesView";
import PlanView from "./PlanView";
import Projects from "./Projects";
import Artifacts from "./Artifacts";
import CareHome from "./CareHome";
import Customize, { CUSTOMIZE_TABS, type CustomizeTab } from "./Customize";

type Route =
  | { name: "home" } | { name: "runs" } | { name: "run"; id: string } | { name: "proof" }
  | { name: "today" } | { name: "projects" } | { name: "care" } | { name: "automations" } | { name: "artifacts" } | { name: "scheduled" }
  | { name: "customize"; tab: CustomizeTab } | { name: "files" } | { name: "plan" }
  | { name: "settings"; section: SectionId };

const MODE_KEY = "saker_work_mode";
const THEME_KEY = "saker_theme";
const PROJECT_KEY = "saker_project";
type Theme = "light" | "dark";

function systemTheme(): Theme {
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

// Saker Code links here with #/?mode=together (ask first) or #/?mode=autonomous.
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
  if (first === "customize") return { name: "customize", tab: CUSTOMIZE_TABS.find(t => t.id === second)?.id ?? "connectors" };
  // Older links keep working.
  if (first === "connections") return { name: "customize", tab: "connectors" };
  if (first === "routines") return { name: "scheduled" };
  if (first === "today") return { name: "today" };
  if (["runs", "proof", "projects", "care", "automations", "artifacts", "scheduled", "files", "plan"].includes(first)) {
    return { name: first } as Route;
  }
  if (window.location.pathname.startsWith("/billing/")) return { name: "plan" };
  return { name: "home" };
}

export function go(path: string) { window.location.hash = path; }

const NAV: { route: Route["name"]; path: string; label: string; icon: typeof Search }[] = [
  { route: "today", path: "#/today", label: "Today", icon: Sun },
  { route: "projects", path: "#/projects", label: "Projects", icon: FolderClosed },
  { route: "care", path: "#/care", label: "Care", icon: HeartPulse },
  { route: "automations", path: "#/automations", label: "Automations", icon: Zap },
  { route: "artifacts", path: "#/artifacts", label: "Library", icon: Layers },
  { route: "scheduled", path: "#/scheduled", label: "Scheduled", icon: CalendarClock },
  { route: "customize", path: "#/customize", label: "Customize", icon: Blocks },
];

const TITLES: Record<Route["name"], string> = {
  home: "", today: "Today", runs: "Tasks", run: "Task", proof: "Proof", projects: "Projects", care: "Saker Care", automations: "Automations",
  artifacts: "Your library", scheduled: "Scheduled", customize: "Customize", files: "Files", plan: "Plan", settings: "Settings",
};

// Only one "Personal" project, even if the app starts twice at once (two tabs, or React's dev double-run).
let personalProject: Promise<Project> | null = null;
function createPersonalOnce(): Promise<Project> {
  personalProject ??= workApi.createProject("Personal").catch((e) => { personalProject = null; throw e; });
  return personalProject;
}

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
  const [recents, setRecents] = useState<Job[] | null>(null);
  const waitingCount = (recents ?? []).filter(j => WAITING_ON_YOU.has(j.status)).length;
  const [keysOpen, setKeysOpen] = useState(false);
  const [needsYou, setNeedsYou] = useState<Set<string>>(new Set());
  const [navOpen, setNavOpen] = useState(false);
  useEffect(() => {
    if (!navOpen) return;
    // Escape closes one thing at a time: an open menu, dialog or name box first, then the drawer. Listens in the
    // capture phase so it looks before that menu has closed itself.
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (document.querySelector('[role="menu"], [role="dialog"], [role="alertdialog"]')) return;
      if (e.target instanceof HTMLInputElement && e.target.getAttribute("aria-label") === "Chat name") return;
      setNavOpen(false);
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [navOpen]);
  // Desktop sidebar: collapse to icons, or drag its edge to resize. Both are remembered.
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("saker_rail_collapsed") === "1");
  const [railWidth, setRailWidth] = useState(() => Math.min(340, Math.max(200, Number(localStorage.getItem("saker_rail_width")) || 260)));
  useEffect(() => { localStorage.setItem("saker_rail_collapsed", collapsed ? "1" : "0"); }, [collapsed]);
  useEffect(() => { localStorage.setItem("saker_rail_width", String(railWidth)); }, [railWidth]);
  const startResize = (e: React.PointerEvent) => {
    e.preventDefault();
    const startX = e.clientX, startW = railWidth;
    const move = (ev: PointerEvent) => setRailWidth(Math.min(340, Math.max(200, startW + ev.clientX - startX)));
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); document.body.classList.remove("sk-resizing"); };
    document.body.classList.add("sk-resizing");
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };
  const [paletteOpen, setPaletteOpen] = useState(false);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPaletteOpen(v => !v); }
      if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === "o") { e.preventDefault(); window.location.hash = "#/"; }
      if ((e.ctrlKey || e.metaKey) && e.key === "/") { e.preventDefault(); setKeysOpen(v => !v); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const user = getUsernameFromToken() ?? "you";

  // "Make your own copy" on a shared page links to #/copy/<token>: copy it into Artifacts and open it.
  useEffect(() => {
    const take = () => {
      const token = window.location.hash.match(/^#\/copy\/([\w.~-]+)$/)?.[1];
      if (!token) return;
      window.location.hash = "#/artifacts";
      workApi.copySharedArtifact(token).then(made => openArtifact(made.id)).catch(() => undefined);
    };
    take();
    window.addEventListener("hashchange", take);
    return () => window.removeEventListener("hashchange", take);
  }, []);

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
    const title = TITLES[route.name];
    document.title = title ? `${title} · ${BRAND.ai}` : BRAND.ai;
  }, [route.name]);

  // Tasks always belong to a project. New accounts get a personal one; your last choice is remembered.
  useEffect(() => {
    let live = true;
    let timer = 0;
    const open = (attempt: number) => workApi.projects()
      .then(list => {
        if (!list.length) return createPersonalOnce();
        const saved = localStorage.getItem(PROJECT_KEY);
        return list.find(p => p.id === saved) ?? list[0];
      })
      .then(p => { if (live) setProject(p); })
      .catch(e => {
        // A busy server answers 429; wait and try again before showing an error.
        if (live && e instanceof ApiError && e.status === 429 && attempt < 4) {
          timer = window.setTimeout(() => void open(attempt + 1), (e.retryAfterSeconds ?? 2) * 1000);
        } else if (live) setProjectError(e instanceof Error ? e.message : "Couldn't open your workspace.");
      });
    void open(0);
    return () => { live = false; window.clearTimeout(timer); };
  }, []);
  const chooseProject = (p: Project) => { setProject(p); localStorage.setItem(PROJECT_KEY, p.id); };

  const refreshPulse = useCallback(() => {
    workApi.jobs().then(list => setRecents([...list.filter(j => j.starred), ...list.filter(j => !j.starred).slice(0, 20)])).catch(() => undefined);
    workApi.decisions().then(d => setNeedsYou(new Set((Array.isArray(d) ? d : []).map(x => x.job_id)))).catch(() => undefined);
  }, []);
  useOnReturn(() => { refreshPulse(); loadAccount(); });
  const { confirm, element: confirmDialog } = useConfirm();
  // The task header sticks right under the top bar, whatever its height on this screen.
  const topBar = useRef<HTMLElement>(null);
  useEffect(() => {
    const el = topBar.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const set = () => document.documentElement.style.setProperty("--fw-top-h", `${el.offsetHeight}px`);
    set();
    const watch = new ResizeObserver(set);
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  async function starTask(id: string, starred: boolean) {
    setRecents(list => list?.map(j => j.id === id ? { ...j, starred } : j) ?? list);
    await workApi.starJob(id, starred).catch(() => setRecents(list => list?.map(j => j.id === id ? { ...j, starred: !starred } : j) ?? list));
  }
  async function renameTask(id: string, title: string) {
    setRecents(list => list?.map(j => j.id === id ? { ...j, title } : j) ?? list);
    try { await workApi.renameJob(id, title); } catch { refreshPulse(); }
  }
  async function deleteTask(job: Job) {
    const ok = await confirm("Delete this chat?", {
      body: `“${(job.title || job.goal).slice(0, 80)}” and its steps will be deleted. Files it made stay in Artifacts.`,
      confirmLabel: "Delete", danger: true });
    if (!ok) return;
    try {
      if (job.status === "running" || job.status === "pending") await workApi.cancel(job.id);
      await workApi.deleteJob(job.id);
      setRecents(list => list?.filter(j => j.id !== job.id) ?? list);
      if (window.location.hash.includes(job.id)) window.location.hash = "#/";
    } catch { refreshPulse(); }
  }
  useEffect(() => {
    refreshPulse();
    const timer = window.setInterval(refreshPulse, 15000);
    return () => window.clearInterval(timer);
  }, [refreshPulse, route]);

  return (
    <div className={`fw-app sk-app ${collapsed ? "is-collapsed" : ""}`} style={{ ["--rail-w" as string]: `${collapsed ? 56 : railWidth}px` }}>
      <aside className={`fw-nav sk-nav ${navOpen ? "is-open" : ""}`} aria-label={BRAND.ai}>
        <div className="sk-rail-top">
          <AppSwitch compact={collapsed} />
          <button type="button" className="sk-rail-toggle" onClick={() => setCollapsed(v => !v)}
                  aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} title={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
            {collapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}
          </button>
        </div>
        <a href="#/" className="sk-new-row" aria-current={route.name === "home" ? "page" : undefined} title="New task">
          <span className="sk-new-plus"><Plus size={15} aria-hidden /></span><span className="sk-hide-collapsed">New task</span>
        </a>
        <button type="button" className="sk-nav-search" onClick={() => setPaletteOpen(true)} title="Search">
          <Search size={15} aria-hidden /><span className="sk-hide-collapsed">Search</span><kbd className="sk-hide-collapsed">{/Mac|iPhone|iPad/.test(navigator.platform) ? "⌘K" : "Ctrl K"}</kbd>
        </button>
        <nav className="fw-nav-list sk-nav-list">
          {NAV.map(item => {
            const Icon = item.icon;
            const active = route.name === item.route;
            return (
              <a key={item.route} href={item.path} className={active ? "is-active" : ""} aria-current={active ? "page" : undefined} title={item.label}>
                <Icon size={16} aria-hidden />
                <span className="fw-nav-label">{item.label}</span>
                {item.route === "today" && waitingCount > 0 && <span className="sk-nav-badge" aria-label={`${waitingCount} need you`}>{waitingCount}</span>}
              </a>
            );
          })}
        </nav>
        {recents && recents.some(j => j.starred) && (
          <section className="sk-recents sk-hide-collapsed" aria-labelledby="starred-title">
            <h2 id="starred-title">Starred</h2>
            <ul className="sk-chats">
              {recents.filter(j => j.starred).map(job => (
                <ChatRow key={job.id} title={job.title || job.goal} href={`#/run/${job.id}`} active={route.name === "run" && route.id === job.id}
                         starred onStar={on => starTask(job.id, on)}
                         onRename={title => renameTask(job.id, title)} onDelete={() => deleteTask(job)} />
              ))}
            </ul>
          </section>
        )}
        <section className="sk-recents sk-hide-collapsed" aria-labelledby="recents-title">
          <h2 id="recents-title">Recents
            {(() => { const n = recents?.filter(j => j.status === "running" || j.status === "pending").length ?? 0;
              return n > 0 ? <span className="sk-running-count" title="Tasks working right now"><span className="fw-dot" data-tone="live" aria-hidden />{n} running</span> : null; })()}
          </h2>
          {recents === null ? null : recents.length === 0
            ? <p className="sk-recents-empty">Your tasks show up here.</p>
            : <ul className="sk-chats">
                {recents.filter(j => !j.starred).map(job => {
                  const active = route.name === "run" && route.id === job.id;
                  const waiting = needsYou.has(job.id);
                  const t = waiting ? "needs" : tone(job.status);
                  return (
                    <ChatRow key={job.id} title={job.title || job.goal} href={`#/run/${job.id}`} active={active}
                             onStar={on => starTask(job.id, on)}
                             onRename={title => renameTask(job.id, title)} onDelete={() => deleteTask(job)}>
                      {(t === "live" || t === "needs") && <span className="fw-dot" data-tone={t} aria-label={waiting ? "Needs you" : "Working"} />}
                    </ChatRow>
                  );
                })}
              </ul>}
          {recents && recents.length > 0 && <a className="sk-recents-all" href="#/runs">All tasks</a>}
        </section>
        <div className="fw-nav-foot">
          <AccountMenu account={account} fallbackName={user} theme={theme} onTheme={setTheme} onSignOut={signOut} />
        </div>
        {!collapsed && <div className="sk-rail-splitter" role="separator" aria-orientation="vertical" aria-label="Resize sidebar"
                            onPointerDown={startResize} onDoubleClick={() => setRailWidth(260)} />}
      </aside>
      {navOpen && <button type="button" className="sk-scrim" aria-label="Close navigation" onClick={() => setNavOpen(false)} />}

      <ArtifactHost />
      <UpdateNotice />
      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} onMode={setDefaultMode} onTheme={setTheme} />
      {confirmDialog}
      {keysOpen && <ShortcutsDialog onClose={() => setKeysOpen(false)} items={[
        ["New task", ["Mod", "Shift", "O"]], ["Search tasks and pages", ["Mod", "K"]], ["Send", ["Enter"]], ["New line", ["Shift", "Enter"]],
        ["Close a menu or dialog", ["Esc"]], ["Show shortcuts", ["Mod", "/"]],
      ]} />}
      <div className="fw-main">
        <header className="fw-top sk-top" ref={topBar}>
          <button type="button" className="fw-menu" aria-label="Open navigation" onClick={() => setNavOpen(v => !v)}>
            <span /><span /><span />
          </button>
          <div className="sk-top-title">
            {project && route.name === "home" && <a href="#/projects" className="sk-project-chip"><FolderClosed size={13} aria-hidden />{project.name}</a>}
          </div>
          <div className="fw-top-right"><NotificationBell /></div>
        </header>

        <main className="fw-content" id="main">
          {projectError && <p className="fw-banner fw-banner-error">{projectError} Reload to try again.</p>}
          {!project && !projectError && <div className="fw-loading" aria-live="polite">Opening your workspace…</div>}
          {project && route.name === "home" && (
            <Home project={project} mode={defaultMode} onMode={setDefaultMode} onStarted={refreshPulse} plan={plan} username={account?.username ?? user} name={account?.display_name} />
          )}
          {project && route.name === "runs" && <RunsView />}
          {project && route.name === "run" && (
            <TaskPage key={route.id} jobId={route.id} onChange={refreshPulse} plan={plan} />
          )}
          {project && route.name === "proof" && <ProofLibrary metrics={null} />}
          {project && route.name === "today" && <Today project={project} />}
          {project && route.name === "projects" && <Projects active={project} onActive={chooseProject} />}
          {project && route.name === "automations" && <Routines project={project} kind="automations" />}
          {project && route.name === "scheduled" && <Routines project={project} kind="scheduled" />}
          {route.name === "artifacts" && <Artifacts />}
          {route.name === "care" && <CareHome />}
          {route.name === "customize" && <Customize tab={route.tab} />}
          {project && route.name === "files" && <FilesView project={project} />}
          {route.name === "plan" && <PlanView />}
          {route.name === "settings" && (
            <Settings section={route.section} account={account} onAccount={loadAccount} theme={theme} onTheme={setTheme}
                      defaultMode={defaultMode} onDefaultMode={setDefaultMode} onSignOut={signOut} />
          )}
        </main>
      </div>
    </div>
  );
}
