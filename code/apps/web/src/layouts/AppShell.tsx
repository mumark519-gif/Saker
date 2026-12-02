import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { usePageTitle } from "../lib/pageTitle";
import { Menu, X, Bot, Trash2, FolderGit2, PanelLeftClose, PanelLeftOpen, Puzzle, Search, Sparkles, Workflow, SquarePen } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { isDesktopShell } from "../lib/desktop";
import { useResizable } from "../ide/useResizable";
import { IconButton } from "../components/ui/IconButton";
import AppCommandPalette from "../components/AppCommandPalette";
import ProjectPicker from "../components/ProjectPicker";
import type { Project } from "../lib/api";
import AppSwitch from "../components/AppSwitch";
import AccountMenu from "../components/AccountMenu";

type Conv = { id: string; title: string; snippet: string; updated_at: string | null };

const NAV = [
  { to: "/app/chat", label: "New chat", hint: "Ask, plan or review", icon: SquarePen, match: (p: string) => p === "/app" || p.startsWith("/app/chat") },
  { to: "/app/agents", label: "Agents", hint: "Background agents that prove their changes", icon: Bot, match: (p: string) => p.startsWith("/app/agents") },
  { to: "/app/projects", label: "Projects", hint: "Your repositories and workspaces", icon: FolderGit2, match: (p: string) => p.startsWith("/app/projects") },
  { to: "/app/automations", label: "Automations", hint: "Agents that run on a schedule or trigger", icon: Workflow, match: (p: string) => p.startsWith("/app/automations") },
  { to: "/app/customize", label: "Skills and tools", hint: "Skills, rules, extensions and MCP servers", icon: Puzzle, match: (p: string) => p.startsWith("/app/customize") },
  { to: "/app/models", label: "Models", hint: "Models and your own keys", icon: Sparkles, match: (p: string) => p.startsWith("/app/models") },
];

export default function AppShell() {
  const nav = useNavigate();
  const location = useLocation();
  usePageTitle(location.pathname);
  const [credits, setCredits] = useState<{ balance: number; monthly_grant: number } | null>(null);
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("saker_rail_collapsed") === "1");
  const [chats, setChats] = useState<Conv[]>([]);
  const [running, setRunning] = useState(0);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  // On phones the sidebar is a drawer; close it whenever the page changes.
  useEffect(() => { setMobileOpen(false); }, [location.pathname, location.search]);
  const desktop = isDesktopShell();
  const rail = useResizable("app-rail", 220, 180, 300);

  useEffect(() => {
    localStorage.setItem("saker_rail_collapsed", collapsed ? "1" : "0");
  }, [collapsed]);

  useEffect(() => {
    void api.credits().then((c) => setCredits({ balance: c.balance, monthly_grant: c.monthly_grant })).catch(() => setCredits(null));
    void api.conversations().then((r) => setChats(r.conversations.slice(0, 14))).catch(() => setChats([]));
    void api.agentTasks(undefined, undefined, "running").then((t) => setRunning(t.length)).catch(() => setRunning(0));
  }, []);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen(true);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const [confirming, setConfirming] = useState<string | null>(null);
  async function deleteChat(id: string) {
    // First click asks, second click deletes.
    if (confirming !== id) { setConfirming(id); window.setTimeout(() => setConfirming((c) => (c === id ? null : c)), 3000); return; }
    setConfirming(null);
    try {
      await api.deleteConversation(id);
      setChats((list) => list.filter((c) => c.id !== id));
      if (location.search.includes(id)) nav("/app/chat");
    } catch { /* the chat stays listed if deletion failed */ }
  }

  const usedPct = credits
    ? Math.min(100, Math.round(((credits.monthly_grant - credits.balance) / Math.max(1, credits.monthly_grant)) * 100))
    : 0;

  const width = collapsed ? 48 : rail.size;

  return (
    <div className={`app-shell premium-shell ${mobileOpen ? "is-nav-open" : ""}`} style={{ ["--rail-w" as string]: `${width}px` }}>
      <header className="app-mobile-bar">
        <button type="button" className="app-mobile-menu" aria-label={mobileOpen ? "Close menu" : "Open menu"} aria-expanded={mobileOpen} onClick={() => setMobileOpen((v) => !v)}>
          {mobileOpen ? <X size={18} /> : <Menu size={18} />}
        </button>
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
        {collapsed ? (
          <IconButton label="Expand sidebar" onClick={() => setCollapsed(false)}><PanelLeftOpen size={15} /></IconButton>
        ) : (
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
            <section className="sk-rail-recent" aria-label="Recent chats">
              <h2>Recent</h2>
              {chats.length === 0 ? <p className="rail-empty">Your chats appear here.</p> : (
                <ul>
                  {chats.map((c) => (
                    <li key={c.id} className="sk-rail-chat">
                      <button type="button" onClick={() => nav(`/app/chat?c=${c.id}`)} title={c.title}
                              className={location.search.includes(c.id) ? "is-active" : ""}>
                        {c.title || c.snippet || "Untitled chat"}
                      </button>
                      <button type="button" className={`sk-rail-del ${confirming === c.id ? "is-confirming" : ""}`}
                              aria-label={confirming === c.id ? "Click again to delete" : `Delete ${c.title || "chat"}`}
                              title={confirming === c.id ? "Click again to delete" : "Delete chat"}
                              onClick={() => void deleteChat(c.id)}>{confirming === c.id ? "Delete" : <Trash2 size={13} />}</button>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}
        </div>

        <div className="rail-foot">
          <AccountMenu
            collapsed={collapsed}
            desktop={desktop}
            usedPct={credits ? usedPct : null}
            onToggleRail={() => setCollapsed((v) => !v)}
            onOpenIde={() => setPickerOpen(true)}
          />
        </div>
      </aside>
      {!collapsed && <div className="app-rail-splitter" onMouseDown={rail.beginDrag("x")} />}
      <main className="app-main">
        <div className="app-main-body">
          <Outlet />
        </div>
      </main>
      <AppCommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} />
      <ProjectPicker
        open={pickerOpen}
        onClose={() => setPickerOpen(false)}
        title="Open in Saker Code IDE"
        onSelect={(p: Project) => nav(`/app/ide/${p.id}`)}
      />
    </div>
  );
}
