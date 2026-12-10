import { createContext, useContext, useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronLeft, ChevronRight, Download, ExternalLink, FileText, Globe, ListChecks, Lock, Maximize2, Minimize2, Minus, Monitor,
  MonitorSmartphone,
  SquareTerminal, X,
} from "lucide-react";
import { TaskOverview, type TaskState } from "./PanelOverview";
import { workApi, type AgentEntry } from "./api";
import { BRAND } from "./brand";
import LiveBrowser, { type DriveCommand, type DriveResult } from "./LiveBrowser";

export type PanelTab = "task" | "browser" | "desktop" | "terminal" | "files";
type Tool = Extract<AgentEntry, { type: "tool" }> & { shot?: boolean; code?: string; command?: string; output?: string };
type FileEntry = Extract<AgentEntry, { type: "file" }>;
type ArtifactEntry = Extract<AgentEntry, { type: "artifact" }>;

/** Lets anything in the conversation open the panel at a step (a browser step, a code run, a file). */
export const PanelContext = createContext<{ show: (tab: PanelTab, entry?: string) => void } | null>(null);
export function usePanel() { return useContext(PanelContext); }

export function panelContent(transcript: AgentEntry[]) {
  const tools = transcript.filter((e): e is Tool => e.type === "tool");
  return {
    browser: tools.filter(t => t.tool === "browser" && t.status !== "running"),
    terminal: tools.filter(t => t.tool === "run_python" || t.tool === "run_command"),
    files: transcript.filter((e): e is FileEntry | ArtifactEntry => e.type === "file" || e.type === "artifact"),
  };
}

const WIDTH_KEY = "saker_panel_width";
const shotCache = new Map<string, string>();

function host(url?: string) { try { return url ? new URL(url).hostname.replace(/^www\./, "") : ""; } catch { return url ?? ""; } }

