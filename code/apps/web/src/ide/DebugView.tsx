import { forwardRef, useCallback, useEffect, useImperativeHandle, useRef, useState } from "react";
import { ArrowDownToDot, ArrowUpFromDot, Bug, ChevronRight, CircleStop, Pause, Play, Plus, RedoDot, RotateCw, SquareTerminal, X } from "lucide-react";
import { adapterFor, configForFile, DebugMissing, DebugSession, parseJsonc, type Breakpoint, type Frame, type LaunchConfig, type Scope, type Variable } from "./dap";

export type DebugHandle = { start: () => void; stop: () => void; step: (c: "continue" | "next" | "stepIn" | "stepOut" | "pause") => void; restart: () => void; breakpointsChanged: (path: string) => void; hover: (expression: string) => Promise<string | null>; running: boolean };

type Props = {
  localPath: string | null;
  desktop: boolean;
  activePath: string | null;
  files: Set<string>;
  read: (path: string) => Promise<string>;
  saveAll: () => Promise<boolean>;
  breakpoints: Record<string, Breakpoint[]>;
  onBreakpoints: (path: string, list: Breakpoint[]) => void;
  onOpen: (path: string, line?: number) => void;
  onStoppedAt: (at: { path: string; line: number } | null) => void;
  onState: (s: "off" | "running" | "stopped") => void;
  onOutput: (text: string, kind: "stdout" | "stderr" | "info") => void;
  onRunInTerminal: (command: string) => void;
  onEditLaunch: () => void;
  onOpenFolder: () => void;
};

function Var({ v, session, holder, onChanged }: { v: Variable; session: DebugSession; holder: number; onChanged: () => void }) {
  const [open, setOpen] = useState(false);
  const [kids, setKids] = useState<Variable[] | null>(null);
  const [edit, setEdit] = useState<string | null>(null);
  const [bad, setBad] = useState("");
  return (
    <div className="kdbg-var">
      <div className="kdbg-var-row" title={v.type}>
        <button type="button" className="kdbg-twist" aria-expanded={open} aria-label={`Open ${v.name}`} disabled={!v.variablesReference} onClick={() => { setOpen((o) => !o); if (!kids) void session.variables(v.variablesReference).then(setKids).catch(() => setKids([])); }}>
          {v.variablesReference > 0 && <ChevronRight size={12} className={open ? "open" : ""} />}
        </button>
        <span className="kdbg-name">{v.name}</span>
        {edit === null ? <button type="button" className="kdbg-value" disabled={!session.can.supportsSetVariable} title="Click to change" onClick={() => { setBad(""); setEdit(v.value); }}>{v.value}</button> : (
          <input autoFocus className="kdbg-edit" value={edit} aria-label={`New value for ${v.name}`} onChange={(e) => setEdit(e.target.value)} onBlur={() => setEdit(null)}
                 onKeyDown={(e) => { if (e.key === "Escape") setEdit(null); if (e.key === "Enter") void session.setVariable(holder, v.name, edit).then(() => { setEdit(null); onChanged(); }, (err: Error) => { setEdit(null); setBad(err.message); }); }} />
        )}
      </div>
      {bad && <p className="kdbg-bad">{bad}</p>}
      {open && kids && <div className="kdbg-kids">{kids.length ? kids.map((k, i) => <Var key={`${k.name}-${i}`} v={k} session={session} holder={v.variablesReference} onChanged={onChanged} />) : <span className="muted">Empty</span>}</div>}
    </div>
  );
}

function ScopeView({ s, session, onChanged }: { s: Scope; session: DebugSession; onChanged: () => void }) {
  const [open, setOpen] = useState(!s.expensive);
  const [vars, setVars] = useState<Variable[] | null>(null);
  useEffect(() => { if (open) void session.variables(s.variablesReference).then(setVars).catch(() => setVars([])); }, [open, s.variablesReference, session]);
  return (<div><button type="button" className="kdbg-scope" aria-expanded={open} onClick={() => setOpen((o) => !o)}><ChevronRight size={12} className={open ? "open" : ""} />{s.name}</button>
    {open && <div className="kdbg-kids">{vars?.map((v, i) => <Var key={`${v.name}-${i}`} v={v} session={session} holder={s.variablesReference} onChanged={onChanged} />)}</div>}</div>);
}

