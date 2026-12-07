import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, CornerDownLeft, Delete, Loader2, Lock, MousePointerClick, RotateCw, Search } from "lucide-react";
import { BRAND } from "./brand";

export type DriveCommand =
  | { kind: "view" } | { kind: "goto"; text: string } | { kind: "click"; x: number; y: number }
  | { kind: "type"; text: string } | { kind: "key"; key: string } | { kind: "scroll"; dy: number }
  | { kind: "back" } | { kind: "forward" } | { kind: "reload" };
export type DriveResult = { url: string; title: string; image: string };

const W = 1280, H = 860;
const KEY_MAP: Record<string, string> = {
  Enter: "Enter", Backspace: "Backspace", Tab: "Tab", Escape: "Escape", Delete: "Delete",
  ArrowUp: "ArrowUp", ArrowDown: "ArrowDown", ArrowLeft: "ArrowLeft", ArrowRight: "ArrowRight", PageDown: "PageDown", PageUp: "PageUp",
  Home: "Home", End: "End",
};

/** Saker's browser, driven by you: go anywhere, search, click, type and scroll. Saker uses the same tab and sign-ins. */
export default function LiveBrowser({ drive, poll, start, autoFocus, hint }: {
  drive: (cmd: DriveCommand) => Promise<DriveResult>;
  poll?: boolean;          // refresh on its own (while Saker is working)
  start?: string;          // open this first
  autoFocus?: boolean;
  hint?: string;
}) {
  const [shot, setShot] = useState<DriveResult | null>(null);
  const [address, setAddress] = useState("");
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [typed, setTyped] = useState("");
  const queue = useRef(Promise.resolve());
  const view = useRef<HTMLDivElement>(null);
  const pending = useRef("");
  const flush = useRef<number | null>(null);
  const touch = typeof window !== "undefined" && window.matchMedia?.("(hover: none)").matches;

  const send = useCallback((cmd: DriveCommand) => {
    // One step at a time, in order: like hands on one keyboard.
    queue.current = queue.current.then(async () => {
      setBusy(true); setError(null);
      try {
        const r = await drive(cmd);
        setShot(r);
        setEditing(e => { if (!e) setAddress(r.url); return e; });
      } catch (e) { setError(e instanceof Error ? e.message : "That didn't work."); }
      finally { setBusy(false); }
    });
    return queue.current;
  }, [drive]);

  useEffect(() => { void send(start ? { kind: "goto", text: start } : { kind: "view" }); }, [send, start]);
  useEffect(() => {
    if (!poll) return;
    const t = window.setInterval(() => { if (!document.hidden && !pending.current) void send({ kind: "view" }); }, 2500);
    return () => window.clearInterval(t);
  }, [poll, send]);
  useEffect(() => { if (autoFocus) view.current?.focus(); }, [autoFocus]);

  function typeLater(text: string) {
    pending.current += text;
    if (flush.current) window.clearTimeout(flush.current);
    flush.current = window.setTimeout(() => { const t = pending.current; pending.current = ""; if (t) void send({ kind: "type", text: t }); }, 140);
  }
  function flushNow() {
    if (flush.current) window.clearTimeout(flush.current);
    const t = pending.current; pending.current = "";
    if (t) void send({ kind: "type", text: t });
  }

  function onKey(e: React.KeyboardEvent) {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key.length === 1) { e.preventDefault(); typeLater(e.key); return; }
    const key = KEY_MAP[e.key];
    if (key) { e.preventDefault(); flushNow(); void send({ kind: "key", key: e.shiftKey && key === "Tab" ? "Shift+Tab" : key }); }
  }
  function onPaste(e: React.ClipboardEvent) {
    const text = e.clipboardData.getData("text");
    if (text) { e.preventDefault(); flushNow(); void send({ kind: "type", text }); }
  }
  function onClick(e: React.MouseEvent<HTMLImageElement>) {
    const box = e.currentTarget.getBoundingClientRect();
    flushNow();
    view.current?.focus();
    void send({ kind: "click", x: ((e.clientX - box.left) / box.width) * W, y: ((e.clientY - box.top) / box.height) * H });
  }
  const wheel = useRef({ dy: 0, t: 0 as number | 0 });
  function onWheel(e: React.WheelEvent) {
    wheel.current.dy += e.deltaY;
    if (wheel.current.t) return;
    wheel.current.t = window.setTimeout(() => { const dy = wheel.current.dy; wheel.current = { dy: 0, t: 0 }; void send({ kind: "scroll", dy }); }, 160);
  }

  return (
    <div className="sk-live">
      <form className="sk-live-bar" onSubmit={e => { e.preventDefault(); setEditing(false); if (address.trim()) void send({ kind: "goto", text: address.trim() }); }}>
        <button type="button" className="sk-icon-btn" onClick={() => void send({ kind: "back" })} aria-label="Back" title="Back"><ArrowLeft size={16} /></button>
        <button type="button" className="sk-icon-btn" onClick={() => void send({ kind: "forward" })} aria-label="Forward" title="Forward"><ArrowRight size={16} /></button>
        <button type="button" className="sk-icon-btn" onClick={() => void send({ kind: "reload" })} aria-label="Reload" title="Reload">
          {busy ? <Loader2 size={15} className="sk-spin" /> : <RotateCw size={15} />}
        </button>
        <label className="sk-live-address">
          {editing || !shot?.url ? <Search size={13} aria-hidden /> : <Lock size={12} aria-hidden />}
          <input value={address} onChange={e => setAddress(e.target.value)} onFocus={e => { setEditing(true); e.currentTarget.select(); }}
                 onBlur={() => setEditing(false)} placeholder="Search or type an address" aria-label="Address or search"
                 inputMode="url" autoCapitalize="off" autoCorrect="off" spellCheck={false} enterKeyHint="go" />
        </label>
      </form>
      <div ref={view} className="sk-live-view" tabIndex={0} onKeyDown={onKey} onPaste={onPaste} onWheel={onWheel}
           aria-label={`${BRAND.ai}'s browser. Click to use it; type when it's focused.`}>
        {shot?.image
          ? <img src={`data:image/jpeg;base64,${shot.image}`} alt={shot.title || "The page"} onClick={onClick} draggable={false} />
          : <div className="sk-pbrowser-blank" />}
        {error && <p className="sk-live-error" role="alert">{error}</p>}
      </div>
      {touch ? (
        <form className="sk-live-type" onSubmit={e => { e.preventDefault(); if (typed) { void send({ kind: "type", text: typed }); setTyped(""); } }}>
          <input value={typed} onChange={e => setTyped(e.target.value)} placeholder="Tap a box on the page, then type here" aria-label="Type into the page"
                 autoCapitalize="off" autoCorrect="off" spellCheck={false} />
          <button type="submit" className="sk-icon-btn" aria-label="Type it" disabled={!typed}><CornerDownLeft size={15} /></button>
          <button type="button" className="sk-live-key" onClick={() => void send({ kind: "key", key: "Backspace" })} aria-label="Delete a character"><Delete size={15} /></button>
          <button type="button" className="sk-live-key" onClick={() => void send({ kind: "key", key: "Tab" })}>Tab</button>
          <button type="button" className="sk-live-key" onClick={() => void send({ kind: "key", key: "Enter" })}>Enter</button>
        </form>
      ) : (
        <p className="sk-live-hint"><MousePointerClick size={13} aria-hidden />{hint ?? "Click the page to use it, then type. Passwords go straight to the site; Saker never sees them."}</p>
      )}
    </div>
  );
}
