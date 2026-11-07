import { useCallback, useEffect, useRef, useState } from "react";
import AuthScreen from "../components/AuthScreen";
import Sidebar from "../components/Sidebar";
import ChatView from "../components/ChatView";
import ProductView from "../components/ProductView";
import PlatformSearchResults from "../components/PlatformSearchResults";
import { deferredView } from "../components/DeferredView";
import { getToken, getUsernameFromToken } from "../lib/api";
import { surfaceFromLocation, surfaceHash } from "../lib/surfaceRoute";
import { isStandaloneProductSurface, isWorkProductSurface } from "../lib/products";
import { createLocationDecision } from "../lib/locationDecision";
import { checkCallbackLeaveGuard, type CallbackLeaveGuard } from "../lib/leaveGuard";

export type WorkspaceMode =
  | "chat" | "projects" | "research" | "agents" | "tasks" | "code" | "files"
  | "documents" | "knowledge" | "memory" | "multimodal" | "connectors" | "plugins"
  | "skills" | "artifacts" | "business" | "intelligence" | "settings" | "usage"
  | "security" | "api" | "workspace" | "admin" | "billing" | "notifications" | "finance" | "news" | "maps" | "work" | "missions" | "runs" | "live-view" | "decisions" | "proof" | "routines";

export type PlatformMode = "overview" | "models" | "integrations" | "connectors" | "skills" | "automations" | "computer" | "developer" | "workspace" | "admin";
export type ProductSurface = Exclude<WorkspaceMode, "documents">;
export type ThemeMode = "dark" | "light";

const THEME_KEY = "falcon_theme";

const FinanceView = deferredView(() => import("../components/FinanceView"), "Finance");
const NewsView = deferredView(() => import("../components/NewsView"), "News");
const MapsView = deferredView(() => import("../components/MapsView"), "Maps");
const CodeView = deferredView(() => import("../components/CodeView"), "Falcon Code");
const WorkProductView = deferredView(() => import("../components/WorkProductView"), "Falcon Work");

function financeRunFromLocation(): string | null {
  const id = new URL(window.location.href).searchParams.get("finance_run");
  return id && /^[a-f0-9]{32}$/.test(id) ? id : null;
}