/** Saker's computer: what it sees in the browser, the code it runs, the files it makes. Like Claude's side panel. */
export default function ComputerPanel({ jobId, transcript, working, tab, onTab, focus, onFocus, maximized, onMaximize, onClose, drive,
  state, deciding, onDecide, onMinimize, desktop }: {
  desktop: string | null;
  jobId: string; transcript: AgentEntry[]; working: boolean; drive: (cmd: DriveCommand) => Promise<DriveResult>;
  state: TaskState; deciding: boolean; onDecide: (approve: boolean) => void; onMinimize: () => void;
  tab: PanelTab; onTab: (t: PanelTab) => void;
  focus: string | null; onFocus: (entry: string | null) => void;
  maximized: boolean; onMaximize: (v: boolean) => void; onClose: () => void;
}) {
  const content = useMemo(() => panelContent(transcript), [transcript]);
  const [width, setWidth] = useState(() => {
    const fallback = Math.round(Math.max(420, Math.min(760, window.innerWidth * 0.42)));
    try {
      const saved = Number(localStorage.getItem(WIDTH_KEY));
      return saved >= 360 ? Math.min(saved, window.innerWidth - 420) : fallback;
    } catch { return fallback; }
  });

  // The panel takes room from the conversation (the message bar follows).
  useEffect(() => {
    const root = document.documentElement;
    root.classList.add("sk-panel-open");
    root.classList.toggle("sk-panel-max", maximized);
    root.style.setProperty("--sk-panel-w", `${width}px`);
    return () => { root.classList.remove("sk-panel-open", "sk-panel-max"); root.style.removeProperty("--sk-panel-w"); };
  }, [width, maximized]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || document.querySelector(".fw-dialog")) return;
      if (maximized) onMaximize(false); else onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [maximized, onMaximize, onClose]);

  function drag(e: React.PointerEvent) {
    e.preventDefault();
    const start = e.clientX; const from = width;
    const move = (ev: PointerEvent) => setWidth(Math.max(360, Math.min(window.innerWidth - 420, from + (start - ev.clientX))));
    const up = () => {
      window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up);
      document.body.classList.remove("sk-resizing");
      setWidth(w => { try { localStorage.setItem(WIDTH_KEY, String(w)); } catch { /* not kept */ } return w; });
    };
    document.body.classList.add("sk-resizing");
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
  }

  const tabs: { id: PanelTab; label: string; icon: typeof Globe; count: number }[] = [
    { id: "task", label: "Task", icon: ListChecks, count: 1 },
    { id: "browser", label: "Browser", icon: Globe, count: Math.max(1, content.browser.length) },
    ...(desktop ? [{ id: "desktop" as PanelTab, label: "Desktop", icon: MonitorSmartphone, count: 1 }] : []),
    { id: "terminal", label: "Terminal", icon: SquareTerminal, count: content.terminal.length },
    { id: "files", label: "Files", icon: FileText, count: content.files.length },
  ];

  return (
    <aside className="sk-panel" data-max={maximized || undefined} aria-label={`${BRAND.ai}'s computer`}>
      {!maximized && <div className="sk-panel-grip" role="separator" aria-orientation="vertical" aria-label="Resize the panel"
                          tabIndex={0} onPointerDown={drag}
                          onKeyDown={e => { if (e.key === "ArrowLeft") setWidth(w => Math.min(window.innerWidth - 420, w + 40)); if (e.key === "ArrowRight") setWidth(w => Math.max(360, w - 40)); }} />}
      <header className="sk-panel-head">
        <span className="sk-panel-title"><Monitor size={15} aria-hidden />{BRAND.ai}'s computer{working && <span className="sk-panel-live"><i />Live</span>}</span>
        <button type="button" className="sk-icon-btn" onClick={onMinimize} aria-label="Make it small" title="Make it small"><Minus size={15} /></button>
        <button type="button" className="sk-icon-btn sk-panel-max" onClick={() => onMaximize(!maximized)}
                aria-label={maximized ? "Exit full screen" : "Full screen"} title={maximized ? "Exit full screen" : "Full screen"}>
          {maximized ? <Minimize2 size={15} /> : <Maximize2 size={15} />}
        </button>
        <button type="button" className="sk-icon-btn" onClick={onClose} aria-label="Close the panel" title="Close (Esc)"><X size={16} /></button>
      </header>
      <div className="sk-panel-tabs" role="tablist" aria-label="What to show">
        {tabs.map(t => (
          <button key={t.id} type="button" role="tab" aria-selected={tab === t.id} onClick={() => onTab(t.id)} disabled={!t.count && tab !== t.id}>
            <t.icon size={14} aria-hidden />{t.label}{t.count > 0 && <small>{t.count}</small>}
          </button>
        ))}
      </div>
      <div className="sk-panel-body">
        {tab === "task" && <TaskOverview transcript={transcript} state={state} deciding={deciding} onDecide={onDecide}
                                         onShow={(t, entry) => { onTab(t); if (entry) onFocus(entry); }} />}
        {tab === "browser" && <BrowserTab jobId={jobId} steps={content.browser} working={working} focus={focus} onFocus={onFocus} drive={drive} />}
        {tab === "desktop" && desktop && <DesktopTab url={desktop} working={working} />}
        {tab === "terminal" && <TerminalTab runs={content.terminal} focus={focus} />}
        {tab === "files" && <FilesTab files={content.files} />}
      </div>
    </aside>
  );
}

function useShot(jobId: string, step: Tool | undefined, latest: boolean, stamp: string) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    if (!step) { setSrc(null); return; }
    let gone = false;
    const key = `${jobId}:${step.id}`;
    const cached = shotCache.get(key);
    if (cached) { setSrc(cached); return; }
    const load = step.shot ? workApi.browserStepShot(jobId, step.id) : latest ? workApi.browserShot(jobId) : Promise.reject(new Error("none"));
    load.then(url => { if (step.shot) shotCache.set(key, url); if (!gone) setSrc(url); }).catch(() => { if (!gone) setSrc(null); });
    return () => { gone = true; };
  }, [jobId, step, latest, stamp]);
  return src;
}

