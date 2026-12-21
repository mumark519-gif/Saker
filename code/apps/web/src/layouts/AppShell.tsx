import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { usePageTitle } from "../lib/pageTitle";
import { Code2, Download, RotateCw, ArrowLeft, Menu, X, Bot, FolderGit2, PanelLeftClose, PanelLeftOpen, Plus, Blocks, Search, Sparkles, Workflow, ScanSearch, ChevronRight, Folder, FolderOpen } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { desktopUpdate, isDesktopShell, onDesktopUpdate, openDesktopUpdate, type UpdateStatus } from "../lib/desktop";
import { useResizable } from "../ide/useResizable";
import { IconButton } from "../components/ui/IconButton";
import AppCommandPalette from "../components/AppCommandPalette";
import type { Project } from "../lib/api";
import AppSwitch from "../components/AppSwitch";
import AccountMenu from "../components/AccountMenu";
import ChatRow from "../components/ChatRow";
import ShortcutsDialog from "../components/ShortcutsDialog";
import { useToast } from "../lib/toast";
import { useIdeDialog } from "../ide/useIdeDialog";

type Conv = { id: string; title: string; snippet: string; updated_at: string | null; project_id?: string | null };

function readProject(): string { try { return localStorage.getItem("saker_code_project") || ""; } catch { return ""; } }
function readOpen(): Set<string> {
  try { return new Set(JSON.parse(localStorage.getItem("saker_rail_open_projects") || "[]")); } catch { return new Set(); }
}

const MODKEY = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘" : "Ctrl";

const NAV = [
  { to: "/app/agents", label: "Agents", hint: "Background agents that prove their changes", icon: Bot, match: (p: string) => p.startsWith("/app/agents") },
  { to: "/app/projects", label: "Projects", hint: "Your repositories and workspaces", icon: FolderGit2, match: (p: string) => p.startsWith("/app/projects") },
  { to: "/app/reviews", label: "Code review", hint: "Several reviewers check a pull request", icon: ScanSearch, match: (p: string) => p.startsWith("/app/reviews") },
  { to: "/app/automations", label: "Automations", hint: "Agents that run on a schedule or trigger", icon: Workflow, match: (p: string) => p.startsWith("/app/automations") },
  { to: "/app/customize", label: "Customize", hint: "Skills, rules, extensions and MCP servers", icon: Blocks, match: (p: string) => p.startsWith("/app/customize") },
  { to: "/app/models", label: "Models", hint: "Models and your own keys", icon: Sparkles, match: (p: string) => p.startsWith("/app/models") },
];

