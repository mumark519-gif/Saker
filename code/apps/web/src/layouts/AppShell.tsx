import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { usePageTitle } from "../lib/pageTitle";
import { Menu, X, Bot, FolderGit2, PanelLeftClose, PanelLeftOpen, Plus, Blocks, Search, Sparkles, Workflow, ScanSearch } from "lucide-react";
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
import ChatRow from "../components/ChatRow";
import ShortcutsDialog from "../components/ShortcutsDialog";
import { useToast } from "../lib/toast";
import { useIdeDialog } from "../ide/useIdeDialog";

type Conv = { id: string; title: string; snippet: string; updated_at: string | null };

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
  const [running, setRunning] = useState(0);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  // On phones the sidebar is a drawer; close it whenever the page changes.
  useEffect(() => { setMobileOpen(false); }, [location.pathname, location.search]);
  const desktop = isDesktopShell();
  const rail = useResizable("app-rail", 260, 200, 340);
  const [starred, setStarred] = useState<Set<string>>(new Set());
  const [keysOpen, setKeysOpen] = useState(false);
  const toast = useToast();

  useEffect(() => {
    localStorage.setItem("saker_rail_collapsed", collapsed ? "1" : "0");
  }, [collapsed]);

  useEffect(() => {
    void api.credits().then(setCredits).catch(() => setCredits(null));
    loadChats();
    void api.agentTasks(undefined, undefined, "running").then((t) => setRunning(t.length)).catch(() => setRunning(0));
    // A chat started or finished elsewhere on the page: refresh Recents.
    window.addEventListener("saker:chats-changed", loadChats);
    return () => window.removeEventListener("saker:chats-changed", loadChats);
  }, []);
  function loadChats() {
    void api.conversations().then((r) => setChats(r.conversations)).catch(() => setChats([]));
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
                  {chats.filter((c) => starred.has(c.id)).map((c) => (
                    <ChatRow key={c.id} title={c.title || c.snippet || "Untitled chat"} active={location.search.includes(c.id)}
                             onOpen={() => nav(`/app/chat?c=${c.id}`)} starred onStar={(on) => starChat(c.id, on)} onShare={() => shareChat(c.id)}
                             onRename={(title) => renameChat(c.id, title)} onDelete={() => deleteChat(c)} />
                  ))}
                </ul>
              </section>
            )}
            <section className="sk-rail-recent" aria-label="Recent chats">
              <h2>Recents</h2>
              {chats.length === 0 ? <p className="rail-empty">Your chats appear here.</p> : (
                <ul className="sk-chats">
                  {chats.filter((c) => !starred.has(c.id)).slice(0, 20).map((c) => (
                    <ChatRow key={c.id} title={c.title || c.snippet || "Untitled chat"} active={location.search.includes(c.id)}
                             onOpen={() => nav(`/app/chat?c=${c.id}`)} onStar={(on) => starChat(c.id, on)} onShare={() => shareChat(c.id)}
                             onRename={(title) => renameChat(c.id, title)} onDelete={() => deleteChat(c)} />
                  ))}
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
      {dialog.element}
      <AppCommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} />
      <ProjectPicker
        open={pickerOpen}
        onClose={() => setPickerOpen(false)}
        title="Open in Saker Code IDE"
        onSelect={(p: Project) => nav(`/app/ide/${p.id}`)}
      />
      {keysOpen && <ShortcutsDialog onClose={() => setKeysOpen(false)} items={[
        ["New chat", ["Mod", "Shift", "O"]], ["Search chats and pages", ["Mod", "K"]], ["Send", ["Enter"]], ["New line", ["Shift", "Enter"]],
        ["Switch mode (Agent, Plan, Ask…)", ["Shift", "Tab"]], ["Mention a file", ["@"]], ["Commands and skills", ["/"]],
        ["Close a menu or dialog", ["Esc"]], ["Show shortcuts", ["Mod", "/"]],
      ]} />}
    </div>
  );
}