function BrowserTab({ jobId, steps, working, focus, onFocus, drive }: {
  jobId: string; steps: Tool[]; working: boolean; focus: string | null; onFocus: (e: string | null) => void;
  drive: (cmd: DriveCommand) => Promise<DriveResult>;
}) {
  // Live: the browser itself, yours to use (and Saker's while it works). Steps: what Saker did, page by page.
  const [mode, setMode] = useState<"live" | "steps">(() => (focus || (!working && steps.length) ? "steps" : "live"));
  useEffect(() => { if (focus) setMode("steps"); }, [focus]);
  return (
    <div className="sk-pbrowser-wrap">
      <div className="sk-seg" role="radiogroup" aria-label="Browser view">
        <button type="button" role="radio" aria-checked={mode === "live"} onClick={() => { setMode("live"); onFocus(null); }}>Live</button>
        <button type="button" role="radio" aria-checked={mode === "steps"} onClick={() => setMode("steps")} disabled={!steps.length}>
          Steps{steps.length ? ` (${steps.length})` : ""}
        </button>
      </div>
      {mode === "live"
        ? <LiveBrowser drive={drive} stream={`/work/jobs/${jobId}/browser/live`} poll={working} autoFocus={!working}
                       hint={working ? `${BRAND.ai} is using this browser. You can watch, or click to help.` : undefined} />
        : <StepsView jobId={jobId} steps={steps} working={working} focus={focus} onFocus={onFocus} />}
    </div>
  );
}

function StepsView({ jobId, steps, working, focus, onFocus }: {
  jobId: string; steps: Tool[]; working: boolean; focus: string | null; onFocus: (e: string | null) => void;
}) {
  const at = focus ? Math.max(0, steps.findIndex(s => s.id === focus)) : steps.length - 1;
  const step = steps[at];
  const following = !focus || at === steps.length - 1;
  const src = useShot(jobId, step, at === steps.length - 1, `${steps.length}`);
  const strip = useRef<HTMLDivElement>(null);
  useEffect(() => { strip.current?.querySelector<HTMLElement>("[aria-current='true']")?.scrollIntoView({ block: "nearest", inline: "center" }); }, [at]);
  if (!step) return <p className="sk-panel-empty"><Globe size={18} aria-hidden />When {BRAND.ai} opens a website, each step shows up here.</p>;
  const go = (i: number) => onFocus(i >= steps.length - 1 ? null : steps[Math.max(0, i)].id);
  return (
    <div className="sk-pbrowser">
      <div className="sk-pbrowser-bar">
        <button type="button" className="sk-icon-btn" disabled={at <= 0} onClick={() => go(at - 1)} aria-label="Previous step"><ChevronLeft size={16} /></button>
        <button type="button" className="sk-icon-btn" disabled={following} onClick={() => go(at + 1)} aria-label="Next step"><ChevronRight size={16} /></button>
        <span className="sk-pbrowser-url" title={step.url}><Lock size={11} aria-hidden />{step.url ? step.url.replace(/^https?:\/\//, "") : host(step.summary)}</span>
        {step.url && <a className="sk-icon-btn" href={step.url} target="_blank" rel="noopener noreferrer" aria-label="Open this page in a new tab" title="Open in a new tab"><ExternalLink size={14} /></a>}
      </div>
      <div className="sk-pbrowser-view">
        {src ? <img src={src} alt={`${BRAND.ai}'s browser on ${host(step.url) || "the page"}`} />
          : step.shot || at === steps.length - 1 ? <div className="sk-pbrowser-blank" />
          : <p className="sk-panel-empty">No picture was kept for this step.</p>}
        {working && following && <span className="sk-pbrowser-live"><i />{BRAND.ai} is using this page</span>}
      </div>
      <footer className="sk-pbrowser-foot">
        <span>Step {at + 1} of {steps.length}{step.summary ? ` · ${step.summary}` : ""}</span>
        {!following && <button type="button" className="sk-link" onClick={() => onFocus(null)}>Back to latest</button>}
      </footer>
      {steps.length > 1 && (
        <div className="sk-pbrowser-strip" ref={strip}>
          {steps.map((s, i) => (
            <Thumb key={s.id} jobId={jobId} step={s} current={i === at} index={i} onClick={() => go(i)} />
          ))}
        </div>
      )}
    </div>
  );
}

function Thumb({ jobId, step, current, index, onClick }: { jobId: string; step: Tool; current: boolean; index: number; onClick: () => void }) {
  const src = useShot(jobId, step, false, "");
  return (
    <button type="button" className="sk-pthumb" aria-current={current} onClick={onClick} aria-label={`Step ${index + 1}: ${step.summary ?? ""}`}>
      {src ? <img src={src} alt="" /> : <span>{index + 1}</span>}
    </button>
  );
}

function TerminalTab({ runs, focus }: { runs: Tool[]; focus: string | null }) {
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const target = focus ? document.getElementById(`run-${focus}`) : end.current;
    target?.scrollIntoView({ block: focus ? "start" : "end" });
  }, [runs.length, focus]);
  if (!runs.length) return <p className="sk-panel-empty"><SquareTerminal size={18} aria-hidden />Commands and code {BRAND.ai} runs on its cloud computer show up here, with what it printed.</p>;
  return (
    <div className="sk-pterm" role="log" aria-label="Terminal">
      {runs.map(r => (
        <section key={r.id} id={`run-${r.id}`} className="sk-pterm-run" data-status={r.status}>
          <p className="sk-pterm-cmd"><span aria-hidden>$</span> {r.tool === "run_command" ? (r.command || r.summary) : "python3"} {r.status === "running" ? <i>running…</i> : null}</p>
          {r.code && <details open={runs.length <= 2}><summary>Code ({r.code.split("\n").length} lines)</summary><pre>{r.code}</pre></details>}
          {(r.output || r.detail) && <pre className="sk-pterm-out">{r.output || r.detail}</pre>}
        </section>
      ))}
      <div ref={end} />
    </div>
  );
}

