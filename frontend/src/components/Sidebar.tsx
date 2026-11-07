import { useEffect, useId, useMemo, useRef, useState } from "react";
import { ChatSummary, deleteChat, getHelp, getSubscription, listChats, listProjects, logout, renameChat, searchChats, type Project } from "../lib/api";
import type { ProductSurface, ThemeMode } from "../app/App";
import { secondaryNavigationGroups } from "../lib/productNavigation";
import ProductSwitcher from "./ProductSwitcher";
import { Icon } from "./ProductView";
import ConfirmDialog from "./ConfirmDialog";

type Item = { id: ProductSurface; label: string; icon: string };

const primaryNavigation: Item[] = [
  { id: "projects", label: "Projects", icon: "folder" },
  { id: "artifacts", label: "Library", icon: "file" },
  { id: "skills", label: "Customize", icon: "spark" },
];


export default function Sidebar(props: {
  activeSurface: ProductSurface;
  activeChatId: number | null;
  onNavigate: (s: ProductSurface) => void;
  onSelectChat: (id: number) => void;
  onNewChat: () => void;
  refreshKey: number;
  username: string;
  onLoggedOut: () => void;
  theme: ThemeMode;
  onThemeChange: (t: ThemeMode) => void;
  onSearch: () => void;
}) {
  const [chats, setChats] = useState<ChatSummary[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [query, setQuery] = useState("");
  const [projectsOpen, setProjectsOpen] = useState(true);
  const [chatsOpen, setChatsOpen] = useState(true);
  const [expandedProjects, setExpandedProjects] = useState<Record<string, boolean>>({});
  const [moreOpen, setMoreOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const [accountPlan, setAccountPlan] = useState<string | null>(null);
  const [planLoading, setPlanLoading] = useState(true);
  const [planUnavailable, setPlanUnavailable] = useState(false);
  const [loading, setLoading] = useState(true);
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return typeof localStorage !== "undefined" && localStorage.getItem("falcon.sidebar.collapsed") === "1";
    } catch {
      return false;
    }
  });
  useEffect(() => {
    try {
      if (typeof localStorage !== "undefined") localStorage.setItem("falcon.sidebar.collapsed", collapsed ? "1" : "0");
    } catch { /* ignore persistence in restricted environments */ }
    try {
      document.documentElement.dataset.sidebar = collapsed ? "collapsed" : "expanded";
    } catch { /* ignore */ }
  }, [collapsed]);
  const [helpOpen, setHelpOpen] = useState(false);
  const [helpText, setHelpText] = useState("");
  const [chatLoadError, setChatLoadError] = useState<string | null>(null);
  const [projectLoadError, setProjectLoadError] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<ChatSummary | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [renameTarget, setRenameTarget] = useState<number | null>(null);
  const [renameTitle, setRenameTitle] = useState("");
  const [renameBusy, setRenameBusy] = useState(false);
  const [renameError, setRenameError] = useState<string | null>(null);
  const loadRequest = useRef(0);
  const accountButton = useRef<HTMLButtonElement>(null);
  const helpCloseButton = useRef<HTMLButtonElement>(null);
  const helpTitleId = useId();
  useEffect(() => {
    if (!helpOpen) return;
    helpCloseButton.current?.focus();
    return () => accountButton.current?.focus();
  }, [helpOpen]);
  useEffect(() => {
    let current = true;
    setPlanLoading(true);
    setPlanUnavailable(false);
    void getSubscription().then(subscription => {
      if (!current) return;
      const plan = subscription.plan?.trim();
      if (!plan) throw new Error("Missing plan");
      setAccountPlan(plan.charAt(0).toUpperCase() + plan.slice(1));
    }).catch(() => { if (current) { setAccountPlan(null); setPlanUnavailable(true); } })
      .finally(() => { if (current) setPlanLoading(false); });
    return () => { current = false; };
  }, [props.username, props.activeSurface, accountOpen]);
  const planLabel = planLoading ? "Loading plan…" : planUnavailable ? "Plan unavailable" : accountPlan;
  const load = async () => {
    const request = ++loadRequest.current;
    setLoading(true);
    try {
      const [nextChats, nextProjects] = await Promise.allSettled([
        query.trim() ? searchChats(query.trim()) : listChats(),
        listProjects(),
      ]);
      if (request !== loadRequest.current) return;
      if (nextChats.status === "fulfilled") { setChats(nextChats.value); setChatLoadError(null); }
      else setChatLoadError("Conversations could not be loaded.");
      if (nextProjects.status === "fulfilled") { setProjects(nextProjects.value); setProjectLoadError(null); }
      else setProjectLoadError("Projects could not be loaded.");
    } finally { if (request === loadRequest.current) setLoading(false); }
  };

  useEffect(() => { void load(); }, [props.refreshKey]);
  useEffect(() => { const timer = window.setTimeout(() => void load(), 220); return () => window.clearTimeout(timer); }, [query]);

  const projectChats = useMemo(() => {
    const map = new Map<string, ChatSummary[]>();
    chats.forEach(chat => {
      if (chat.project_id) map.set(chat.project_id, [...(map.get(chat.project_id) || []), chat]);
    });
    return map;
  }, [chats]);

  const recentChats = useMemo(() => chats.filter(chat => !chat.project_id).slice(0, 8), [chats]);

  const renderItem = (item: Item) => (
    <button key={item.id} aria-label={collapsed ? item.label : undefined} aria-current={props.activeSurface === item.id ? "page" : undefined} className={`side-item${props.activeSurface === item.id ? " active" : ""}`} onClick={() => props.onNavigate(item.id)}>
      <span className="side-icon"><Icon name={item.icon} size={16} /></span><span>{item.label}</span>
    </button>
  );

  const accountNavigate = (surface: ProductSurface) => { setAccountOpen(false); props.onNavigate(surface); };

  const saveChatTitle = async () => {
    const title = renameTitle.trim();
    if (renameTarget === null || renameBusy || !title) return;
    const id = renameTarget;
    setRenameBusy(true);
    setRenameError(null);
    try {
      const result = await renameChat(id, title);
      if (result?.error) throw new Error("Rename rejected");
      setChats(current => current.map(chat => chat.id === id ? { ...chat, title } : chat));
      setRenameTarget(null);
    } catch { setRenameError("Title could not be saved. Your edit is preserved; try again."); }
    finally { setRenameBusy(false); }
  };

  const confirmDeleteChat = async () => {
    if (!deleteTarget || deleteBusy) return;
    setDeleteBusy(true);
    setDeleteError(null);
    try {
      await deleteChat(deleteTarget.id);
      setChats(current => current.filter(chat => chat.id !== deleteTarget.id));
      setDeleteTarget(null);
      void load();
    } catch {
      setDeleteError("Falcon could not delete this conversation. It is still in your history; please try again.");
    } finally { setDeleteBusy(false); }
  };

  const renderChat = (chat: ChatSummary) => <div className={`recent-item${chat.id === props.activeChatId ? " active" : ""}`} key={chat.id}>
    {renameTarget === chat.id ? <form className="chat-rename-form" onSubmit={event => { event.preventDefault(); void saveChatTitle(); }}>
      <input autoFocus aria-label="Conversation title" maxLength={200} value={renameTitle} disabled={renameBusy} onChange={event => setRenameTitle(event.target.value)} onKeyDown={event => { if (event.key === "Escape" && !renameBusy) { event.preventDefault(); setRenameTarget(null); setRenameError(null); } }} />
      <div><button type="submit" disabled={renameBusy || !renameTitle.trim()}>{renameBusy ? "Saving…" : "Save"}</button><button type="button" disabled={renameBusy} onClick={() => { setRenameTarget(null); setRenameError(null); }}>Cancel</button></div>
      {renameError && <span role="alert">{renameError}</span>}
    </form> : <>
      <button className="recent-main" aria-current={chat.id === props.activeChatId ? "page" : undefined} onClick={() => props.onSelectChat(chat.id)}><span className="recent-dot" /><span>{chat.title || "Untitled chat"}</span></button>
      <button className="recent-rename" disabled={renameBusy} aria-label={`Rename ${chat.title || "Untitled chat"}`} onClick={() => { setRenameTarget(chat.id); setRenameTitle(chat.title || ""); setRenameError(null); }}>✎</button>
      <button className="recent-delete" aria-label={`Delete ${chat.title || "Untitled chat"}`} onClick={() => { setDeleteTarget(chat); setDeleteError(null); }}>×</button>
    </>}
  </div>;

  return (
    <aside className={`sidebar${collapsed ? " collapsed" : ""}`}>
      <div className="sidebar-brand">
        <span className="falcon-mark" aria-label="Falcon" title="Falcon"><svg viewBox="0 0 40 40" aria-hidden="true"><path d="M8 25.5c5.8-.8 9.7-3.4 11.8-7.8 2.1-4.4 5.9-7.2 11.4-8.2-1.2 3.2-1.4 6.1-.6 8.6 1 3.1 3 5.2 5.8 6.3-4.6 2.1-8.7 2.1-12.2 0-3.2 4.7-8.5 7.1-16.2 7.1 2.1-1.7 3.8-3.7 5.2-6Z" fill="currentColor"/><path d="M19.7 17.7c3.5.1 6.7-.8 9.6-2.7" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" opacity=".55"/></svg></span>
        <ProductSwitcher currentSurface={props.activeSurface} onNavigate={props.onNavigate} variant="sidebar" />
        <button className="brand-search" onClick={props.onSearch} aria-label="Search Falcon"><Icon name="search" size={16} /></button>
        <button className="sidebar-collapse" onClick={() => setCollapsed(v => !v)} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}>{collapsed ? "›" : "‹"}</button>
      </div>

      <nav className="side-primary main-navigation" aria-label="Main navigation">
        <button className="side-item side-item-new" onClick={props.onNewChat}><span className="side-icon"><Icon name="plus" size={16} /></span><span>New</span></button>
        {primaryNavigation.map(renderItem)}
      </nav>

      <div className="sidebar-chat-search"><Icon name="search" size={14} /><input aria-label="Search chats" value={query} onChange={event => setQuery(event.target.value)} placeholder="Search chats" /></div>

      <div className="side-scroll">
        {moreOpen && <nav id="sidebar-more-navigation" className="more-navigation" aria-label="More Falcon destinations">
          {secondaryNavigationGroups.map(group => (
            <section className="more-navigation-group" key={group.name} aria-label={`${group.name} destinations`}>
              <div className="tree-heading">{group.name}</div>
              <div className="side-primary">
                {group.items.map(item => renderItem({ id: item.id, label: item.label, icon: "spark" }))}
              </div>
            </section>
          ))}
        </nav>}
        {(chatLoadError || projectLoadError) && <div className="sidebar-load-error" role="alert"><span>{[chatLoadError, projectLoadError].filter(Boolean).join(" ")} Previous items remain visible.</span><button type="button" disabled={loading} onClick={() => void load()}>Retry</button></div>}
        <section className="sidebar-tree-section">
          <button className="tree-heading" onClick={() => setProjectsOpen(v => !v)} aria-expanded={projectsOpen}>
            <span>Projects</span><b>{projectsOpen ? "⌄" : "›"}</b>
          </button>
          {projectsOpen && <div className="tree-list">
            {projects.map(project => {
              const items = projectChats.get(project.id) || [];
              const open = expandedProjects[project.id] ?? false;
              return <div className="project-tree" key={project.id}>
                <button className="project-row" aria-expanded={open} onClick={() => setExpandedProjects(v => ({ ...v, [project.id]: !open }))}>
                  <span className="project-chevron">{open ? "⌄" : "›"}</span><span className="project-dot" /> <span>{project.name}</span><small>{items.length || ""}</small>
                </button>
                {open && <div className="project-chats">
                  {items.slice(0, 6).map(renderChat)}
                  {!items.length && <span className="project-empty">No chats yet</span>}
                </div>}
              </div>;
            })}
            {!projects.length && !loading && !projectLoadError && <button className="tree-empty" onClick={() => props.onNavigate("projects")}>Create your first project <span>→</span></button>}
          </div>}
        </section>

        <section className="sidebar-tree-section">
          <button className="tree-heading" onClick={() => setChatsOpen(v => !v)} aria-expanded={chatsOpen}>
            <span>Recents</span><b>{chatsOpen ? "⌄" : "›"}</b>
          </button>
          {chatsOpen && <div className="recent-list compact">
            {loading && !recentChats.length ? <><i className="skeleton-line" /><i className="skeleton-line" /></> : recentChats.map(renderChat)}
            {!loading && !recentChats.length && !chatLoadError && <div className="empty-sidebar">{query.trim() ? "No matching chats" : "No chats yet"}</div>}
          </div>}
        </section>
      </div>

      <div className="sidebar-bottom">
        <button type="button" aria-label="More Falcon destinations" className={`side-item secondary-more-toggle${moreOpen ? " active" : ""}`} aria-expanded={moreOpen}
          aria-controls="sidebar-more-navigation" onClick={() => { if (collapsed) setCollapsed(false); setMoreOpen(open => !open); }}>
          <span className="side-icon"><Icon name="spark" size={16} /></span><span>More</span><b aria-hidden="true">{moreOpen ? "⌄" : "›"}</b>
        </button>
        <button ref={accountButton} className="account-row" onClick={() => setAccountOpen(v => !v)} aria-expanded={accountOpen}>
          <span className="avatar">{props.username.slice(0, 1).toUpperCase()}</span><span className="account-copy"><strong>{props.username}</strong><small>{planLabel}</small></span><b>•••</b>
        </button>
        {accountOpen && <div className="account-popover">
          <div className="account-popover-head"><span className="avatar">{props.username.slice(0, 1).toUpperCase()}</span><div><strong>{props.username}</strong><small>{planLabel}</small></div><b>›</b></div>
          <div className="theme-switch">
            <button className={props.theme === "dark" ? "active" : ""} onClick={() => props.onThemeChange("dark")}><Icon name="moon" size={14} />Dark</button>
            <button className={props.theme === "light" ? "active" : ""} onClick={() => props.onThemeChange("light")}><Icon name="sun" size={14} />Light</button>
          </div>
          <button onClick={() => accountNavigate("settings")}><Icon name="settings" size={16} />Settings</button>
          <button onClick={() => accountNavigate("billing")}><Icon name="spark" size={16} />Plans & billing</button>
          <button onClick={() => accountNavigate("workspace")}><Icon name="folder" size={16} />Profile & workspace</button>
          <button className="help-row" onClick={() => {
            setAccountOpen(false);
            void getHelp().then((data) => {
              setHelpText((data.articles || []).map((article) => `${article.title}\n${article.body}`).join("\n\n"));
              setHelpOpen(true);
            }).catch(() => { setHelpText("Could not load Falcon Help."); setHelpOpen(true); });
          }}><span className="help-icon">?</span>Help <b>›</b></button>
          <button className="signout" onClick={() => { logout(); props.onLoggedOut(); }}>↪ <span>Log out</span></button>
        </div>}
      </div>
      {helpOpen && (
        <div className="help-overlay" onMouseDown={() => setHelpOpen(false)}>
          <div className="help-panel" role="dialog" aria-modal="true" aria-labelledby={helpTitleId} onMouseDown={e => e.stopPropagation()} onKeyDown={event => {
            if (event.key === "Escape") { event.stopPropagation(); setHelpOpen(false); }
            if (event.key === "Tab") { event.preventDefault(); helpCloseButton.current?.focus(); }
          }}>
            <div className="help-head"><strong id={helpTitleId}>Falcon Help</strong><button ref={helpCloseButton} aria-label="Close Falcon Help" onClick={() => setHelpOpen(false)}>×</button></div>
            <pre>{helpText}</pre>
          </div>
        </div>
      )}
      {deleteTarget && <ConfirmDialog
        title="Delete conversation?"
        description={`“${deleteTarget.title || "Untitled chat"}” will be removed from your history. This action cannot be undone.`}
        confirmLabel="Delete conversation"
        busy={deleteBusy}
        error={deleteError}
        onConfirm={() => void confirmDeleteChat()}
        onCancel={() => { setDeleteTarget(null); setDeleteError(null); }}
      />}
    </aside>
  );
}
