import { useEffect, useRef, useState } from "react";
import { SearchAddon } from "xterm-addon-search";
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, ClipboardPaste, Copy, Eraser, Plus, Search, SquareTerminal, Trash2, X } from "lucide-react";
import { Terminal } from "xterm";
import { FitAddon } from "@xterm/addon-fit";
import { WebLinksAddon } from "xterm-addon-web-links";
import "xterm/css/xterm.css";
import { apiWebSocket, api } from "../lib/api";

type Props = {
  projectId: string;
  sandboxId?: string | null;
  active: boolean;
  /** In Saker for desktop, a folder on this computer: terminals open there, natively. */
  localPath?: string | null;
  /** Open a new terminal in this folder of the project (changes each time it's asked). */
  openAt?: { dir: string; n: number } | null;
  /** Run a command in its own named terminal (reused the next time the same thing runs). */
  runAt?: { name: string; command: string; dir?: string; n: number; /** Type it, and leave pressing Enter to the person. */ typeOnly?: boolean } | null;
  /** Changes with the colour theme, so the terminal's colours follow it. */
  themeKey?: string;
};

type TauriBits = {
  invoke: (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;
  listen?: (event: string, handler: (ev: { payload: { session_id: string; data?: string; code?: number | null } }) => void) => Promise<() => void>;
};
function tauri(): TauriBits | null {
  const w = window as unknown as { __TAURI__?: { core?: { invoke: TauriBits["invoke"] }; event?: { listen: TauriBits["listen"] } } };
  const invoke = w.__TAURI__?.core?.invoke;
  return invoke ? { invoke, listen: w.__TAURI__?.event?.listen } : null;
}
const joinPath = (root: string, dir: string) => (dir ? `${root.replace(/[\\/]+$/, "")}${root.includes("\\") ? "\\" : "/"}${dir.replace(/\//g, root.includes("\\") ? "\\" : "/")}` : root);

/** The editor's colours (including installed colour themes), with terminal colours readable on light and dark. */
function colours(el: HTMLElement) {
  const ide = el.closest<HTMLElement>(".kide");
  const css = getComputedStyle(ide || document.documentElement);
  const v = (name: string, fallback: string) => css.getPropertyValue(name).trim() || fallback;
  const light = ide?.dataset.ideTone === "light";
  return {
    background: v("--bg-sidebar", "#1f1e1d"), foreground: v("--text", "#faf9f5"), cursor: v("--accent", "#20b486"), selectionBackground: "rgba(32, 180, 134, 0.28)",
    ...(light
      ? { black: "#1f1e1d", red: "#b3382c", green: "#1f7a4d", yellow: "#8a6100", blue: "#2563b0", magenta: "#8b3fa0", cyan: "#0f7480", white: "#6b6860", brightBlack: "#75726a", brightRed: "#c9483b", brightGreen: "#1f8a56", brightYellow: "#96700c", brightBlue: "#2f74c9", brightMagenta: "#9c4db3", brightCyan: "#138290", brightWhite: "#1f1e1d" }
      : { black: "#3a3935", red: "#e8796a", green: "#5fc795", yellow: "#e5b95c", blue: "#6fb1e8", magenta: "#c994d8", cyan: "#5fc3ce", white: "#d8d5ca", brightBlack: "#8a877d", brightRed: "#f29384", brightGreen: "#7fdcae", brightYellow: "#f2cd7c", brightBlue: "#92c7f2", brightMagenta: "#dcb0e8", brightCyan: "#82d8e1", brightWhite: "#faf9f5" }),
  };
}

type Tab = { id: string; mode: string; name?: string };

export default function TerminalPanel({ projectId, sandboxId, active, localPath, openAt, runAt, themeKey }: Props) {
  const hostRef = useRef<HTMLDivElement>(null);
  const termRef = useRef<Terminal | null>(null);
  const fitRef = useRef<FitAddon | null>(null);
  const findRef = useRef<SearchAddon | null>(null);
  const [finding, setFinding] = useState<string | null>(null);
  const [tabs, setTabs] = useState<Tab[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const sockets = useRef<Map<string, WebSocket>>(new Map());
  const buffers = useRef<Map<string, string>>(new Map());
  const activeIdRef = useRef<string | null>(null);
  const [ctrl, setCtrl] = useState(false);
  const ctrlRef = useRef(false);
  const [copied, setCopied] = useState(false);
  const touch = typeof window !== "undefined" && !!window.matchMedia?.("(hover: none)").matches;
  useEffect(() => { ctrlRef.current = ctrl; }, [ctrl]);

  /** Send keystrokes to the terminal that's showing (used by the extra keys on phones too). */
  function sendInput(data: string) {
    const id = activeIdRef.current;
    const ws = id ? sockets.current.get(id) : undefined;
    if (ws && (ws.readyState === undefined || ws.readyState === WebSocket.OPEN)) ws.send(JSON.stringify({ type: "input", data }));
  }
  async function copySelection() {
    const text = termRef.current?.getSelection();
    if (!text) return;
    try { await navigator.clipboard.writeText(text); setCopied(true); window.setTimeout(() => setCopied(false), 1200); } catch { /* blocked */ }
  }
  async function paste() {
    try { const text = await navigator.clipboard.readText(); if (text) sendInput(text); } catch { /* blocked: long-press paste still works */ }
    termRef.current?.focus();
  }

  useEffect(() => {
    activeIdRef.current = activeId;
  }, [activeId]);

  useEffect(() => {
    if (!hostRef.current || termRef.current) return;
    const term = new Terminal({
      convertEol: true,
      cursorBlink: true,
      fontFamily: "'JetBrains Mono Variable', 'JetBrains Mono', 'Cascadia Code', 'SF Mono', ui-monospace, Menlo, Consolas, monospace",
      fontSize: window.matchMedia?.("(max-width: 640px)").matches ? 12 : 12.5,
      lineHeight: 1.3,
      scrollback: 5000,
      macOptionIsMeta: true,
      theme: colours(hostRef.current),
    });
    const fit = new FitAddon();
    term.loadAddon(fit);
    // Links open in a new tab; Ctrl/Cmd+C copies a selection (and is still "interrupt" when nothing is selected).
    term.loadAddon(new WebLinksAddon((_e, uri) => window.open(uri, "_blank", "noopener,noreferrer")));
    term.attachCustomKeyEventHandler((e) => {
      if (e.type === "keydown" && (e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "f") { setFinding((f) => f ?? ""); return false; }
      // The editor's own shortcuts (open the terminal, find a file with Shift, function keys) still work from here.
      if ((e.ctrlKey || e.metaKey) && (e.code === "Backquote" || (e.shiftKey && !["c", "v"].includes(e.key.toLowerCase()))) || /^F\d+$/.test(e.key)) return false;
      if (e.type === "keydown" && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "c" && term.hasSelection()) {
        void navigator.clipboard?.writeText(term.getSelection());
        term.clearSelection();
        return false;
      }
      return true;
    });
    const finder = new SearchAddon();
    term.loadAddon(finder);
    findRef.current = finder;
    term.open(hostRef.current);
    fit.fit();
    termRef.current = term;
    fitRef.current = fit;
    // The panel is resized by its edge as well as with the window.
    const onResize = new ResizeObserver(() => { if (hostRef.current?.offsetWidth) fit.fit(); });
    onResize.observe(hostRef.current);
    return () => {
      onResize.disconnect();
      term.dispose();
      termRef.current = null;
    };
  }, []);

  useEffect(() => { if (termRef.current && hostRef.current) termRef.current.options.theme = colours(hostRef.current); }, [themeKey]);

  const autoOpened = useRef(false);
  useEffect(() => {
    if (!active) return;
    fitRef.current?.fit();
    // Like other editors, showing the terminal opens one if none is running.
    // Terminals keep running while the panel is closed: open the ones already running here first.
    if (runAt || openAt) autoOpened.current = true; // something else is about to open one
    if (tabs.length === 0 && !autoOpened.current) {
      autoOpened.current = true;
      void reopenOrOpen();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active]);

  useEffect(() => {
    const term = termRef.current;
    if (!term || !activeId) return;
    window.setTimeout(() => fitRef.current?.fit(), 0);
    // Swap buffer for this tab
    term.reset();
    const buf = buffers.current.get(activeId) || "";
    if (buf) term.write(buf);
    const ws = sockets.current.get(activeId);
    const disposable = term.onData((raw) => {
      let data = raw;
      // The Ctrl key on the phone's extra keys: the next letter becomes Ctrl+letter (Ctrl+C, Ctrl+D…).
      if (ctrlRef.current && raw.length === 1 && /[a-z@[\\\]^_ ]/i.test(raw)) {
        data = raw === " " ? "\x00" : String.fromCharCode(raw.toUpperCase().charCodeAt(0) & 31);
        setCtrl(false);
      }
      if (ws && (ws.readyState === undefined || ws.readyState === WebSocket.OPEN)) ws.send(JSON.stringify({ type: "input", data }));
    });
    return () => disposable.dispose();
  }, [activeId]);

  function appendBuffer(id: string, chunk: string) {
    buffers.current.set(id, (buffers.current.get(id) || "") + chunk);
    if (activeIdRef.current === id) termRef.current?.write(chunk);
  }

  // Native terminals (Saker for desktop): output arrives as app events. Listen once, before the first
  // terminal starts, so its first prompt isn't lost.
  const listening = useRef<Promise<void> | null>(null);
  const exited = useRef<Set<string>>(new Set());
  function listenOnce(t: TauriBits) {
    if (!listening.current && t.listen) {
      const listen = t.listen;
      listening.current = (async () => {
        const offOut = await listen("pty://output", (ev) => { if (ev.payload.data) appendBuffer(ev.payload.session_id, ev.payload.data); });
        const offExit = await listen("pty://exit", (ev) => {
          exited.current.add(ev.payload.session_id);
          appendBuffer(ev.payload.session_id, `\r\n\x1b[2mProcess exited${ev.payload.code != null ? ` with code ${ev.payload.code}` : ""}. Press any key to close.\x1b[0m\r\n`);
        });
        unlisten.current = () => { offOut(); offExit(); };
      })();
    }
    return listening.current || Promise.resolve();
  }
  const unlisten = useRef<(() => void) | null>(null);
  useEffect(() => () => { unlisten.current?.(); }, []);

  async function openDesktopPty(cols: number, rows: number, dir = "", name?: string) {
    const t = tauri();
    if (!t || !localPath) return null;
    await listenOnce(t);
    const id = String(await t.invoke("pty_open", { cols, rows, cwd: joinPath(localPath, dir), shell: null }));
    const fake = {
      send: (raw: string) => {
        try {
          const msg = JSON.parse(raw) as { type?: string; data?: string; cols?: number; rows?: number };
          if (msg.type === "input" && msg.data) {
            if (exited.current.has(id)) { closeTab(id); return; }
            void t.invoke("pty_write", { sessionId: id, data: msg.data });
          }
          if (msg.type === "resize") void t.invoke("pty_resize", { sessionId: id, cols: msg.cols || cols, rows: msg.rows || rows });
        } catch { /* ignore */ }
      },
      close: () => { void t.invoke("pty_close", { sessionId: id }); },
    } as unknown as WebSocket;
    sockets.current.set(id, fake);
    if (!buffers.current.has(id)) buffers.current.set(id, "");
    setTabs((tb) => [...tb, { id, mode: "local", name }]);
    setActiveId(id);
    return id;
  }

  // Keep the native terminal's size in step with the panel.
  useEffect(() => {
    const term = termRef.current;
    if (!term) return;
    const d = term.onResize(({ cols, rows }) => {
      const id = activeIdRef.current;
      const ws = id ? sockets.current.get(id) : undefined;
      if (ws && (ws.readyState === undefined || ws.readyState === WebSocket.OPEN)) ws.send(JSON.stringify({ type: "resize", cols, rows }));
    });
    return () => d.dispose();
  }, []);

  // "Open in terminal" from the file tree.
  const asked = useRef(0);
  useEffect(() => {
    if (!openAt || asked.current === openAt.n) return;
    asked.current = openAt.n;
    void openTab(openAt.dir);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openAt?.n]);

  async function openTab(dir = "", name?: string): Promise<string | null> {
    setError("");
    try {
      fitRef.current?.fit();
      const cols = termRef.current?.cols || 80;
      const rows = termRef.current?.rows || 24;
      const desktop = await openDesktopPty(cols, rows, dir, name);
      if (desktop) return desktop;
      const session = await api.createPtySession({
        project_id: projectId,
        cols,
        rows,
        sandbox_id: sandboxId || undefined,
      });
      attach(session, cols, rows, name);
      return session.id;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't open a terminal.");
      return null;
    }
  }

  // Run something in a terminal with its name on the tab.
  const taskTabs = useRef<Map<string, string>>(new Map());
  const ran = useRef(0);
  useEffect(() => {
    if (!runAt || ran.current === runAt.n) return;
    ran.current = runAt.n;
    autoOpened.current = true; // this is the terminal: don't open an empty one beside it
    void (async () => {
      const old = taskTabs.current.get(runAt.name);
      let id = old && sockets.current.has(old) && !exited.current.has(old) ? old : null;
      const again = !!id;
      if (id) { setActiveId(id); sendTo(id, "\x03"); } else id = await openTab(runAt.dir, runAt.name);
      if (!id) return;
      taskTabs.current.set(runAt.name, id);
      const line = `${!localPath && runAt.dir && !again ? `cd "${runAt.dir}" && ` : ""}${runAt.command}${runAt.typeOnly ? "" : "\r"}`;
      window.setTimeout(() => sendTo(id!, line), again ? 250 : 350);
      window.setTimeout(() => termRef.current?.focus(), 0);
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runAt?.n]);
  function sendTo(id: string, data: string, tries = 40) {
    const ws = sockets.current.get(id);
    if (!ws) return;
    if (ws.readyState === undefined || ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "input", data }));
    else if (tries > 0) window.setTimeout(() => sendTo(id, data, tries - 1), 150);
  }

  async function reopenOrOpen() {
    if (localPath && tauri()) { await openTab(); return; }
    try {
      const running = (await api.listPtySessions()).sessions
        .filter((x) => x.alive && x.project_id === projectId && x.mode !== "local");
      if (running.length) {
        const cols = termRef.current?.cols || 80;
        const rows = termRef.current?.rows || 24;
        running.forEach((x) => attach({ id: x.id, mode: x.mode, ws_path: `/api/pty/sessions/${x.id}/ws` }, cols, rows));
        return;
      }
    } catch { /* fall back to a new one */ }
    await openTab();
  }

  function attach(session: { id: string; mode: string; ws_path: string }, cols: number, rows: number, name?: string) {
    if (sockets.current.has(session.id)) return;
    {
      const ws = apiWebSocket(`${session.ws_path}`);
      ws.binaryType = "arraybuffer";
      ws.onmessage = (ev) => {
        if (typeof ev.data === "string") {
          try {
            const msg = JSON.parse(ev.data);
            if (msg.type === "error") setError(String(msg.message || "The terminal stopped unexpectedly."));
            if (msg.type !== "ready" && msg.type !== "error") {
              appendBuffer(session.id, ev.data);
            }
          } catch {
            appendBuffer(session.id, ev.data);
          }
          return;
        }
        const bytes = new Uint8Array(ev.data as ArrayBuffer);
        const text = new TextDecoder().decode(bytes);
        appendBuffer(session.id, text);
      };
      ws.onclose = () => appendBuffer(session.id, "\r\n\x1b[2mTerminal closed.\x1b[0m\r\n");
      ws.onerror = () => setError("Couldn't connect to the terminal. Check that the Saker Code server is running.");
      sockets.current.set(session.id, ws);
      buffers.current.set(session.id, "");
      setTabs((t) => (t.some((x) => x.id === session.id) ? t : [...t, { id: session.id, mode: session.mode, name }]));
      setActiveId(session.id);
      ws.onopen = () => ws.send(JSON.stringify({ type: "resize", cols, rows }));
    }
  }

  // Leaving (closing the panel) only disconnects: the shells keep running on the server.
  useEffect(() => () => {
    sockets.current.forEach((ws) => { if (!(ws instanceof WebSocket)) return; try { ws.onclose = null; ws.close(); } catch { /* already closed */ } });
    sockets.current.clear();
  }, []);

  function closeTab(id: string) {
    sockets.current.get(id)?.close();
    sockets.current.delete(id);
    buffers.current.delete(id);
    if (!exited.current.has(id) && !(localPath && tauri())) void api.deletePtySession(id).catch(() => undefined);
    exited.current.delete(id);
    const left = tabs.filter((x) => x.id !== id);
    setTabs((t) => t.filter((x) => x.id !== id));
    setActiveId((cur) => (cur === id ? left.at(-1)?.id || null : cur));
  }

  return (
    <div className="kide-pty">
      {tabs.length > 0 && (
        <div className="kide-pty-tabs" role="tablist" aria-label="Terminals">
          {tabs.map((t, i) => (
            <button key={t.id} type="button" role="tab" aria-selected={t.id === activeId} className={t.id === activeId ? "active" : ""} onClick={() => setActiveId(t.id)}>
              <SquareTerminal size={12} />{t.name ? t.name : t.mode === "local" ? (localPath ? `${localPath.split(/[\\/]/).filter(Boolean).pop()}${tabs.length > 1 ? ` ${i + 1}` : ""}` : `Terminal ${i + 1}`) : t.mode === "computer" ? `Your computer${tabs.length > 1 ? ` ${i + 1}` : ""}` : t.mode === "cloud" ? `Cloud ${i + 1}` : `Terminal ${i + 1}`}
              <span role="button" tabIndex={0} aria-label={`Close terminal ${i + 1}`}
                    onClick={(e) => { e.stopPropagation(); closeTab(t.id); }}
                    onKeyDown={(e) => e.key === "Enter" && closeTab(t.id)}><X size={11} /></span>
            </button>
          ))}
          <span className="kpty-actions">
            <button type="button" aria-label={copied ? "Copied" : "Copy the selection"} title="Copy the selection (Ctrl+C)" onClick={() => void copySelection()}><Copy size={13} /></button>
            <button type="button" aria-label="Paste" title="Paste" onClick={() => void paste()}><ClipboardPaste size={13} /></button>
            <button type="button" aria-label="Find in the terminal" title="Find (Ctrl+F)" onClick={() => setFinding((f) => (f === null ? "" : null))}><Search size={13} /></button>
            <button type="button" aria-label="New terminal" title="New terminal (Ctrl+Shift+`)" onClick={() => void openTab()}><Plus size={14} /></button>
            <button type="button" aria-label="Clear" title="Clear" onClick={() => { if (activeId) buffers.current.set(activeId, ""); termRef.current?.clear(); }}><Eraser size={13} /></button>
            <button type="button" aria-label="Close terminal" title="Close terminal" onClick={() => activeId && closeTab(activeId)}><Trash2 size={13} /></button>
          </span>
        </div>
      )}
      {error ? <p className="kide-panel-empty" style={{ color: "var(--danger)" }}>{error}</p> : null}
      {finding !== null && tabs.length > 0 && (
        <div className="kpty-find"><input autoFocus value={finding} placeholder="Find" aria-label="Find in the terminal" onChange={(e) => { setFinding(e.target.value); findRef.current?.findPrevious(e.target.value, { incremental: true }); }}
          onKeyDown={(e) => { if (e.key === "Escape") { setFinding(null); termRef.current?.focus(); } if (e.key === "Enter") { if (e.shiftKey) findRef.current?.findNext(finding); else findRef.current?.findPrevious(finding); } }} />
          <button type="button" aria-label="Close" onClick={() => { setFinding(null); termRef.current?.focus(); }}><X size={12} /></button></div>
      )}
      <div ref={hostRef} className="kide-pty-host" style={{ display: active && tabs.length > 0 ? "block" : "none" }} />
      {touch && tabs.length > 0 && active && (
        // Keys a phone keyboard doesn't have, like any good mobile terminal.
        <div className="kpty-keys" role="toolbar" aria-label="Extra keys" onPointerDown={(e) => e.preventDefault()}>
          <button type="button" onClick={() => sendInput("\x1b")}>Esc</button>
          <button type="button" onClick={() => sendInput("\t")}>Tab</button>
          <button type="button" aria-pressed={ctrl} onClick={() => { setCtrl((c) => !c); termRef.current?.focus(); }}>Ctrl</button>
          <button type="button" aria-label="Up" onClick={() => sendInput("\x1b[A")}><ArrowUp size={14} /></button>
          <button type="button" aria-label="Down" onClick={() => sendInput("\x1b[B")}><ArrowDown size={14} /></button>
          <button type="button" aria-label="Left" onClick={() => sendInput("\x1b[D")}><ArrowLeft size={14} /></button>
          <button type="button" aria-label="Right" onClick={() => sendInput("\x1b[C")}><ArrowRight size={14} /></button>
          {["|", "/", "-", "~", "$"].map((k) => <button key={k} type="button" onClick={() => sendInput(k)}>{k}</button>)}
        </div>
      )}
      {tabs.length === 0 ? (
        <div className="kide-pty-empty">
          <span>{localPath ? `Run commands on this computer, in ${localPath}.` : "Run commands on this project's cloud computer. Open a folder from your computer to get a terminal on it."}</span>
          <button type="button" className="kbtn kbtn-sm" onClick={() => void openTab()}><SquareTerminal size={13} />Open a terminal</button>
        </div>
      ) : null}
    </div>
  );
}
