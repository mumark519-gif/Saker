import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, ChevronLeft, ChevronRight, FileCode2, Globe, Maximize2, Minimize2, Monitor, SquareTerminal, X } from "lucide-react";
import TerminalPanel from "../ide/TerminalPanel";
import { useComputer, type ComputerTab } from "../lib/computer";

const WIDTH_KEY = "saker_code_panel_width";

/** Saker's computer, next to the chat (like Claude's side panel): a real terminal, what Saker saw in the browser, its changes. */
export default function CodeComputerPanel({ projectId, working, tab, onTab, focus, onFocus, maximized, onMaximize, onClose }: {
  projectId: string | null; working: boolean;
  tab: ComputerTab; onTab: (t: ComputerTab) => void;
  focus: string | null; onFocus: (id: string | null) => void;
  maximized: boolean; onMaximize: (v: boolean) => void; onClose: () => void;
}) {
  const items = useComputer();
  const shots = useMemo(() => items.filter((i) => i.kind === "shot"), [items]);
  const commands = useMemo(() => items.filter((i) => i.kind === "command"), [items]);
  const changes = useMemo(() => items.filter((i) => i.kind === "change"), [items]);
  const [width, setWidth] = useState(() => {
    const fallback = Math.round(Math.max(420, Math.min(760, window.innerWidth * 0.42)));
    try { const saved = Number(localStorage.getItem(WIDTH_KEY)); return saved >= 360 ? Math.min(saved, window.innerWidth - 420) : fallback; }
    catch { return fallback; }
  });

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || (e.target as HTMLElement)?.closest?.(".xterm")) return;
      if (maximized) onMaximize(false); else onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [maximized, onMaximize, onClose]);

  // On phones the panel covers the chat, so the phone's Back button (and the arrow in its header) closes it,
  // instead of leaving the page.
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    if (!window.matchMedia?.("(max-width: 860px)").matches) return;
    let byBack = false;
    try { window.history.pushState({ ...(window.history.state || {}), skPanel: true }, ""); } catch { return; }
    const onPop = () => { byBack = true; closeRef.current(); };
    window.addEventListener("popstate", onPop);
    return () => {
      window.removeEventListener("popstate", onPop);
      if (!byBack && window.history.state?.skPanel) window.history.back();
    };
  }, []);

  function drag(e: React.PointerEvent) {
    e.preventDefault();
    const start = e.clientX; const from = width;
    const move = (ev: PointerEvent) => setWidth(Math.max(360, Math.min(window.innerWidth - 420, from + (start - ev.clientX))));
    const up = () => {
      window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up);
      document.body.classList.remove("cp-resizing");
      setWidth((w) => { try { localStorage.setItem(WIDTH_KEY, String(w)); } catch { /* not kept */ } return w; });
      window.dispatchEvent(new Event("resize"));
    };
    document.body.classList.add("cp-resizing");
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
  }

  const tabs: { id: ComputerTab; label: string; icon: typeof Globe; count: number }[] = [
    { id: "terminal", label: "Terminal", icon: SquareTerminal, count: commands.length },
    { id: "browser", label: "Browser", icon: Globe, count: shots.length },
    { id: "changes", label: "Changes", icon: FileCode2, count: changes.length },
  ];

  return (
    <aside className="cp-panel" data-max={maximized || undefined} style={{ ["--cp-w" as string]: `${width}px` }} aria-label="Saker's computer">
      {!maximized && <div className="cp-grip" role="separator" aria-orientation="vertical" aria-label="Resize the panel" tabIndex={0} onPointerDown={drag}
                          onKeyDown={(e) => { if (e.key === "ArrowLeft") setWidth((w) => Math.min(window.innerWidth - 420, w + 40)); if (e.key === "ArrowRight") setWidth((w) => Math.max(360, w - 40)); }} />}
      <header className="cp-head">
        <button type="button" className="cp-icon cp-back" onClick={onClose} aria-label="Back to the chat" title="Back to the chat"><ArrowLeft size={17} /></button>
        <span className="cp-title"><Monitor size={15} aria-hidden />Saker's computer{working && <span className="cp-live"><i />Live</span>}</span>
        <button type="button" className="cp-icon" onClick={() => { onMaximize(!maximized); setTimeout(() => window.dispatchEvent(new Event("resize")), 50); }}
                aria-label={maximized ? "Exit full screen" : "Full screen"} title={maximized ? "Exit full screen" : "Full screen"}>
          {maximized ? <Minimize2 size={15} /> : <Maximize2 size={15} />}
        </button>
        <button type="button" className="cp-icon" onClick={onClose} aria-label="Close the panel" title="Close (Esc)"><X size={16} /></button>
      </header>
      <div className="cp-tabs" role="tablist" aria-label="What to show">
        {tabs.map((t) => (
          <button key={t.id} type="button" role="tab" aria-selected={tab === t.id} onClick={() => onTab(t.id)}>
            <t.icon size={14} aria-hidden />{t.label}{t.count > 0 && <small>{t.count}</small>}
          </button>
        ))}
      </div>
      <div className="cp-body">
        <div className="cp-terminal" hidden={tab !== "terminal"}>
          <TerminalTab projectId={projectId} commands={commands} focus={tab === "terminal" ? focus : null} active={tab === "terminal"} />
        </div>
        {tab === "browser" && <BrowserTab shots={shots} focus={focus} onFocus={onFocus} working={working} />}
        {tab === "changes" && <ChangesTab changes={changes} focus={focus} />}
      </div>
    </aside>
  );
}

