import { useEffect, useRef, useState } from "react";
import { Eraser, Plus, SquareTerminal, Trash2, X } from "lucide-react";
import { Terminal } from "xterm";
import { FitAddon } from "@xterm/addon-fit";
import "xterm/css/xterm.css";
import { apiWebSocket, api } from "../lib/api";

type Props = {
  projectId: string;
  sandboxId?: string | null;
  active: boolean;
};

type Tab = { id: string; mode: string };

export default function TerminalPanel({ projectId, sandboxId, active }: Props) {
  const hostRef = useRef<HTMLDivElement>(null);
  const termRef = useRef<Terminal | null>(null);
  const fitRef = useRef<FitAddon | null>(null);
  const [tabs, setTabs] = useState<Tab[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const sockets = useRef<Map<string, WebSocket>>(new Map());
  const buffers = useRef<Map<string, string>>(new Map());
  const activeIdRef = useRef<string | null>(null);

  useEffect(() => {
    activeIdRef.current = activeId;
  }, [activeId]);

  useEffect(() => {
    if (!hostRef.current || termRef.current) return;
    // Match the IDE's colours (including installed colour themes).
    const css = getComputedStyle(hostRef.current.closest(".kide") || document.documentElement);
    const v = (name: string, fallback: string) => css.getPropertyValue(name).trim() || fallback;
    const term = new Terminal({
      convertEol: true,
      cursorBlink: true,
      fontFamily: "'JetBrains Mono Variable', 'JetBrains Mono', 'Cascadia Code', 'SF Mono', ui-monospace, Menlo, Consolas, monospace",
      fontSize: 12.5,
      lineHeight: 1.3,
      theme: {
        background: v("--bg-sidebar", "#1f1e1d"),
        foreground: v("--text", "#faf9f5"),
        cursor: v("--accent", "#20b486"),
        selectionBackground: "rgba(32, 180, 134, 0.28)",
      },
    });
    const fit = new FitAddon();
    term.loadAddon(fit);
    term.open(hostRef.current);
    fit.fit();
    termRef.current = term;
    fitRef.current = fit;
    const onResize = () => fit.fit();
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      term.dispose();
      termRef.current = null;
    };
  }, []);

  const autoOpened = useRef(false);
  useEffect(() => {
    if (!active) return;
    fitRef.current?.fit();
    // Like other editors, showing the terminal opens one if none is running.
    if (tabs.length === 0 && !autoOpened.current) {
      autoOpened.current = true;
      void openTab();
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
    const disposable = term.onData((data) => {
      if (ws && (ws.readyState === undefined || ws.readyState === WebSocket.OPEN)) ws.send(JSON.stringify({ type: "input", data }));
    });
    return () => disposable.dispose();
  }, [activeId]);

  function appendBuffer(id: string, chunk: string) {
    buffers.current.set(id, (buffers.current.get(id) || "") + chunk);
    if (activeIdRef.current === id) termRef.current?.write(chunk);
  }

  async function openDesktopPty(cols: number, rows: number) {
    const w = window as unknown as {
      __TAURI__?: {
        core?: { invoke: (cmd: string, args?: Record<string, unknown>) => Promise<unknown> };
        event?: {
          listen: (
            event: string,
            handler: (ev: { payload: { session_id: string; data: string } }) => void,
          ) => Promise<() => void>;
        };
      };
    };
    const invoke = w.__TAURI__?.core?.invoke;
    if (!invoke) return null;
    const id = String(await invoke("pty_open", { cols, rows, cwd: null, shell: null }));
    const listen = w.__TAURI__?.event?.listen;
    if (listen) {
      await listen("pty://output", (ev) => {
        if (ev.payload.session_id === id) appendBuffer(id, ev.payload.data);
      });
    }
    const fake = {
      send: (raw: string) => {
        try {
          const msg = JSON.parse(raw) as { type?: string; data?: string; cols?: number; rows?: number };
          if (msg.type === "input" && msg.data) void invoke("pty_write", { sessionId: id, data: msg.data });
          if (msg.type === "resize") {
            void invoke("pty_resize", { sessionId: id, cols: msg.cols || cols, rows: msg.rows || rows });
          }
        } catch {
          /* ignore */
        }
      },
      close: () => {
        void invoke("pty_close", { sessionId: id });
      },
    } as unknown as WebSocket;
    sockets.current.set(id, fake);
    buffers.current.set(id, "");
    setTabs((t) => [...t, { id, mode: "local" }]);
    setActiveId(id);
    return id;
  }

  async function openTab() {
    setError("");
    try {
      const cols = termRef.current?.cols || 80;
      const rows = termRef.current?.rows || 24;
      const desktop = await openDesktopPty(cols, rows);
      if (desktop) return;
      const session = await api.createPtySession({
        project_id: projectId,
        cols,
        rows,
        sandbox_id: sandboxId || undefined,
      });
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
      setTabs((t) => [...t, { id: session.id, mode: session.mode }]);
      setActiveId(session.id);
      ws.onopen = () => ws.send(JSON.stringify({ type: "resize", cols, rows }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't open a terminal.");
    }
  }

  function closeTab(id: string) {
    sockets.current.get(id)?.close();
    sockets.current.delete(id);
    buffers.current.delete(id);
    void api.deletePtySession(id).catch(() => undefined);
    setTabs((t) => t.filter((x) => x.id !== id));
    setActiveId((cur) => (cur === id ? null : cur));
  }

  return (
    <div className="kide-pty">
      {tabs.length > 0 && (
        <div className="kide-pty-tabs" role="tablist" aria-label="Terminals">
          {tabs.map((t, i) => (
            <button key={t.id} type="button" role="tab" aria-selected={t.id === activeId} className={t.id === activeId ? "active" : ""} onClick={() => setActiveId(t.id)}>
              <SquareTerminal size={12} />{t.mode === "computer" ? `Your computer${tabs.length > 1 ? ` ${i + 1}` : ""}` : t.mode === "cloud" ? `Cloud ${i + 1}` : `Terminal ${i + 1}`}
              <span role="button" tabIndex={0} aria-label={`Close terminal ${i + 1}`}
                    onClick={(e) => { e.stopPropagation(); closeTab(t.id); }}
                    onKeyDown={(e) => e.key === "Enter" && closeTab(t.id)}><X size={11} /></span>
            </button>
          ))}
          <span className="kpty-actions">
            <button type="button" aria-label="New terminal" title="New terminal" onClick={() => void openTab()}><Plus size={14} /></button>
            <button type="button" aria-label="Clear" title="Clear" onClick={() => { if (activeId) buffers.current.set(activeId, ""); termRef.current?.clear(); }}><Eraser size={13} /></button>
            <button type="button" aria-label="Close terminal" title="Close terminal" onClick={() => activeId && closeTab(activeId)}><Trash2 size={13} /></button>
          </span>
        </div>
      )}
      {error ? <p className="kide-panel-empty" style={{ color: "var(--danger)" }}>{error}</p> : null}
      <div ref={hostRef} className="kide-pty-host" style={{ display: active && tabs.length > 0 ? "block" : "none" }} />
      {tabs.length === 0 ? (
        <div className="kide-pty-empty">
          <span>Run commands in this project. For a folder connected with Saker Connect, the terminal opens on your computer, in that folder. Otherwise it runs on the project's cloud computer.</span>
          <button type="button" className="kbtn kbtn-sm" onClick={() => void openTab()}><SquareTerminal size={13} />Open a terminal</button>
        </div>
      ) : null}
    </div>
  );
}
