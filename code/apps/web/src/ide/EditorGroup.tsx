import { useEffect, useRef, useState, type ReactNode } from "react";
import { BookOpen, ChevronRight, CirclePlay, Columns2, GitCompareArrows, Keyboard, Pin, Sparkles, X } from "lucide-react";
import { FileIcon } from "./FileTreeView";

export type TabRef = { id: string; /** Opened with one click: the next file replaces it until it's edited or double-clicked. */ preview?: boolean; pinned?: boolean };
export type Group = { tabs: TabRef[]; active: string | null };
export type TabInfo = { title: string; path: string; kind: "file" | "diff" | "markdown" | "keys"; dirty?: boolean; conflict?: boolean; mark?: string };

type Props = {
  group: Group; index: number; focused: boolean; info: (id: string) => TabInfo;
  onFocus: () => void;
  onActivate: (id: string) => void;
  onKeep: (id: string) => void;
  onPin: (id: string) => void;
  onClose: (ids: string[]) => void;
  /** Move a tab here from this or the other side; `before` is the tab it lands in front of. */
  onDrop: (id: string, from: number, before: string | null) => void;
  onSplit: (id: string) => void;
  onReveal: (path: string) => void;
  onPreview?: () => void;
  onRun?: () => void;
  onInline?: () => void;
  keys: (id: string) => string;
  crumb: ReactNode;
  children: ReactNode;
};