export default function AppShell() {
  const nav = useNavigate();
  const location = useLocation();
  usePageTitle(location.pathname);
  const [credits, setCredits] = useState<import("../lib/usage").UsageStatus | null>(null);
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("saker_rail_collapsed") === "1");
  const [chats, setChats] = useState<Conv[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [activeProject, setActiveProject] = useState<string>(readProject);
  const [openProjects, setOpenProjects] = useState<Set<string>>(readOpen);
  const [running, setRunning] = useState(0);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  // On phones the sidebar is a drawer; close it whenever the page changes.
  useEffect(() => { setMobileOpen(false); }, [location.pathname, location.search]);
  const desktop = isDesktopShell();
  const rail = useResizable("app-rail", 260, 200, 340);
  const [starred, setStarred] = useState<Set<string>>(new Set());
  const [keysOpen, setKeysOpen] = useState(false);
  const toast = useToast();
  const [update, setUpdate] = useState<UpdateStatus | null>(null);
  useEffect(() => {
    if (!desktop) return;
    const check = () => void desktopUpdate().then(setUpdate);
    check();
    const t = window.setInterval(check, 30 * 60_000);
    const off = onDesktopUpdate(setUpdate);
    return () => { window.clearInterval(t); off(); };
  }, [desktop]);

  useEffect(() => {
    localStorage.setItem("saker_rail_collapsed", collapsed ? "1" : "0");
  }, [collapsed]);

  useEffect(() => {
    void api.credits().then(setCredits).catch(() => setCredits(null));
    loadChats();
    void api.agentTasks(undefined, undefined, "running").then((t) => setRunning(t.length)).catch(() => setRunning(0));
    // A chat started or finished elsewhere on the page: refresh Recents.
    window.addEventListener("saker:chats-changed", loadChats);
    // A project picked in the chat (or cloned, or opened) shows here, open, with its chats under it.
    function onProject(e: Event) {
      const id = String((e as CustomEvent).detail || "");
      setActiveProject(id);
      if (id) setOpenProjects((s) => (s.has(id) ? s : new Set(s).add(id)));
      void api.projects().then(setProjects).catch(() => undefined);
    }
    window.addEventListener("saker:project-changed", onProject);
    return () => {
      window.removeEventListener("saker:chats-changed", loadChats);
      window.removeEventListener("saker:project-changed", onProject);
    };
  }, []);
  useEffect(() => {
    try { localStorage.setItem("saker_rail_open_projects", JSON.stringify([...openProjects].slice(-50))); } catch { /* storage unavailable */ }
  }, [openProjects]);
  function toggleProject(id: string) {
    setOpenProjects((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  }
  function loadChats() {
    void api.conversations().then((r) => setChats(r.conversations)).catch(() => setChats([]));
    void api.projects().then(setProjects).catch(() => setProjects([]));
    void api.getPreferences().then((p) => setStarred(new Set(Array.isArray(p.data.starred_chats) ? p.data.starred_chats.map(String) : []))).catch(() => undefined);
  }
  async function shareChat(id: string) {
    try {
      const r = await api.shareConversation(id);
      const link = `${window.location.origin}${r.path}`;
      await navigator.clipboard?.writeText(link).catch(() => undefined);
      toast.push({ title: "Link copied", body: "Anyone with the link can read this chat. Share it again from the menu to get the same link.", tone: "success" });
    } catch {
      toast.push({ title: "Couldn't share this chat", tone: "error" });
    }
  }
  async function starChat(id: string, on: boolean) {
    const next = new Set(starred);
    if (on) next.add(id); else next.delete(id);
    setStarred(next);
    try { await api.putPreferences({ starred_chats: [...next].slice(-200) }); } catch { /* stays starred for this visit */ }
  }

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen(true);
      }
      if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === "o") { e.preventDefault(); nav("/app/chat"); }
      if ((e.ctrlKey || e.metaKey) && e.key === "/") { e.preventDefault(); setKeysOpen((v) => !v); }
      if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === "e") { e.preventDefault(); nav("/app/ide"); }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const dialog = useIdeDialog();
  async function renameChat(id: string, title: string) {
    setChats((list) => list.map((c) => (c.id === id ? { ...c, title } : c)));
    try { await api.renameConversation(id, title); } catch { loadChats(); }
  }
  async function deleteChat(c: Conv) {
    const ok = await dialog.confirm({ title: "Delete this chat?", description: `“${(c.title || c.snippet || "Untitled chat").slice(0, 80)}” will be deleted.`, confirmLabel: "Delete", danger: true });
    if (!ok) return;
    try {
      await api.deleteConversation(c.id);
      setChats((list) => list.filter((x) => x.id !== c.id));
      if (location.search.includes(c.id)) nav("/app/chat");
    } catch { /* the chat stays listed if deletion failed */ }
  }

  // The tighter of the 5-hour and weekly limits.
  const usedPct = credits?.session && credits.weekly ? Math.max(credits.session.percent, credits.weekly.percent) : 0;

  const width = collapsed ? 56 : rail.size;

  // Pages other than a new chat get a Back button in the phone header (back where you came from, or to a new chat).
  const subPage = !(location.pathname === "/app" || (location.pathname.startsWith("/app/chat") && !location.search));
  function goBack() {
    const idx = (window.history.state as { idx?: number } | null)?.idx;
    if (typeof idx === "number" && idx > 0) nav(-1); else nav("/app/chat");
  }

  // Projects: each folder or repo with its own chats under it (a parallel session counts as its parent).
  const byId = new Map(projects.map((p) => [p.id, p]));
  const home = (id: string | null | undefined) => {
    const p = id ? byId.get(id) : undefined;
    return p?.parent_project_id && byId.has(p.parent_project_id) ? p.parent_project_id : p?.id;
  };
  const grouped = new Map<string, Conv[]>();
  const loose: Conv[] = [];
  for (const c of chats) {
    if (starred.has(c.id)) continue;
    const pid = home(c.project_id);
    if (pid) grouped.set(pid, [...(grouped.get(pid) || []), c]); else loose.push(c);
  }
  const activeHome = home(activeProject);
  const projectRows = projects
    .filter((p) => !p.parent_project_id && (grouped.has(p.id) || p.id === activeHome))
    .sort((a, b) => (a.id === activeHome ? -1 : b.id === activeHome ? 1 : 0)
      || String(grouped.get(b.id)?.[0]?.updated_at || b.created_at).localeCompare(String(grouped.get(a.id)?.[0]?.updated_at || a.created_at)));
  const chatRow = (c: Conv, isStarred = false) => (
    <ChatRow key={c.id} title={c.title || c.snippet || "Untitled chat"} active={location.search.includes(c.id)}
             onOpen={() => nav(`/app/chat?c=${c.id}`)} starred={isStarred} onStar={(on) => starChat(c.id, on)} onShare={() => shareChat(c.id)}
             onRename={(title) => renameChat(c.id, title)} onDelete={() => deleteChat(c)} />
  );

  return (
    <div className={`app-shell premium-shell ${mobileOpen ? "is-nav-open" : ""}`} style={{ ["--rail-w" as string]: `${width}px` }}>
      <header className="app-mobile-bar">
        <span className="app-mobile-left">
          {subPage && (
            <button type="button" className="app-mobile-menu" aria-label="Back" title="Back" onClick={goBack}><ArrowLeft size={18} /></button>
          )}
          <button type="button" className="app-mobile-menu" aria-label={mobileOpen ? "Close menu" : "Open menu"} aria-expanded={mobileOpen} onClick={() => setMobileOpen((v) => !v)}>
            {mobileOpen ? <X size={18} /> : <Menu size={18} />}
          </button>
        </span>
        <strong>Saker <span>Code</span></strong>
        <button type="button" className="app-mobile-menu" aria-label="Search" onClick={() => setPaletteOpen(true)}><Search size={17} /></button>
      </header>
      {mobileOpen && <div className="app-mobile-scrim" onClick={() => setMobileOpen(false)} />}
      <aside className={`app-rail sk-rail ${collapsed ? "collapsed" : ""}`} style={{ width }}>
        <div className="rail-top">
          <AppSwitch compact={collapsed} />
          {!collapsed && (
            <IconButton label="Collapse sidebar" onClick={() => setCollapsed(true)}>
              <PanelLeftClose size={15} />
            </IconButton>
          )}
        </div>
        {collapsed && <IconButton label="Expand sidebar" onClick={() => setCollapsed(false)}><PanelLeftOpen size={15} /></IconButton>}
        <NavLink to="/app/chat" className="sk-new-row" title="New chat"
                 aria-current={location.pathname === "/app" || (location.pathname.startsWith("/app/chat") && !location.search) ? "page" : undefined}>
          <span className="sk-new-plus"><Plus size={15} aria-hidden /></span>{!collapsed && <span>New chat</span>}
        </NavLink>
        {!collapsed && (
          <button type="button" className="sk-rail-search" onClick={() => setPaletteOpen(true)}>
            <Search size={14} aria-hidden /><span>Search</span><kbd>{/Mac|iPhone|iPad/.test(navigator.platform) ? "⌘K" : "Ctrl K"}</kbd>
          </button>
        )}

        <div className="rail-scroll">
          <nav className="sk-rail-nav" aria-label="Saker Code">
            {NAV.map((item) => {
              const Icon = item.icon;
              const active = item.match(location.pathname);
              return (
                <NavLink key={item.to} to={item.to} className={active ? "is-active" : ""} aria-current={active ? "page" : undefined} title={item.hint}>
                  <Icon size={16} aria-hidden />
                  {!collapsed && <span className="sk-rail-label">{item.label}</span>}
                  {item.to === "/app/agents" && running > 0 && <span className="sk-rail-count" aria-label={`${running} running`}>{running}</span>}
                </NavLink>
              );
            })}
          </nav>

          {!collapsed && (
            <>
            {chats.some((c) => starred.has(c.id)) && (
              <section className="sk-rail-recent" aria-label="Starred chats">
                <h2>Starred</h2>
                <ul className="sk-chats">
                  {chats.filter((c) => starred.has(c.id)).map((c) => chatRow(c, true))}
                </ul>
              </section>
            )}
            {projectRows.length > 0 && (
              <section className="sk-rail-recent sk-rail-projects" aria-label="Projects">
                <h2>Projects</h2>
                <ul className="sk-projects">
                  {projectRows.map((p) => {
                    const open = openProjects.has(p.id);
                    const list = grouped.get(p.id) || [];
                    const Icon = open ? FolderOpen : Folder;
                    return (
                      <li key={p.id} className={`sk-project ${p.id === activeHome ? "is-current" : ""}`}>
                        <div className="sk-project-row">
                          <button type="button" className="sk-project-toggle" aria-expanded={open} onClick={() => toggleProject(p.id)}
                                  title={p.local_path || p.github_repo || p.name}>
                            <ChevronRight size={13} className="sk-project-caret" aria-hidden />
                            <Icon size={15} aria-hidden />
                            <span className="sk-project-name">{p.name}</span>
                            {list.length > 0 && <span className="sk-project-count">{list.length}</span>}
                          </button>
                          <button type="button" className="sk-project-new" aria-label={`New chat in ${p.name}`} title={`New chat in ${p.name}`}
                                  onClick={() => { setOpenProjects((s) => new Set(s).add(p.id)); nav(`/app/chat?project=${p.id}`); }}>
                            <Plus size={14} aria-hidden />
                          </button>
                        </div>
                        {open && (list.length === 0
                          ? <p className="rail-empty sk-project-empty">No chats in this project yet.</p>
                          : <ul className="sk-chats sk-project-chats">{list.slice(0, 30).map((c) => chatRow(c))}</ul>)}
                      </li>
                    );
                  })}
                </ul>
              </section>
            )}
            <section className="sk-rail-recent" aria-label="Recent chats">
              <h2>Recents</h2>
              {loose.length === 0 ? <p className="rail-empty">{projectRows.length ? "Chats outside a project appear here." : "Your chats appear here."}</p> : (
                <ul className="sk-chats">
                  {loose.slice(0, 20).map((c) => chatRow(c))}
                </ul>
              )}
            </section>
            </>
          )}
        </div>

        <div className="rail-foot">
          <AccountMenu
            collapsed={collapsed}
            desktop={desktop}
            usedPct={credits ? usedPct : null}
            onToggleRail={() => setCollapsed((v) => !v)}
            onOpenIde={() => nav("/app/ide")}
          />
        </div>
      </aside>
      {!collapsed && <div className="app-rail-splitter" onMouseDown={rail.beginDrag("x")} />}
      <main className="app-main">
        <div className="app-topbar">
          <span className="app-topbar-title" />
          <span className="app-topbar-right">
            {update?.ready ? (
              <button type="button" className="app-topbar-update is-ready" onClick={() => void openDesktopUpdate()}
                      title={`Saker ${update.latest} is downloaded. Relaunch to start using it.`}>
                <RotateCw size={13} aria-hidden />Relaunch to update
              </button>
            ) : update?.available && update.progress == null && (
              <button type="button" className="app-topbar-update" onClick={() => void openDesktopUpdate()}
                      title={update.store ? "Get the new version from the Microsoft Store" : "Download the new version"}>
                <Download size={13} aria-hidden />Update to {update.latest}
              </button>
            )}
            <button type="button" className="app-topbar-ide" onClick={() => nav("/app/ide")} title={`Open a project in Saker Editor (${MODKEY}+Shift+E)`}>
              <Code2 size={15} aria-hidden /><span>Saker Editor</span>
            </button>
          </span>
        </div>
        <div className="app-main-body">
          <Outlet />
        </div>
      </main>
      {dialog.element}
      <AppCommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} />
      {keysOpen && <ShortcutsDialog onClose={() => setKeysOpen(false)} items={[
        ["New chat", ["Mod", "Shift", "O"]], ["Search chats and pages", ["Mod", "K"]], ["Send", ["Enter"]], ["New line", ["Shift", "Enter"]],
        ["Switch mode (Agent, Plan, Ask…)", ["Shift", "Tab"]], ["Mention a file", ["@"]], ["Commands and skills", ["/"]],
        ["Open Saker Editor", ["Mod", "Shift", "E"]], ["Close a menu or dialog", ["Esc"]], ["Show shortcuts", ["Mod", "/"]],
      ]} />}
    </div>
  );
}
