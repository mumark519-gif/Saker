import { useEffect, useRef, useState } from "react";
import { Terminal } from "xterm";
import { FitAddon } from "@xterm/addon-fit";
import "xterm/css/xterm.css";
import { api } from "../lib/api";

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
    const term = new Terminal({
      convertEol: true,
      fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
      fontSize: 13,
      theme: { background: "#0e0e10", foreground: "#e8e8ea" },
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

  useEffect(() => {
    if (!active) return;
    fitRef.current?.fit();
  }, [active]);

  useEffect(() => {
    const term = termRef.current;
    if (!term || !activeId) return;
    // Swap buffer for this tab
    term.reset();
    const buf = buffers.current.get(activeId) || "";
    if (buf) term.write(buf);
    const ws = sockets.current.get(activeId);
    const disposable = term.onData((data) => {
      ws?.send(JSON.stringify({ type: "input", data }));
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
    setTabs((t) => [...t, { id, mode: "desktop-conpty" }]);
    setActiveId(id);
    appendBuffer(id, "\r\n[kernel] Desktop ConPTY ready\r\n");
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
      const proto = window.location.protocol === "https:" ? "wss" : "ws";
      const ws = new WebSocket(`${proto}://${window.location.host}${session.ws_path}`);
      ws.binaryType = "arraybuffer";
      ws.onmessage = (ev) => {
        if (typeof ev.data === "string") {
          try {
            const msg = JSON.parse(ev.data);
            if (msg.type === "error") setError(String(msg.message || "PTY error"));
            if (msg.type === "ready") {
              appendBuffer(session.id, `\r\n[kernel] PTY ready · mode=${msg.mode}\r\n`);
            } else if (msg.type !== "error") {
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
      ws.onclose = () => appendBuffer(session.id, "\r\n[kernel] session closed\r\n");
      ws.onerror = () => setError("WebSocket error — is the API proxying /api/pty?");
      sockets.current.set(session.id, ws);
      buffers.current.set(session.id, "");
      setTabs((t) => [...t, { id: session.id, mode: session.mode }]);
      setActiveId(session.id);
      setTimeout(() => {
        ws.send(JSON.stringify({ type: "resize", cols, rows }));
      }, 200);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to open PTY");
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
      <div className="kide-pty-tabs">
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            className={t.id === activeId ? "active" : ""}
            onClick={() => setActiveId(t.id)}
          >
            {t.mode}:{t.id.slice(0, 6)}
            <span
              role="button"
              tabIndex={0}
              onClick={(e) => {
                e.stopPropagation();
                closeTab(t.id);
              }}
              onKeyDown={(e) => e.key === "Enter" && closeTab(t.id)}
            >
              ×
            </span>
          </button>
        ))}
        <button type="button" className="primary" onClick={() => void openTab()}>
          New Terminal
        </button>
      </div>
      {error ? <div className="error micro">{error}</div> : null}
      <div ref={hostRef} className="kide-pty-host" style={{ display: active ? "block" : "none" }} />
      {tabs.length === 0 ? (
        <p className="muted" style={{ padding: "0.5rem" }}>
          Open a real PTY session (ConPTY / pipe / Docker). Output is never fabricated. Each tab keeps its own buffer.
        </p>
      ) : null}
    </div>
  );
}