function FilesTab({ files }: { files: (FileEntry | ArtifactEntry)[] }) {
  if (!files.length) return <p className="sk-panel-empty"><FileText size={18} aria-hidden />Files and documents {BRAND.ai} makes in this task show up here.</p>;
  return (
    <ul className="sk-pfiles">
      {files.map(f => (
        <li key={f.id}>
          <FileText size={16} aria-hidden />
          <span><strong>{f.title}</strong><small>{f.type === "artifact" ? "Document in Artifacts" : f.kind}</small></span>
          {f.type === "file"
            ? <button type="button" className="sk-icon-btn" aria-label={`Download ${f.title}`} onClick={() => void workApi.downloadFile(f.url, f.title)}><Download size={15} /></button>
            : <a className="sk-icon-btn" href="#/artifacts" aria-label={`Open ${f.title}`}><ChevronRight size={15} /></a>}
        </li>
      ))}
    </ul>
  );
}

/** Saker's own desktop, live. You can watch it work, and click in to take over at any time. */
function DesktopTab({ url, working }: { url: string; working: boolean }) {
  const [loaded, setLoaded] = useState(false);
  return (
    <div className="sk-desktop">
      <div className="sk-desktop-bar">
        <span>{working ? `${BRAND.ai} is using its computer. Click in to take over.` : `${BRAND.ai}'s computer. Click in to use it.`}</span>
        <a className="fw-btn fw-btn-quiet fw-btn-small" href={url} target="_blank" rel="noreferrer noopener"><ExternalLink size={13} aria-hidden />New window</a>
      </div>
      {!loaded && <p className="sk-desktop-wait">Connecting to the desktop…</p>}
      <iframe title={`${BRAND.ai}'s desktop`} src={url} onLoad={() => setLoaded(true)} allow="clipboard-read; clipboard-write"
              sandbox="allow-scripts allow-same-origin allow-forms allow-pointer-lock" referrerPolicy="no-referrer" />
    </div>
  );
}