/** Run and debug: choose what to run, then see where it stopped, its variables and how it got there. */
const DebugView = forwardRef<DebugHandle, Props>(function DebugView(p, ref) {
  const latest = useRef(p);
  latest.current = p;
  const [configs, setConfigs] = useState<LaunchConfig[]>([]);
  const [chosen, setChosen] = useState("");
  const [session, setSession] = useState<DebugSession | null>(null);
  const live = useRef<DebugSession | null>(null);
  const [stop, setStop] = useState<{ reason: string; text?: string; frames: Frame[] } | null>(null);
  const [frame, setFrame] = useState<Frame | null>(null);
  const [scopes, setScopes] = useState<Scope[]>([]);
  const [tick, setTick] = useState(0);
  const [watch, setWatch] = useState<string[]>(() => { try { return JSON.parse(localStorage.getItem("saker_ide_watch") || "[]"); } catch { return []; } });
  const [watched, setWatched] = useState<Record<string, string>>({});
  const [adding, setAdding] = useState("");
  const [exceptions, setExceptions] = useState({ caught: false, uncaught: true });
  const [error, setError] = useState<{ text: string; install?: string } | null>(null);
  const [starting, setStarting] = useState(false);

  useEffect(() => { try { localStorage.setItem("saker_ide_watch", JSON.stringify(watch)); } catch { /* not kept */ } }, [watch]);
  const hasLaunch = p.files.has(".vscode/launch.json") ? ".vscode/launch.json" : p.files.has(".saker/launch.json") ? ".saker/launch.json" : null;
  const loadConfigs = useCallback(async () => {
    if (!hasLaunch) { setConfigs([]); return; }
    try { setConfigs((parseJsonc(await latest.current.read(hasLaunch)).configurations || []).filter((c: LaunchConfig) => c.name)); }
    catch { setConfigs([]); }
  }, [hasLaunch]);
  useEffect(() => { void loadConfigs(); }, [loadConfigs]);

  const rel = useCallback((path?: string) => {
    if (!path || !latest.current.localPath) return null;
    const norm = (x: string) => x.replace(/^\\\\\?\\/, "").replace(/\\/g, "/");
    const root = norm(latest.current.localPath).replace(/\/$/, ""), full = norm(path);
    return full.toLowerCase().startsWith(`${root.toLowerCase()}/`) ? full.slice(root.length + 1) : null;
  }, []);

  const pick = useCallback((f: Frame | null) => {
    setFrame(f);
    if (!f || !live.current) { setScopes([]); return; }
    const path = rel(f.source?.path);
    if (path) { latest.current.onOpen(path, f.line); latest.current.onStoppedAt({ path, line: f.line }); }
    void live.current.scopes(f.id).then(setScopes).catch(() => setScopes([]));
  }, [rel]);

  const clear = () => { setStop(null); setFrame(null); setScopes([]); latest.current.onStoppedAt(null); };

  async function start() {
    const now = latest.current;
    if (live.current) { void live.current.step("continue").catch(() => undefined); return; }
    setError(null);
    const config = configs.find((c) => c.name === chosen) || (now.activePath && configForFile(now.activePath)) || configs[0];
    if (!config) { setError({ text: "Open a JavaScript, TypeScript, Python or Go file to debug it, or add a launch.json." }); return; }
    if (!now.localPath || !now.desktop) return;
    if (!(await now.saveAll())) return;
    setStarting(true);
    try {
      now.onOutput(`${config.name}\n`, "info");
      const s = await DebugSession.start({
        root: now.localPath, breakpoints: () => latest.current.breakpoints, exceptions: () => exceptions, onOutput: (t, k) => latest.current.onOutput(t, k),
        onVerified: (path, lines) => latest.current.onBreakpoints(path, (latest.current.breakpoints[path] || []).map((b) => ({ ...b, verified: lines.find((l) => l.line === b.line)?.verified ?? b.verified }))),
        onStopped: (st) => {
          setStop(st); latest.current.onState("stopped");
          const own = st.frames.find((f) => rel(f.source?.path) && !/node_modules/.test(f.source?.path || "")) || st.frames[0] || null;
          window.setTimeout(() => pick(own), 0);
          setTick((t) => t + 1);
        },
        onRunning: () => { clear(); latest.current.onState("running"); },
        onEnd: () => {
          live.current = null; setSession(null); clear(); latest.current.onState("off"); latest.current.onOutput("Finished.\n", "info");
          for (const [path, list] of Object.entries(latest.current.breakpoints)) latest.current.onBreakpoints(path, list.map(({ verified: _v, ...b }) => b));
        },
      }, config, now.activePath || "");
      live.current = s;
      setSession(s);
      now.onState("running");
    } catch (e) { setError({ text: e instanceof Error ? e.message : String(e), install: e instanceof DebugMissing ? e.install : undefined }); }
    finally { setStarting(false); }
  }

  useImperativeHandle(ref, () => ({
    start: () => void start(), stop: () => live.current?.stop(), step: (c) => void live.current?.step(c).catch(() => undefined),
    restart: () => { live.current?.stop(); window.setTimeout(() => void start(), 800); },
    breakpointsChanged: (path) => live.current?.breakpointsChanged(path), running: !!live.current,
    hover: async (x) => (live.current && frame ? live.current.evaluate(x, frame.id, "hover").then((r) => r.result, () => null) : null),
  }));
  useEffect(() => () => live.current?.stop(), []);

  useEffect(() => {
    if (!session || !frame) return;
    watch.forEach((w) => void session.evaluate(w, frame.id, "watch").then((r) => r.result, () => "not available here").then((v) => setWatched((o) => ({ ...o, [w]: v }))));
  }, [session, frame, watch, tick]);

  if (!p.localPath || !p.desktop) {
    return (
      <div className="ksc-start"><Bug size={22} /><strong>Debug on your computer</strong>
        <p>Breakpoints, variables and stepping work for projects in a folder on this computer: Node.js, Python, Go, C, C++ and Rust.</p>
        <button type="button" className="kbtn kbtn-primary" onClick={p.onOpenFolder}>Open a folder</button>
      </div>
    );
  }
  const all = Object.entries(p.breakpoints).flatMap(([path, list]) => list.map((b) => ({ path, b })));
  const fileConfig = p.activePath ? configForFile(p.activePath) : null;
  return (
    <div className="kdbg">
      <div className="kdbg-start">
        <select aria-label="What to run" value={chosen} onChange={(e) => (e.target.value === "+" ? p.onEditLaunch() : setChosen(e.target.value))}>
          <option value="">{fileConfig ? `This file (${p.activePath!.split("/").pop()})` : configs.length ? configs[0].name : "This file"}</option>
          {configs.map((c) => <option key={c.name} value={c.name}>{c.name}{adapterFor(c) ? "" : " (not supported)"}</option>)}
          <option value="+">{hasLaunch ? "Edit launch.json…" : "Add a launch.json…"}</option>
        </select>
        {!session && <button type="button" className="kbtn kbtn-primary" disabled={starting} onClick={() => void start()}><Play size={13} />{starting ? "Starting…" : "Start"}</button>}
      </div>
      {error && <div className="kdbg-error" role="alert"><p>{error.text}</p>{error.install && <button type="button" className="kbtn kbtn-sm" onClick={() => p.onRunInTerminal(error.install!)}><SquareTerminal size={12} />Install it</button>}</div>}
      {stop && <p className="kdbg-reason">{stop.reason === "exception" ? <><strong>Stopped on an error</strong>{stop.text}</> : stop.reason === "breakpoint" ? "Paused on a breakpoint" : "Paused"}</p>}

      {session && stop && <section><h4>Variables</h4>{scopes.map((s) => <ScopeView key={`${s.name}-${s.variablesReference}-${tick}`} s={s} session={session} onChanged={() => { setTick((t) => t + 1); if (frame) pick(frame); }} />)}</section>}
      <section><h4>Watch</h4>
        {watch.map((w) => <div key={w} className="kdbg-watch"><span className="kdbg-name">{w}</span><span className="kdbg-value">{session && stop ? watched[w] ?? "…" : ""}</span><button type="button" className="kicon" aria-label={`Stop watching ${w}`} onClick={() => setWatch((l) => l.filter((x) => x !== w))}><X size={12} /></button></div>)}
        <form onSubmit={(e) => { e.preventDefault(); const v = adding.trim(); if (v && !watch.includes(v)) setWatch((l) => [...l, v]); setAdding(""); }}><Plus size={12} aria-hidden /><input value={adding} onChange={(e) => setAdding(e.target.value)} placeholder="Add an expression" aria-label="Add an expression to watch" spellCheck={false} /></form>
      </section>
      {stop && <section><h4>Call stack</h4>{stop.frames.map((f) => { const path = rel(f.source?.path); return (
        <button key={f.id} type="button" className={`kdbg-frame ${frame?.id === f.id ? "active" : ""} ${path ? "" : "muted"}`} onClick={() => pick(f)}><span>{f.name}</span><em>{(path || f.source?.name || "").split("/").pop()}:{f.line}</em></button>); })}</section>}
      <section><h4>Breakpoints</h4>
        <label><input type="checkbox" checked={exceptions.uncaught} onChange={(e) => setExceptions((x) => ({ ...x, uncaught: e.target.checked }))} />Stop on uncaught errors</label>
        <label><input type="checkbox" checked={exceptions.caught} onChange={(e) => setExceptions((x) => ({ ...x, caught: e.target.checked }))} />Stop on every error</label>
        {all.map(({ path, b }) => (
          <div key={`${path}:${b.line}`} className="kdbg-bp">
            <input type="checkbox" checked={!b.off} aria-label={`Breakpoint at ${path} line ${b.line}`} onChange={() => p.onBreakpoints(path, p.breakpoints[path].map((x) => (x.line === b.line ? { ...x, off: !x.off } : x)))} />
            <button type="button" onClick={() => p.onOpen(path, b.line)}><span>{path.split("/").pop()}</span><em>{b.condition || b.logMessage || path.split("/").slice(0, -1).join("/")}</em></button><span className="ksc-count">{b.line}</span>
            <button type="button" className="kicon" aria-label="Remove breakpoint" onClick={() => p.onBreakpoints(path, p.breakpoints[path].filter((x) => x.line !== b.line))}><X size={12} /></button>
          </div>
        ))}
        {!all.length && <p className="ksc-none">Click left of a line number to add one. Right-click it for conditions and messages.</p>}
      </section>
      <p className="kdbg-note">Debugs Node.js, Python, Go, C, C++ and Rust with the tools on this computer.</p>
    </div>
  );
});
export default DebugView;

