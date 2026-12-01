import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { ChevronLeft, ChevronRight, FolderGit2, MessageSquare, Puzzle, Search, Sparkles, Workflow, Plus } from "lucide-react";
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

export default function AppShell() {
  const nav = useNavigate();
  const location = useLocation();
  const [credits, setCredits] = useState<{ balance: number; monthly_grant: number } | null>(null);
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("kernel_rail_collapsed") === "1");
  const [chats, setChats] = useState<Conv[]>([]);
  const [projects, setProjects] = useState<{ id: string; name: string; github_repo: string | null }[]>([]);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const desktop = isDesktopShell();
  const rail = useResizable("app-rail", 220, 180, 300);

  useEffect(() => {
    localStorage.setItem("kernel_rail_collapsed", collapsed ? "1" : "0");
  }, [collapsed]);

  useEffect(() => {
    void api.credits().then((c) => setCredits({ balance: c.balance, monthly_grant: c.monthly_grant })).catch(() => setCredits(null));
    void api.conversations().then((r) => setChats(r.conversations.slice(0, 16))).catch(() => setChats([]));
    void api.projects().then((p) => setProjects(p.slice(0, 10))).catch(() => setProjects([]));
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

  const usedPct = credits
    ? Math.min(100, Math.round(((credits.monthly_grant - credits.balance) / Math.max(1, credits.monthly_grant)) * 100))
    : 0;

  const width = collapsed ? 48 : rail.size;

  return (
    <div className="app-shell premium-shell" style={{ ["--rail-w" as string]: `${width}px` }}>
      <aside className={`app-rail ${collapsed ? "collapsed" : ""}`} style={{ width }}>
        <div className="rail-top">
          <AppSwitch compact={collapsed} />
          <IconButton label={collapsed ? "Expand sidebar" : "Collapse sidebar"} onClick={() => setCollapsed((v) => !v)}>
            {collapsed ? <ChevronRight size={14} /> : <ChevronLeft size={14} />}
          </IconButton>
        </div>
        {!collapsed && (
          <div className="rail-actions">
            <button type="button" className="rail-new" onClick={() => nav("/app/chat")}>
              <Plus size={15} /> New chat
            </button>
            <IconButton label="Search and commands (Ctrl/Cmd+K)" onClick={() => setPaletteOpen(true)}>
              <Search size={14} />
            </IconButton>
            {desktop ? (
              <IconButton label="Open IDE project" onClick={() => setPickerOpen(true)}>
                <FolderGit2 size={14} />
              </IconButton>
            ) : null}
          </div>
        )}

        <div className="rail-scroll">
          <nav className="rail-section">
            <NavLink to="/app/chat" end={false} className={({ isActive }) => (isActive || location.pathname === "/app" ? "rail-link active" : "rail-link")} title="Chats">
              <MessageSquare size={15} />
              {!collapsed && <span>Chats</span>}
            </NavLink>
            <NavLink to="/app/automations" className={({ isActive }) => (isActive ? "rail-link active" : "rail-link")} title="Automations">
              <Workflow size={15} />
              {!collapsed && <span>Automations</span>}
            </NavLink>
            <NavLink to="/app/customize" className={({ isActive }) => (isActive ? "rail-link active" : "rail-link")} title="Customize">
              <Puzzle size={15} />
              {!collapsed && <span>Customize</span>}
            </NavLink>
            <NavLink to="/app/models" className={({ isActive }) => (isActive ? "rail-link active" : "rail-link")} title="Models">
              <Sparkles size={15} />
              {!collapsed && <span>Models</span>}
            </NavLink>
          </nav>

          {!collapsed && (
            <>
              <div className="rail-label">Chats</div>
              <div className="rail-list">
                {chats.length === 0 && <p className="rail-empty">No chats yet</p>}
                {chats.map((c) => (
                  <button key={c.id} type="button" className="rail-item" onClick={() => nav(`/app/chat?c=${c.id}`)} title={c.title}>
                    {c.title || c.snippet || "Untitled"}
                  </button>
                ))}
              </div>

              <div className="rail-label">Projects</div>
              <div className="rail-list">
                <NavLink to="/app/projects" className="rail-item link">
                  <FolderGit2 size={12} /> All projects
                </NavLink>
                {projects.length === 0 && <p className="rail-empty">No projects</p>}
                {projects.map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    className="rail-item"
                    onClick={() => nav(desktop ? `/app/ide/${p.id}` : `/app/agents/${p.id}`)}
                    title={p.github_repo || p.name}
                  >
                    {p.github_repo || p.name}
                  </button>
                ))}
              </div>
            </>
          )}
        </div>

        <div className="rail-foot">
          {!collapsed && credits != null && (
            <button type="button" className="usage-foot" title={`${usedPct}% of monthly credits used`} onClick={() => nav("/app/settings/usage")}>
              <svg width="16" height="16" viewBox="0 0 22 22" aria-hidden>
                <circle cx="11" cy="11" r="8" fill="none" stroke="currentColor" strokeOpacity="0.25" strokeWidth="2.5" />
                <circle
                  cx="11"
                  cy="11"
                  r="8"
                  fill="none"
                  stroke="var(--accent)"
                  strokeWidth="2.5"
                  strokeLinecap="round"
                  strokeDasharray={`${2 * Math.PI * 8}`}
                  strokeDashoffset={`${2 * Math.PI * 8 * (1 - usedPct / 100)}`}
                  transform="rotate(-90 11 11)"
                />
              </svg>
              {!collapsed && <span className="usage-foot-text"><strong>{100 - usedPct}%</strong> of monthly credits left</span>}
            </button>
          )}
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
