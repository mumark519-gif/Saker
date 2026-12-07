import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Clipboard, ClipboardCopy, Delete, Globe, Keyboard, Loader2, Lock, MousePointerClick, Plus, RotateCw, Search, X } from "lucide-react";
import { BRAND } from "./brand";
import { getToken, socketUrl } from "../lib/api";

export type DriveCommand =
  | { kind: "view" } | { kind: "goto"; text: string } | { kind: "click"; x: number; y: number }
  | { kind: "type"; text: string } | { kind: "key"; key: string } | { kind: "scroll"; dy: number }
  | { kind: "back" } | { kind: "forward" } | { kind: "reload" };
export type DriveResult = { url: string; title: string; image: string };

const W = 1280, H = 860;
// Keys that go to the page as they are (everything printable is typed as text).
const NAMED = new Set(["Enter", "Backspace", "Tab", "Escape", "Delete", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
  "PageDown", "PageUp", "Home", "End", "Insert", "F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10", "F11", "F12"]);
const MAC = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);

type Live = { send: (cmd: Record<string, unknown>) => void; close: () => void };

/** Saker's browser, live: the page streams in real time and your mouse, keyboard, scrolling and clipboard go
 *  straight to it, like a browser of your own. Saker uses the same tab and sign-ins. Falls back to step-by-step
 *  pictures if a live connection isn't possible. */