type Shot = Extract<ReturnType<typeof useComputer>[number], { kind: "shot" }>;
type Command = Extract<ReturnType<typeof useComputer>[number], { kind: "command" }>;
type Change = Extract<ReturnType<typeof useComputer>[number], { kind: "change" }>;

function TerminalTab({ projectId, commands, focus, active }: { projectId: string | null; commands: Command[]; focus: string | null; active: boolean }) {
  const [view, setView] = useState<"saker" | "you">("saker");
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (view !== "saker") return;
    const target = focus ? document.getElementById(`cmd-${focus}`) : end.current;
    target?.scrollIntoView({ block: focus ? "start" : "end" });
  }, [commands.length, focus, view]);
  useEffect(() => { if (focus) setView("saker"); }, [focus]);
  return (
    <div className="cp-term">
      <div className="cp-seg" role="radiogroup" aria-label="Terminal">
        <button type="button" role="radio" aria-checked={view === "saker"} onClick={() => setView("saker")}>What Saker ran</button>
        <button type="button" role="radio" aria-checked={view === "you"} onClick={() => setView("you")} disabled={!projectId}
                title={projectId ? "A terminal you can type in, in this project" : "Pick a project first"}>Your terminal</button>
      </div>
      {view === "saker" ? (
        commands.length === 0
          ? <p className="cp-empty"><SquareTerminal size={18} aria-hidden />Commands Saker runs (tests, builds, installs) show up here with their output.</p>
          : (
            <div className="cp-log" role="log" aria-label="Commands Saker ran">
              {commands.map((c) => (
                <section key={c.id} id={`cmd-${c.id}`} className="cp-cmd" data-ok={c.ok === false ? "no" : c.ok ? "yes" : undefined}>
                  <p><span aria-hidden>$</span> {c.command}{c.running ? <i> running…</i> : null}</p>
                  {c.output && <pre>{c.output}</pre>}
                </section>
              ))}
              <div ref={end} />
            </div>
          )
      ) : null}
      {projectId && (
        <div className="cp-xterm" hidden={view !== "you"}>
          <TerminalPanel projectId={projectId} active={active && view === "you"} />
        </div>
      )}
    </div>
  );
}

function BrowserTab({ shots, focus, onFocus, working }: { shots: Shot[]; focus: string | null; onFocus: (id: string | null) => void; working: boolean }) {
  if (!shots.length) return <p className="cp-empty"><Globe size={18} aria-hidden />When Saker opens a website or looks at the app it's building, you'll see it here.</p>;
  const at = focus ? Math.max(0, shots.findIndex((s) => s.id === focus)) : shots.length - 1;
  const shot = shots[at];
  const latest = at === shots.length - 1;
  const go = (i: number) => onFocus(i >= shots.length - 1 ? null : shots[Math.max(0, i)].id);
  return (
    <div className="cp-browser">
      <div className="cp-bar">
        <button type="button" className="cp-icon" disabled={at <= 0} onClick={() => go(at - 1)} aria-label="Previous"><ChevronLeft size={16} /></button>
        <button type="button" className="cp-icon" disabled={latest} onClick={() => go(at + 1)} aria-label="Next"><ChevronRight size={16} /></button>
        <span className="cp-url" title={shot.url}>{shot.url.replace(/^https?:\/\//, "")}</span>
        {shot.viewport === "phone" && <span className="cp-tag">Phone</span>}
      </div>
      <div className="cp-view" data-viewport={shot.viewport}>
        <img src={shot.src} alt={`What Saker saw at ${shot.url}`} />
        {working && latest && <span className="cp-view-live"><i />Latest</span>}
      </div>
      <footer className="cp-foot">Page {at + 1} of {shots.length}{!latest && <button type="button" onClick={() => onFocus(null)}>Back to latest</button>}</footer>
    </div>
  );
}

function ChangesTab({ changes, focus }: { changes: Change[]; focus: string | null }) {
  useEffect(() => { if (focus) document.getElementById(`chg-${focus}`)?.scrollIntoView({ block: "start" }); }, [focus]);
  if (!changes.length) return <p className="cp-empty"><FileCode2 size={18} aria-hidden />Files Saker edits show up here with exactly what changed.</p>;
  return (
    <div className="cp-changes">
      {changes.map((c) => (
        <section key={c.id} id={`chg-${c.id}`} className="cp-change">
          <h3><code>{c.path}</code></h3>
          <pre>{c.diff.split("\n").filter((l) => !l.startsWith("---") && !l.startsWith("+++")).map((line, i) => (
            <span key={i} className={line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : line.startsWith("@@") ? "hunk" : undefined}>{line || " "}{"\n"}</span>
          ))}</pre>
        </section>
      ))}
    </div>
  );
}