/** The floating controls while something is being debugged. */
export function DebugBar({ state, dbg, keys }: { state: "running" | "stopped"; dbg: DebugHandle; keys: (id: string) => string }) {
  const B = ({ id, label, icon: Icon, go, off }: { id: string; label: string; icon: typeof Play; go: () => void; off?: boolean }) => <button type="button" className="kicon" disabled={off} aria-label={label} title={`${label}${keys(id) ? ` (${keys(id)})` : ""}`} onClick={go}><Icon size={15} /></button>;
  const paused = state === "stopped";
  return (
    <div className="kdbg-bar" role="toolbar" aria-label="Debugging">
      {paused ? <B id="debug" label="Continue" icon={Play} go={() => dbg.step("continue")} /> : <B id="pause" label="Pause" icon={Pause} go={() => dbg.step("pause")} />}
      <B id="step-over" label="Step over" icon={RedoDot} off={!paused} go={() => dbg.step("next")} /><B id="step-into" label="Step into" icon={ArrowDownToDot} off={!paused} go={() => dbg.step("stepIn")} /><B id="step-out" label="Step out" icon={ArrowUpFromDot} off={!paused} go={() => dbg.step("stepOut")} />
      <B id="debug-restart" label="Restart" icon={RotateCw} go={dbg.restart} /><B id="debug-stop" label="Stop" icon={CircleStop} go={dbg.stop} />
    </div>
  );
}