export default function LiveBrowser({ drive, stream, poll, start, autoFocus, hint }: {
  drive: (cmd: DriveCommand) => Promise<DriveResult>;
  stream?: string;         // API path of the live connection, e.g. /work/jobs/<id>/browser/live
  poll?: boolean;          // (picture mode) refresh on its own while Saker is working
  start?: string;          // open this first
  autoFocus?: boolean;
  hint?: string;
}) {
  const [mode, setMode] = useState<"connecting" | "live" | "pictures">(stream ? "connecting" : "pictures");
  const [image, setImage] = useState<string | null>(null);
  const [page, setPage] = useState({ url: "", title: "" });
  const [tabs, setTabs] = useState<{ id: string; title: string; url: string; active: boolean }[]>([]);
  const [address, setAddress] = useState("");
  const addressBox = useRef<HTMLInputElement>(null);
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const keys = useRef<HTMLInputElement>(null);   // phones: a hidden box that brings up the keyboard and streams letters
  const typedSoFar = useRef("");
  const live = useRef<Live | null>(null);
  const waiting = useRef<Record<string, unknown>[]>([]);  // sent while still connecting; replayed once we know how
  const view = useRef<HTMLDivElement>(null);
  const shot = useRef<HTMLImageElement>(null);
  const lastUrl = useRef<string | null>(null);
  const touch = typeof window !== "undefined" && window.matchMedia?.("(hover: none)").matches;

  const showPage = useCallback((raw: string, title: string) => {
    const url = raw === "about:blank" ? "" : raw;
    setPage({ url, title });
    setEditing(e => { if (!e) setAddress(url); return e; });
  }, []);

  // ---------------------------------------------------------------- live connection
  useEffect(() => {
    if (!stream) return;
    let socket: WebSocket | null = null;
    let stopped = false;
    let retry = 0;
    let timer = 0;
    const connect = () => {
      socket = new WebSocket(socketUrl(stream));
      socket.binaryType = "blob";
      let opened = false;
      socket.onopen = () => {
        opened = true; retry = 0;
        socket!.send(JSON.stringify({ token: getToken() }));
        if (start) socket!.send(JSON.stringify({ kind: "goto", text: start }));
        else socket!.send(JSON.stringify({ kind: "state" }));
        live.current = { send: cmd => { if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(cmd)); }, close: () => socket?.close() };
        for (const cmd of waiting.current.splice(0)) live.current.send(cmd);
        setMode("live"); setError(null);
      };
      socket.onmessage = (event) => {
        if (typeof event.data !== "string") {
          const url = URL.createObjectURL(event.data as Blob);
          setImage(url);
          if (lastUrl.current) URL.revokeObjectURL(lastUrl.current);
          lastUrl.current = url;
          setBusy(false);
          return;
        }
        const msg = JSON.parse(event.data);
        if (msg.type === "state") { showPage(msg.url || "", msg.title || ""); if (Array.isArray(msg.tabs)) setTabs(msg.tabs); }
        else if (msg.type === "error") { setError(msg.message); setBusy(false); }
        else if (msg.type === "focus") {
          // A tap landed in a text box: keep the keyboard up. Anywhere else: put it away.
          if (!msg.editable && document.activeElement === keys.current) keys.current?.blur();
        }
        else if (msg.type === "copied") {
          const text = String(msg.text || "");
          if (!text) { setNotice("Nothing is selected on the page."); return; }
          navigator.clipboard?.writeText(text).then(() => setNotice("Copied")).catch(() => setNotice("Your browser didn't allow copying."));
        }
      };
      socket.onclose = (event) => {
        live.current = null;
        if (stopped) return;
        if (event.code === 4401 || event.code === 4404) { setMode("pictures"); return; }
        if (!opened) { setMode("pictures"); return; }  // live connections aren't possible here: use pictures
        retry += 1;
        setMode("connecting");
        timer = window.setTimeout(connect, Math.min(8000, 500 * 2 ** retry));
      };
    };
    connect();
    return () => { stopped = true; window.clearTimeout(timer); socket?.close(); live.current = null; };
  }, [stream, start, showPage]);

  useEffect(() => () => { if (lastUrl.current) URL.revokeObjectURL(lastUrl.current); }, []);
  useEffect(() => { if (!notice) return; const t = window.setTimeout(() => setNotice(null), 1800); return () => window.clearTimeout(t); }, [notice]);
  useEffect(() => { if (autoFocus) view.current?.focus(); }, [autoFocus]);

  // ---------------------------------------------------------------- picture mode (fallback)
  const queue = useRef(Promise.resolve());
  const pictures = useCallback((cmd: DriveCommand) => {
    queue.current = queue.current.then(async () => {
      setBusy(true); setError(null);
      try {
        const r = await drive(cmd);
        setImage(`data:image/jpeg;base64,${r.image}`);
        showPage(r.url, r.title);
      } catch (e) { setError(e instanceof Error ? e.message : "That didn't work."); }
      finally { setBusy(false); }
    });
    return queue.current;
  }, [drive, showPage]);
  useEffect(() => {
    if (mode !== "pictures") return;
    const queued = waiting.current.splice(0);
    const opened = queued.some(c => c.kind === "goto");
    void pictures(start && !opened ? { kind: "goto", text: start } : { kind: "view" });
    for (const cmd of queued) {
      if (cmd.kind === "wheel") void pictures({ kind: "scroll", dy: Number(cmd.dy) || 0 });
      else if (["goto", "click", "type", "key", "back", "forward", "reload"].includes(String(cmd.kind))) void pictures(cmd as DriveCommand);
    }
  }, [mode, pictures, start]);
  useEffect(() => {
    if (mode !== "pictures" || !poll) return;
    const t = window.setInterval(() => { if (!document.hidden) void pictures({ kind: "view" }); }, 2500);
    return () => window.clearInterval(t);
  }, [mode, poll, pictures]);

  // ---------------------------------------------------------------- one way to send, either mode
  const send = useCallback((cmd: Record<string, unknown>) => {
    if (live.current) { live.current.send(cmd); return; }
    if (mode !== "pictures") { if (cmd.kind !== "move") waiting.current.push(cmd); return; }
    const kind = cmd.kind as string;
    if (kind === "wheel") void pictures({ kind: "scroll", dy: Number(cmd.dy) || 0 });
    else if (kind === "click" || kind === "up") { if (kind === "click") void pictures({ kind: "click", x: Number(cmd.x), y: Number(cmd.y) }); }
    else if (["goto", "type", "key", "back", "forward", "reload"].includes(kind)) void pictures(cmd as DriveCommand);
  }, [mode, pictures]);

  // ---------------------------------------------------------------- mouse, wheel, keyboard, clipboard
  const point = (e: { clientX: number; clientY: number }) => {
    const box = shot.current?.getBoundingClientRect();
    if (!box) return { x: 0, y: 0 };
    return { x: ((e.clientX - box.left) / box.width) * W, y: ((e.clientY - box.top) / box.height) * H };
  };
  const moved = useRef(0);
  const down = useRef(false);
  function onPointerDown(e: React.PointerEvent) {
    if (e.pointerType === "touch") return;  // taps are clicks (onClick)
    view.current?.focus();
    down.current = true;
    e.currentTarget.setPointerCapture(e.pointerId);
    const button = e.button === 2 ? "right" : e.button === 1 ? "middle" : "left";
    if (live.current) send({ kind: "down", ...point(e), button, count: e.detail || 1 });
  }
  function onPointerUp(e: React.PointerEvent) {
    if (e.pointerType === "touch") return;
    down.current = false;
    const button = e.button === 2 ? "right" : e.button === 1 ? "middle" : "left";
    if (live.current) send({ kind: "up", ...point(e), button, count: e.detail || 1 });
    else send({ kind: "click", ...point(e) });
  }
  function onPointerMove(e: React.PointerEvent) {
    if (!live.current || e.pointerType === "touch") return;
    const now = performance.now();
    if (now - moved.current < (down.current ? 30 : 60)) return;  // hover menus and text selection, without flooding
    moved.current = now;
    send({ kind: "move", ...point(e) });
  }
  function onTap(e: React.MouseEvent) {
    if (!touch) return;
    // Focus inside the tap itself, or the phone won't show its keyboard; it closes again if the tap wasn't on a box.
    typedSoFar.current = "";
    if (keys.current) { keys.current.value = ""; keys.current.focus({ preventScroll: true }); }
    else view.current?.focus();
    send({ kind: "click", ...point(e) });
  }
  // Every change in the hidden box goes to the page as it happens: new letters are typed, removed ones deleted.
  // Comparing old and new text also handles autocorrect and swipe typing, which replace whole words.
  function onKeysInput(e: React.FormEvent<HTMLInputElement>) {
    const now = e.currentTarget.value;
    const before = typedSoFar.current;
    let same = 0;
    while (same < before.length && same < now.length && before[same] === now[same]) same++;
    for (let i = 0; i < before.length - same; i++) send({ kind: "key", key: "Backspace" });
    if (now.length > same) send({ kind: "type", text: now.slice(same) });
    typedSoFar.current = now;
  }
  function onKeysKey(e: React.KeyboardEvent<HTMLInputElement>) {
    const special: Record<string, string> = { Enter: "Enter", Tab: "Tab", Escape: "Escape", ArrowLeft: "ArrowLeft",
      ArrowRight: "ArrowRight", ArrowUp: "ArrowUp", ArrowDown: "ArrowDown" };
    if (special[e.key]) {
      e.preventDefault();
      send({ kind: "key", key: special[e.key] });
      if (e.key === "Enter") { typedSoFar.current = ""; e.currentTarget.value = ""; }
    } else if (e.key === "Backspace" && !e.currentTarget.value) {
      e.preventDefault();  // nothing typed here yet: delete what's already in the page's box
      send({ kind: "key", key: "Backspace" });
    }
  }
  function showKeyboard() {
    typedSoFar.current = "";
    if (keys.current) { keys.current.value = ""; keys.current.focus({ preventScroll: true }); }
  }
  const wheel = useRef({ dx: 0, dy: 0, t: 0, x: 0, y: 0 });
  function onWheel(e: React.WheelEvent) {
    const w = wheel.current;
    w.dx += e.deltaX; w.dy += e.deltaY;
    Object.assign(w, point(e));
    if (w.t) return;
    w.t = window.setTimeout(() => {
      const { dx, dy, x, y } = wheel.current;
      wheel.current = { dx: 0, dy: 0, t: 0, x: 0, y: 0 };
      send({ kind: "wheel", dx, dy, x, y });
    }, live.current ? 40 : 160);
  }
  const pending = useRef("");
  const flush = useRef(0);
  function flushNow() {
    window.clearTimeout(flush.current); flush.current = 0;
    const t = pending.current; pending.current = "";
    if (t) send({ kind: "type", text: t });
  }
  function typeSoon(text: string) {
    pending.current += text;
    window.clearTimeout(flush.current);
    flush.current = window.setTimeout(flushNow, live.current ? 25 : 140);
  }
  function onKey(e: React.KeyboardEvent) {
    const mod = MAC ? e.metaKey : e.ctrlKey;
    const lower = e.key.toLowerCase();
    if (mod && lower === "c") { e.preventDefault(); flushNow(); send({ kind: "copy" }); return; }
    if (mod && lower === "v") return;  // the paste event brings your clipboard (onPaste)
    if (mod && ["a", "x", "z", "y", "f"].includes(lower)) {
      e.preventDefault(); flushNow();
      if (lower === "x") send({ kind: "copy" });
      send({ kind: "key", key: `Control+${lower === "x" ? "x" : lower}` });
      return;
    }
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key.length === 1) { e.preventDefault(); typeSoon(e.key); return; }
    if (NAMED.has(e.key)) {
      e.preventDefault(); flushNow();
      send({ kind: "key", key: `${e.shiftKey ? "Shift+" : ""}${e.key}` });
      if (e.key === "Enter") setBusy(true);
    }
  }
  function onPaste(e: React.ClipboardEvent) {
    const text = e.clipboardData.getData("text");
    if (text) { e.preventDefault(); flushNow(); send({ kind: "type", text }); setNotice("Pasted"); }
  }
  async function pasteButton() {
    try {
      const text = await navigator.clipboard.readText();
      if (text) { send({ kind: "type", text }); setNotice("Pasted"); }
    } catch { setNotice("Press Ctrl+V on the page to paste."); }
  }
  function go(where: string) {
    setEditing(false); setBusy(true); setError(null);
    send({ kind: "goto", text: where });
    view.current?.focus();
  }

  const loading = busy || mode === "connecting";
  return (
    <div className="sk-live">
      {mode === "live" && tabs.length > 0 && (
        <div className="sk-live-tabs" role="tablist" aria-label="Browser tabs">
          {tabs.map(t => (
            <div key={t.id} className="sk-live-tab" data-active={t.active || undefined}>
              <button type="button" role="tab" aria-selected={t.active} title={t.title || t.url || "New tab"}
                      onClick={() => { if (!t.active) send({ kind: "tab_switch", tab: t.id }); }}>
                {t.url ? <img src={`https://www.google.com/s2/favicons?domain=${encodeURIComponent(hostOf(t.url))}&sz=32`} alt="" width={14} height={14} />
                  : <Globe size={13} aria-hidden />}
                <span>{t.title || hostOf(t.url) || "New tab"}</span>
              </button>
              <button type="button" className="sk-live-tab-x" aria-label={`Close ${t.title || "tab"}`}
                      onClick={() => send({ kind: "tab_close", tab: t.id })}><X size={12} /></button>
            </div>
          ))}
          <button type="button" className="sk-icon-btn sk-live-tab-new" aria-label="New tab" title="New tab"
                  onClick={() => { send({ kind: "tab_new" }); setEditing(true); setAddress(""); addressBox.current?.focus(); }}><Plus size={15} /></button>
        </div>
      )}
      <form className="sk-live-bar" onSubmit={e => { e.preventDefault(); if (address.trim()) go(address.trim()); }}>
        <button type="button" className="sk-icon-btn" onClick={() => send({ kind: "back" })} aria-label="Back" title="Back"><ArrowLeft size={16} /></button>
        <button type="button" className="sk-icon-btn" onClick={() => send({ kind: "forward" })} aria-label="Forward" title="Forward"><ArrowRight size={16} /></button>
        <button type="button" className="sk-icon-btn" onClick={() => send({ kind: busy ? "stop" : "reload" })}
                aria-label={busy ? "Stop loading" : "Reload"} title={busy ? "Stop" : "Reload"}>
          {busy ? <X size={15} /> : <RotateCw size={15} />}
        </button>
        <label className="sk-live-address">
          {loading ? <Loader2 size={13} className="sk-spin" aria-hidden /> : editing || !page.url ? <Search size={13} aria-hidden /> : <Lock size={12} aria-hidden />}
          <input ref={addressBox} value={address} onChange={e => setAddress(e.target.value)} onFocus={e => { setEditing(true); e.currentTarget.select(); }}
                 onBlur={() => setEditing(false)} placeholder="Search or type an address" aria-label="Address or search"
                 inputMode="url" autoCapitalize="off" autoCorrect="off" spellCheck={false} enterKeyHint="go" />
        </label>
        <button type="button" className="sk-icon-btn" onClick={() => { flushNow(); send({ kind: "copy" }); }} aria-label="Copy selected text" title="Copy selected text"><ClipboardCopy size={15} /></button>
        <button type="button" className="sk-icon-btn" onClick={() => void pasteButton()} aria-label="Paste" title="Paste"><Clipboard size={15} /></button>
        <span className="sk-live-mode" data-mode={mode} title={mode === "live" ? "Live" : mode === "connecting" ? "Connecting" : "Updates step by step"}>
          {mode === "live" ? "Live" : mode === "connecting" ? "…" : "Steps"}
        </span>
      </form>
      <div ref={view} className="sk-live-view" tabIndex={0} onKeyDown={onKey} onPaste={onPaste} onWheel={onWheel}
           onPointerDown={onPointerDown} onPointerUp={onPointerUp} onPointerMove={onPointerMove} onClick={onTap}
           onContextMenu={e => e.preventDefault()}
           aria-label={`${BRAND.ai}'s browser${page.title ? `: ${page.title}` : ""}. Click to use it; type when it's focused.`}>
        {image
          ? <img ref={shot} src={image} alt={page.title || "The page"} draggable={false} />
          : <div className="sk-pbrowser-blank">{mode === "connecting" && <Loader2 size={20} className="sk-spin" aria-hidden />}</div>}
        {error && <p className="sk-live-error" role="alert">{error}</p>}
        {notice && <p className="sk-live-notice" role="status">{notice}</p>}
      </div>
      {touch ? (
        <div className="sk-live-type">
          <input ref={keys} className="sk-live-keys" onInput={onKeysInput} onKeyDown={onKeysKey}
                 aria-label="Type into the page" autoCapitalize="off" autoCorrect="off" autoComplete="off" spellCheck={false}
                 enterKeyHint="go" />
          <button type="button" className="sk-live-key sk-live-key-wide" onClick={showKeyboard}><Keyboard size={15} aria-hidden /> Type</button>
          <button type="button" className="sk-live-key" onClick={() => send({ kind: "key", key: "Backspace" })} aria-label="Delete a character"><Delete size={15} /></button>
          <button type="button" className="sk-live-key" onClick={() => send({ kind: "key", key: "Tab" })}>Tab</button>
          <button type="button" className="sk-live-key" onClick={() => send({ kind: "key", key: "Enter" })}>Enter</button>
        </div>
      ) : (
        <p className="sk-live-hint"><MousePointerClick size={13} aria-hidden />{hint ?? "Click the page to use it, then type. Select text and press Ctrl+C to copy. Passwords go straight to the site; Saker never sees them."}</p>
      )}
    </div>
  );
}

function hostOf(url: string) {
  try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return ""; }
}