export default function EditorGroup(p: Props) {
  const [menu, setMenu] = useState<{ x: number; y: number; id: string } | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const strip = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!menu) return;
    const close = (e: Event) => { if (!(e instanceof KeyboardEvent) || e.key === "Escape") setMenu(null); };
    window.addEventListener("click", close); window.addEventListener("blur", close); window.addEventListener("keydown", close);
    return () => { window.removeEventListener("click", close); window.removeEventListener("blur", close); window.removeEventListener("keydown", close); };
  }, [menu]);
  useEffect(() => { strip.current?.querySelector(".kide-tab.active")?.scrollIntoView({ block: "nearest", inline: "nearest" }); }, [p.group.active]);
  const { tabs, active } = p.group;
  const act = active ? p.info(active) : null;
  const names = tabs.map((t) => p.info(t.id).title);
  const drop = (e: React.DragEvent, before: string | null) => {
    const raw = e.dataTransfer.getData("application/x-saker-tab");
    setOver(null);
    if (!raw) return;
    e.preventDefault(); e.stopPropagation();
    const { id, from } = JSON.parse(raw) as { id: string; from: number };
    p.onDrop(id, from, before);
  };
  const allow = (e: React.DragEvent, id: string) => { if (e.dataTransfer.types.includes("application/x-saker-tab")) { e.preventDefault(); e.stopPropagation(); setOver(id); } };
  const at = menu ? tabs.findIndex((t) => t.id === menu.id) : -1;
  const item = (label: string, run: () => void, keys = "") => <button key={label} role="menuitem" onClick={() => { setMenu(null); run(); }}>{label}{keys && <kbd>{keys}</kbd>}</button>;

  return (
    <section className={`kgroup ${p.focused ? "focused" : ""}`} onMouseDownCapture={p.onFocus} onDragOver={(e) => allow(e, "")} onDragLeave={() => setOver(null)} onDrop={(e) => drop(e, null)}>
      {tabs.length > 0 && (
        <div className="kide-tabbar">
          <div className="kide-tabs" role="tablist" ref={strip} onWheel={(e) => { if (strip.current && !e.shiftKey) strip.current.scrollLeft += e.deltaY; }}>
            {tabs.map((t, i) => {
              const x = p.info(t.id);
              const twin = names.some((n, j) => j !== i && n === x.title) && x.path.includes("/");
              return (
                <div key={t.id} role="tab" aria-selected={active === t.id} tabIndex={active === t.id ? 0 : -1} title={x.path} draggable
                     className={`kide-tab ${active === t.id ? "active" : ""} ${x.dirty ? "dirty" : ""} ${t.preview ? "preview" : ""} ${over === t.id ? "over" : ""} ${x.mark ? `git-${x.mark}` : ""}`}
                     onClick={() => p.onActivate(t.id)} onDoubleClick={() => p.onKeep(t.id)} onKeyDown={(e) => { if (e.key === "Enter") p.onActivate(t.id); }}
                     onAuxClick={(e) => { if (e.button === 1) p.onClose([t.id]); }} onContextMenu={(e) => { e.preventDefault(); setMenu({ x: Math.min(e.clientX, window.innerWidth - 230), y: e.clientY, id: t.id }); }}
                     onDragStart={(e) => { e.dataTransfer.setData("application/x-saker-tab", JSON.stringify({ id: t.id, from: p.index })); e.dataTransfer.effectAllowed = "move"; }}
                     onDragOver={(e) => allow(e, t.id)} onDrop={(e) => drop(e, t.id)}>
                  {x.kind === "diff" ? <GitCompareArrows size={14} /> : x.kind === "markdown" ? <BookOpen size={14} /> : x.kind === "keys" ? <Keyboard size={14} /> : <FileIcon name={x.path.split("/").pop() || x.path} />}
                  <span className="kide-tab-name">{x.title}</span>
                  {twin && <span className="kide-tab-dir">{x.path.split("/").slice(-2, -1)[0]}</span>}
                  <button type="button" className="x" aria-label={t.pinned ? `Unpin ${x.title}` : `Close ${x.title}`} onClick={(e) => { e.stopPropagation(); if (t.pinned) p.onPin(t.id); else p.onClose([t.id]); }}>
                    {t.pinned ? <Pin size={11} className="pin" /> : <><span className="dot" aria-hidden /><X size={13} /></>}
                  </button>
                </div>
              );
            })}
          </div>
          <div className="kide-tab-actions">
            {p.onRun && <button type="button" className="kicon" title={`Run this file${p.keys("run-file") ? ` (${p.keys("run-file")})` : ""}`} aria-label="Run this file" onClick={p.onRun}><CirclePlay size={15} /></button>}
            {p.onPreview && <button type="button" className="kicon" title={`Open the preview (${p.keys("preview")})`} aria-label="Open the preview" onClick={p.onPreview}><BookOpen size={14} /></button>}
            <button type="button" className="kicon" title={`Split the editor (${p.keys("split")})`} aria-label="Split the editor" onClick={() => active && p.onSplit(active)}><Columns2 size={14} /></button>
          </div>
        </div>
      )}
      {act?.kind === "file" && (
        <div className="kide-crumbs">
          <nav aria-label="Path">
            {act.path.split("/").map((c, i, all) => (
              <span key={i} className={i === all.length - 1 ? "last" : ""}>
                <button type="button" onClick={() => p.onReveal(all.slice(0, i + 1).join("/"))}>{i === all.length - 1 && <FileIcon name={c} />}{c}</button>{i < all.length - 1 && <ChevronRight size={12} />}
              </span>
            ))}
            {p.crumb}
          </nav>
          {p.onInline && <button type="button" className="kide-ai-btn" onClick={p.onInline} title={`Edit with AI (${p.keys("inline")})`}><Sparkles size={13} />Edit with AI<kbd>{p.keys("inline")}</kbd></button>}
        </div>
      )}
      <div className="kide-editor">{p.children}</div>
      {menu && at >= 0 && (
        <div className="ft-menu" role="menu" style={{ left: menu.x, top: menu.y }}>
          {item("Close", () => p.onClose([menu.id]), p.keys("close-tab"))}
          {item("Close others", () => p.onClose(tabs.filter((t) => t.id !== menu.id && !t.pinned).map((t) => t.id)))}
          {item("Close to the right", () => p.onClose(tabs.slice(at + 1).filter((t) => !t.pinned).map((t) => t.id)))}
          {item("Close saved", () => p.onClose(tabs.filter((t) => !p.info(t.id).dirty && !t.pinned).map((t) => t.id)))}
          {item("Close all", () => p.onClose(tabs.filter((t) => !t.pinned).map((t) => t.id)))}
          <hr />
          {item(tabs[at].pinned ? "Unpin" : "Pin", () => p.onPin(menu.id))}
          {item("Open to the side", () => p.onSplit(menu.id), p.keys("split"))}
          {p.info(menu.id).kind === "file" && <><hr />{item("Copy path", () => void navigator.clipboard?.writeText(p.info(menu.id).path).catch(() => undefined))}{item("Show in the file list", () => p.onReveal(p.info(menu.id).path))}</>}
        </div>
      )}
    </section>
  );
}