export default function App() {
  const [authed, setAuthed] = useState(Boolean(getToken()));
  const [activeChatId, setActiveChatId] = useState<number | null>(null);
  const [surface, setSurface] = useState<ProductSurface>(() => surfaceFromLocation(window.location));
  const [financeRunId, setFinanceRunId] = useState<string | null>(financeRunFromLocation);
  const [financeSymbol, setFinanceSymbol] = useState<string | null>(null);
  const [chatFinanceSymbol,setChatFinanceSymbol]=useState<string|null>(null);
  const [chatNewsStoryId,setChatNewsStoryId]=useState<string|null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [commandOpen, setCommandOpen] = useState(false);
  const [commandQuery, setCommandQuery] = useState("");
  const [navigationError,setNavigationError]=useState<string|null>(null);
  const [codeBridge, setCodeBridge] = useState(false);
  const commandRef = useRef<HTMLDivElement>(null);
  const codeLeaveGuard = useRef<CallbackLeaveGuard | null>(null);
  const deliverableLeaveCheck = useRef<(() => Promise<boolean>) | null>(null);
  const registerDeliverableLeaveCheck = useCallback((check: (() => Promise<boolean>) | null) => { deliverableLeaveCheck.current = check; }, []);
  const navigationRef = useRef<(next: ProductSurface, after?: () => void) => void>(() => {});
  const registerCodeLeaveGuard = useCallback((guard: CallbackLeaveGuard | null) => { codeLeaveGuard.current = guard; }, []);
  const historyIndex = useRef(0);
  const locationDecision = useRef<ReturnType<typeof createLocationDecision> | null>(null);
  const [theme, setTheme] = useState<ThemeMode>(
    () => localStorage.getItem(THEME_KEY) === "light" ? "light" : "dark"
  );

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem(THEME_KEY, theme);
  }, [theme]);

  useEffect(() => {
    const read = () => ({url:window.location.href,index:Number.isInteger(window.history.state?.falconIndex)?window.history.state.falconIndex as number:null});
    const initial=read();
    historyIndex.current=initial.index??0;
    window.history.replaceState({...window.history.state,falconIndex:historyIndex.current},"",initial.url);
    let restored: Promise<void> = Promise.resolve();
    let finishRestore: (()=>void)|null=null;
    let restoreUrl: string|null=null;
    let pendingCommit: {url:string;index:number|null}|null=null;
    const applyLocation=(target:{url:string;index:number|null})=>{
      historyIndex.current=target.index??historyIndex.current;
      const url=new URL(target.url);
      const id=url.searchParams.get("finance_run");
      setFinanceRunId(id&&/^[a-f0-9]{32}$/.test(id)?id:null);
      setSurface(surfaceFromLocation(url));
      setSidebarOpen(false);setCommandOpen(false);
    };
    const controller=createLocationDecision({
      read,
      onError(){setNavigationError("Falcon could not complete navigation. Your editor has been kept open; please retry.");},
      restore(previous,target){
        if(previous.index!==null&&target.index!==null&&previous.index!==target.index){
          restoreUrl=previous.url;
          restored=new Promise(resolve=>{finishRestore=resolve;});
          window.history.go(previous.index-target.index);
        }else{
          window.history.replaceState({...window.history.state,falconIndex:previous.index??historyIndex.current},"",previous.url);
        }
      },
      async check(){
        const allowed=deliverableLeaveCheck.current?await deliverableLeaveCheck.current():codeLeaveGuard.current?await checkCallbackLeaveGuard(codeLeaveGuard.current):true;
        await restored;
        return allowed;
      },
      accept(target){
        const current=read();
        if(target.index!==null&&current.index!==null&&target.index!==current.index){pendingCommit=target;window.history.go(target.index-current.index);}
        else {window.history.replaceState({...window.history.state,falconIndex:target.index??historyIndex.current},"",target.url);applyLocation(target);}
      },
    },{url:initial.url,index:historyIndex.current});
    locationDecision.current=controller;
    const onLocation = () => {
      if(pendingCommit){
        if(pendingCommit.url===window.location.href){const target=pendingCommit;pendingCommit=null;applyLocation(target);}
        return;
      }
      if(restoreUrl===window.location.href){restoreUrl=null;finishRestore?.();finishRestore=null;}
      if(!deliverableLeaveCheck.current&&!codeLeaveGuard.current&&!restoreUrl){const target=read();controller.remember(target);applyLocation(target);return;}
      void controller.changed();
    };
    window.addEventListener("popstate", onLocation);
    window.addEventListener("hashchange", onLocation);
    return () => {
      window.removeEventListener("popstate", onLocation);
      window.removeEventListener("hashchange", onLocation);
      controller.dispose();finishRestore?.();locationDecision.current=null;
    };
  }, []);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setCommandOpen(v => !v);
        setCommandQuery("");
      }
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "n") {
        event.preventDefault();
        navigationRef.current("chat", () => setActiveChatId(null));
      }
      if (event.key === "Escape") {
        setCommandOpen(false);
        setCommandQuery("");
        setSidebarOpen(false);
        if (document.activeElement?.closest('.sidebar, .sidebar-scrim')) document.querySelector<HTMLButtonElement>('.mobile-menu-btn')?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    const onAuthExpired = () => setAuthed(false);
    window.addEventListener("falcon:auth-expired", onAuthExpired);
    return () => window.removeEventListener("falcon:auth-expired", onAuthExpired);
  }, []);

  useEffect(() => {
    if (!commandOpen) return;
    const priorFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const onTab = (event: KeyboardEvent) => {
      if (event.key !== "Tab" || !commandRef.current) return;
      const controls = Array.from(commandRef.current.querySelectorAll<HTMLElement>("button:not(:disabled), input:not(:disabled)"));
      if (!controls.length) return;
      const first = controls[0], last = controls[controls.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    };
    window.addEventListener("keydown", onTab);
    return () => { window.removeEventListener("keydown", onTab); priorFocus?.focus(); };
  }, [commandOpen]);

  if (!authed) return <AuthScreen onAuthed={() => setAuthed(true)} />;

  const username = getUsernameFromToken() || "you";
  const navigateNow = (next: ProductSurface) => {
    const url = new URL(window.location.href);
    if (url.searchParams.has("finance_run") || url.searchParams.has("work_run")) {
      url.searchParams.delete("finance_run");
      url.searchParams.delete("work_run");
      window.history.replaceState(window.history.state, "", url);
    }
    if (window.location.hash !== surfaceHash(next)) {
      window.history.pushState({falconIndex:++historyIndex.current}, "", window.location.pathname + window.location.search + surfaceHash(next));
    }
    setFinanceRunId(null);
    setSurface(next);
    locationDecision.current?.remember({url:window.location.href,index:historyIndex.current});
    setSidebarOpen(false);
    setCommandOpen(false);
    setCommandQuery("");
    setNavigationError(null);
  };
  const navigate = async (next: ProductSurface, after?: () => void) => {
    if (next !== surface && deliverableLeaveCheck.current && !await deliverableLeaveCheck.current()) return;
    const commit = () => {
      if (surface === "code" && (next === "runs" || next === "connectors")) setCodeBridge(true);
      else if (next === "code" || next === "chat") setCodeBridge(false);
      navigateNow(next);
      after?.();
    };
    if (surface === "code" && next !== "code" && codeLeaveGuard.current) codeLeaveGuard.current(commit);
    else commit();
  };
  navigationRef.current = navigate;
  const openWorkRun = (id: string) => {
    if (!/^[a-f0-9]{32}$/.test(id)) return;
    void navigate("runs", () => {
      const url = new URL(window.location.href); url.searchParams.set("work_run", id);
      window.history.replaceState(window.history.state, "", url);
      locationDecision.current?.remember({url:window.location.href,index:historyIndex.current});
    });
  };
  const openFinanceRun = (id: string) => {
    if (!/^[a-f0-9]{32}$/.test(id)) return;
    navigate("finance", () => {
      setFinanceRunId(id);
      const url = new URL(window.location.href);
      url.searchParams.set("finance_run", id);
      url.hash = surfaceHash("finance");
      window.history.pushState({falconIndex:++historyIndex.current}, "", url);
      locationDecision.current?.remember({url:window.location.href,index:historyIndex.current});
    });
  };
  const openChat = (id: number | null = null) => {
    navigate("chat", () => {setActiveChatId(id);setChatFinanceSymbol(null);setChatNewsStoryId(null);});
  };

  const commandItems: Array<[ProductSurface, string, string]> = [
    ["chat", "Falcon — New conversation", "⌘N"],
    ["code", "Falcon Code", ""],
    ["work", "Falcon Work", ""],
    ["finance", "Falcon Finance", ""],
    ["news", "Falcon News", ""],
    ["maps", "Falcon Maps", ""],
    ["projects", "Projects", ""], ["research", "Research", ""],
    ["agents", "Agents", ""], ["missions", "Work · Missions", ""], ["runs", "Work · Runs", ""],
    ["routines", "Work · Routines", ""], ["decisions", "Work · Decisions", ""], ["proof", "Work · Proof", ""],
    ["live-view", "Work · Live View", ""], ["tasks", "Legacy tasks & automations", ""],
    ["files", "Files", ""], ["knowledge", "Knowledge", ""], ["connectors", "Connectors", ""],
    ["skills", "Skills", ""], ["artifacts", "Artifacts", ""], ["billing", "Billing", ""], ["usage", "Usage", ""],
    ["settings", "Settings", ""], ["notifications", "Notifications", ""], ["security", "Security", ""], ["api", "API & developer", ""],
  ];
  const standalone = isStandaloneProductSurface(surface);

  const filteredCommandItems = commandItems.filter(([_, label]) => label.toLowerCase().includes(commandQuery.trim().toLowerCase()));

  return (
    <div className={`app-shell${standalone ? " product-shell" : ""}${surface === "code" ? " code-product-shell" : ""}${isWorkProductSurface(surface) ? " work-product-shell" : ""}${codeBridge && surface !== "code" ? " code-bridge-shell" : ""}`}>
      {codeBridge && surface !== "code" && <div className="code-product-switcher code-bridge-switcher" aria-label="Return to Falcon Code">
        <button className="code-product-back" type="button" onClick={() => void navigate("code")}><span aria-hidden="true">←</span> Falcon Code</button>
        <strong>{surface === "runs" ? "Runs & evidence" : surface === "connectors" ? "Connectors" : "Workspace"}</strong>
        <button className="code-product-back" type="button" onClick={() => void navigate("chat")}>Falcon</button>
      </div>}
      {!standalone && <><button className={`sidebar-scrim${sidebarOpen ? " visible" : ""}`} onClick={() => setSidebarOpen(false)} aria-label="Close navigation" />
      <Sidebar
        activeSurface={surface}
        activeChatId={surface === "chat" ? activeChatId : null}
        onNavigate={navigate}
        onSelectChat={id => openChat(id)}
        onNewChat={() => openChat()}
        refreshKey={refreshKey}
        username={username}
        onLoggedOut={() => setAuthed(false)}
        theme={theme}
        onThemeChange={setTheme}
        onSearch={() => { setCommandOpen(true); setCommandQuery(""); }}
      /></>}
      <main className="main-surface">
        {navigationError&&<div className="research-error" role="alert">{navigationError}<button type="button" onClick={()=>setNavigationError(null)}>Dismiss</button></div>}
        {surface === "chat"
          ? <ChatView
              chatId={activeChatId}
              onChatCreated={id => { setActiveChatId(id); setRefreshKey(v => v + 1); }}
              onMenuClick={() => setSidebarOpen(true)}
              onNavigate={next => { void navigate(next); }}
              username={username}
              onFinanceRun={openFinanceRun}
              onWorkRun={openWorkRun}
              financeSymbol={chatFinanceSymbol}
              onClearFinanceContext={()=>setChatFinanceSymbol(null)}
              newsStoryId={chatNewsStoryId}
              onClearNewsContext={()=>setChatNewsStoryId(null)}
              refreshKey={refreshKey}
            />
          : surface === "code"
          ? <CodeView onNavigate={navigate} onRegisterLeaveGuard={registerCodeLeaveGuard} onOpenRun={openWorkRun}
              onSearch={() => { setCommandOpen(true); setCommandQuery(""); }} />
          : isWorkProductSurface(surface)
          ? <WorkProductView
              surface={surface}
              onNavigate={navigate}
              onRegisterLeaveCheck={registerDeliverableLeaveCheck}
              onSearch={() => { setCommandOpen(true); setCommandQuery(""); }}
            />
          : surface === "finance"
          ? <FinanceView
              initialRunId={financeRunId}
              initialSymbol={financeSymbol}
              onAskCompany={symbol=>navigate("chat",()=>{setActiveChatId(null);setChatFinanceSymbol(symbol);setChatNewsStoryId(null);})}
              onMenuClick={() => setSidebarOpen(true)}
              onNavigate={navigate}
            />
          : surface === "news"
          ? <NewsView onMenuClick={() => setSidebarOpen(true)} onNavigate={navigate}
              onAskStory={id=>navigate("chat",()=>{setActiveChatId(null);setChatFinanceSymbol(null);setChatNewsStoryId(id);})}
              onFinanceCompany={symbol => navigate("finance", () => setFinanceSymbol(symbol))} />
          : surface === "maps"
          ? <MapsView onMenuClick={() => setSidebarOpen(true)} onNavigate={navigate} />
          : <ProductView
              surface={surface}
              onMenuClick={() => setSidebarOpen(true)}
              onNavigate={navigate}
              onRegisterDeliverableLeaveCheck={registerDeliverableLeaveCheck}
              theme={theme}
              onThemeChange={setTheme}
              onSearch={() => { setCommandOpen(true); setCommandQuery(""); }}
            />}
      </main>

      {commandOpen && (
        <div className="command-overlay" onMouseDown={() => setCommandOpen(false)}>
          <div ref={commandRef} className="command-palette" role="dialog" aria-modal="true" aria-label="Search Falcon" onMouseDown={e => e.stopPropagation()}>
            <div className="command-search"><span>⌘K</span><input autoFocus maxLength={200} aria-label="Search Falcon content and workspaces" value={commandQuery} onChange={e => setCommandQuery(e.target.value)} placeholder="Search Falcon or jump to…" /></div>
            <div className="command-section">
              <PlatformSearchResults query={commandQuery} onSelect={item => {
                setCommandOpen(false);
                if(item.surface==="chat")openChat(Number(item.id));
                else if(item.surface==="finance")navigate("finance",()=>setFinanceSymbol(item.id));
                else if(commandItems.some(([id])=>id===item.surface)||item.surface==="plugins")navigate(item.surface as ProductSurface);
              }} />
              <small>Navigate</small>
              {filteredCommandItems.map(([id, label, shortcut]) => (
                <button key={id} onClick={() => id === "chat" ? openChat() : navigate(id)}>
                  <span>{label}</span><kbd>{shortcut || "↵"}</kbd>
                </button>
              ))}
              {!filteredCommandItems.length && <div className="command-empty">No matching Falcon surface.</div>}
            </div>
            <div className="command-foot">Press <kbd>Esc</kbd> to close</div>
          </div>
        </div>
      )}
    </div>
  );
}
