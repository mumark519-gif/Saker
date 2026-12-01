import { FormEvent, useEffect, useState } from "react";
import { api } from "../lib/api";

type Props = {
  projectId: string;
  activePath: string | null;
  breakpoints?: number[];
  onLog: (line: string) => void;
};

export default function DebugPanel({ projectId, activePath, breakpoints = [], onLog }: Props) {
  const [adapters, setAdapters] = useState<Record<string, boolean>>({});
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [program, setProgram] = useState(activePath || "src/main.py");
  const [adapter, setAdapter] = useState("python");
  const [bpLine, setBpLine] = useState(1);
  const [stack, setStack] = useState("");
  const [variables, setVariables] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [configs, setConfigs] = useState<{ name: string; type?: string; program?: string; args?: string[] }[]>([]);
  const [configName, setConfigName] = useState("");

  useEffect(() => {
    void api
      .debugAdapters()
      .then((r) => setAdapters(r.available || {}))
      .catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    if (activePath) setProgram(activePath);
  }, [activePath]);

  useEffect(() => {
    void (async () => {
      for (const path of [".kernel/launch.json", ".vscode/launch.json"]) {
        try {
          const file = await api.readFile(projectId, path);
          const parsed = JSON.parse(file.content || "{}") as {
            configurations?: { name: string; type?: string; program?: string; args?: string[] }[];
          };
          if (parsed.configurations?.length) {
            setConfigs(parsed.configurations);
            setConfigName(parsed.configurations[0].name);
            const first = parsed.configurations[0];
            if (first.program) setProgram(String(first.program).replace("${workspaceFolder}/", "").replace("${workspaceFolder}", ""));
            if (first.type?.includes("python")) setAdapter("python");
            if (first.type?.includes("node")) setAdapter("node");
            onLog(`Loaded ${path} (${parsed.configurations.length} configs)`);
            return;
          }
        } catch {
          /* try next */
        }
      }
    })();
  }, [projectId, onLog]);

  useEffect(() => {
    if (!sessionId) return;
    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${window.location.host}/api/debug/sessions/${sessionId}/ws`);
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(String(ev.data));
        onLog(JSON.stringify(msg).slice(0, 500));
        if (msg.event === "stopped" || (msg.type === "event" && msg.event === "stopped")) {
          setStack(JSON.stringify(msg.body || msg, null, 2).slice(0, 2000));
          void api.debugCommand(sessionId, "stackTrace", { threadId: msg.body?.threadId || 1 }).catch(() => undefined);
          void api.debugCommand(sessionId, "scopes", { frameId: 0 }).catch(() => undefined);
        }
        if (msg.command === "scopes" || msg.command === "variables") {
          setVariables(JSON.stringify(msg.body || msg, null, 2).slice(0, 2000));
        }
      } catch {
        onLog(String(ev.data).slice(0, 200));
      }
    };
    ws.onerror = () => setError("Debug WebSocket error");
    return () => ws.close();
  }, [sessionId, onLog]);

  async function start(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (adapters[adapter] === false) {
        throw new Error(`Adapter "${adapter}" not available (install debugpy or configure NODE_DAP_COMMAND)`);
      }
      const s = await api.startDebugSession({
        project_id: projectId,
        adapter,
        program,
        args: [],
      });
      setSessionId(s.id);
      onLog(`Debug session ${s.id} (${s.adapter})`);
      const lines = breakpoints.length ? breakpoints : bpLine ? [bpLine] : [];
      if (lines.length) {
        await api.setDebugBreakpoints(s.id, program, lines);
        onLog(`Breakpoints ${program}: ${lines.join(", ")}`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function setBreakpoint() {
    if (!sessionId) return;
    try {
      const lines = breakpoints.length ? breakpoints : [bpLine];
      await api.setDebugBreakpoints(sessionId, program, lines);
      onLog(`Breakpoint(s) ${program}: ${lines.join(", ")}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  async function cmd(command: string) {
    if (!sessionId) return;
    try {
      await api.debugCommand(sessionId, command, {});
      onLog(`→ ${command}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  async function stop() {
    if (!sessionId) return;
    await api.stopDebugSession(sessionId).catch(() => undefined);
    setSessionId(null);
    onLog("Debug session stopped");
  }

  return (
    <div className="kide-debug-panel">
      <p className="muted" style={{ marginTop: 0 }}>
        DAP debugger (separate from Agent Debug mode). Click gutter to toggle breakpoints. Fail-closed if adapter missing.
      </p>
      <div className="muted" style={{ marginBottom: 8 }}>
        Adapters:{" "}
        {Object.entries(adapters).map(([id, ok]) => (
          <span key={id} style={{ marginRight: 8 }}>
            {id}
            {ok ? " ✓" : " ✗"}
          </span>
        ))}
      </div>
      {breakpoints.length > 0 && (
        <p className="muted" style={{ fontSize: 12 }}>
          Gutter BPs on {activePath}: {breakpoints.join(", ")}
        </p>
      )}
      <form onSubmit={start} className="cta-row" style={{ flexWrap: "wrap", gap: 8 }}>
        {configs.length > 0 && (
          <select
            value={configName}
            onChange={(e) => {
              setConfigName(e.target.value);
              const cfg = configs.find((c) => c.name === e.target.value);
              if (!cfg) return;
              if (cfg.program) {
                setProgram(String(cfg.program).replace("${workspaceFolder}/", "").replace("${workspaceFolder}", ""));
              }
              if (cfg.type?.includes("python")) setAdapter("python");
              if (cfg.type?.includes("node")) setAdapter("node");
            }}
          >
            {configs.map((c) => (
              <option key={c.name} value={c.name}>
                {c.name}
              </option>
            ))}
          </select>
        )}
        <select value={adapter} onChange={(e) => setAdapter(e.target.value)}>
          <option value="python">python (debugpy)</option>
          <option value="node">node (NODE_DAP_COMMAND)</option>
        </select>
        <input value={program} onChange={(e) => setProgram(e.target.value)} placeholder="program path" style={{ minWidth: 180 }} />
        <button className="primary" type="submit" disabled={busy}>
          Start
        </button>
        {sessionId && (
          <>
            <button type="button" onClick={() => void cmd("continue")}>
              Continue
            </button>
            <button type="button" onClick={() => void cmd("next")}>
              Step
            </button>
            <button type="button" onClick={() => void stop()}>
              Stop
            </button>
          </>
        )}
      </form>
      <div className="cta-row" style={{ marginTop: 8, gap: 8 }}>
        <input
          type="number"
          min={1}
          value={bpLine}
          onChange={(e) => setBpLine(Number(e.target.value) || 1)}
          style={{ width: 72 }}
        />
        <button type="button" disabled={!sessionId} onClick={() => void setBreakpoint()}>
          Set breakpoint
        </button>
      </div>
      {error && <p style={{ color: "#f87171" }}>{error}</p>}
      {stack && (
        <>
          <h4 style={{ marginBottom: 4 }}>Stack / stop event</h4>
          <pre style={{ fontSize: 11, maxHeight: 100, overflow: "auto" }}>{stack}</pre>
        </>
      )}
      {variables && (
        <>
          <h4 style={{ marginBottom: 4 }}>Scopes / variables</h4>
          <pre style={{ fontSize: 11, maxHeight: 100, overflow: "auto" }}>{variables}</pre>
        </>
      )}
    </div>
  );
}
