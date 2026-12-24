import { useEffect, useRef, useState } from "react";
import {
  ArrowUp, AudioLines, CalendarClock, Camera, Check, ChevronDown, ChevronRight, FileCode, FileSpreadsheet, FileText, FolderOpen, Hand, Image as ImageIcon, Loader2, Mic, Paperclip, Plug, Plus, SlidersHorizontal, Square, X, Zap,
  Blocks, Brain, Film, Layers, Music, PenLine, Presentation, Sparkles, Telescope,
} from "lucide-react";
import UsageDial from "./UsageDial";
import { workApi, type FileEntry, type GoogleStatus, type ModelCatalog, type Project, type Usage, type WorkMode } from "./api";
import { useDictation } from "./useDictation";
import { ACCEPT, canAttach, cantAttachReason, fileLook } from "./fileTypes";
import { voice, voiceSupported, useVoiceListener } from "./voice";
import { takeAttach, takeSharedFiles } from "../lib/arrival";
import ModelMenu, { type MenuModel } from "../components/ModelMenu";

export type Attachment = { key: string; name: string; kind: "photo" | "video" | "audio" | "file" | "project"; docId?: string; state: "uploading" | "ready" | "error"; error?: string; progress?: number; thumb?: string };

const MAX_BYTES = 20 * 1024 * 1024;
const MAX_MEDIA_BYTES = 500 * 1024 * 1024; // videos and audio
const isMedia = (f: File) => f.type.startsWith("video/") || f.type.startsWith("audio/") || /\.(mp4|mov|m4v|webm|mkv|mp3|wav|m4a|gif)$/i.test(f.name);

// The Saker message bar: one "+" for everything you can hand Saker, voice input,
// the usage dial, and send. Saker Code uses the same layout.
export type Style = "normal" | "concise" | "explanatory" | "formal";
export type SendExtras = { style: Style; research: boolean };
const STYLES: { id: Style; label: string; hint: string }[] = [
  { id: "normal", label: "Normal", hint: "Default answers" },
  { id: "concise", label: "Concise", hint: "Shorter, more direct" },
  { id: "explanatory", label: "Explanatory", hint: "Teaches as it goes" },
  { id: "formal", label: "Formal", hint: "Clear and professional" },
];

const MAIN_PROVIDERS = new Set(["auto", "anthropic", "openai"]);

export default function Composer({ project, value, onChange, onSubmit, busy, submitLabel, usage, plan, inputRef, mode, onMode, placeholder, running, onStop, locked, restore }: {
  project: Project; value: string; onChange: (v: string) => void; mode?: WorkMode; onMode?: (m: WorkMode) => void; placeholder?: string;
  /** While Saker works, the send button becomes Stop. */ running?: boolean; onStop?: () => void;
  /** Typing is paused (e.g. waiting on an approval above). */ locked?: boolean;
  /** Resolve false when the message didn't go: its files and Research come back into the bar. */
  onSubmit: (attachments: Attachment[], model: string, extras: SendExtras) => void | Promise<boolean | void>; busy: boolean; submitLabel: string;
  /** Files handed back to the bar (a queued message that couldn't be sent, or one taken back to edit). */
  restore?: { id: number; attachments: Attachment[]; research?: boolean } | null;
  usage: Usage | null; plan: string | null; inputRef: React.RefObject<HTMLTextAreaElement>;
}) {
  const [attachments, setAttachments] = useState<Attachment[]>([]);
  const [menu, setMenu] = useState<null | "main" | "files" | "model" | "mode" | "style">(null);
  // Like Claude: a response style that sticks, and Research switched on for the next message.
  const [style, setStyle] = useState<Style>(() => (stored("saker_style", "normal") as Style));
  const [research, setResearch] = useState(false);
  useEffect(() => { try { localStorage.setItem("saker_style", style); } catch { /* storage unavailable */ } }, [style]);
  const [catalog, setCatalog] = useState<ModelCatalog | null>(null);
  // Auto by default: Saker picks the right model for each message (a new key, so everyone moves to Auto once).
  const [model, setModel] = useState(() => stored("saker_model_v2", "auto"));
  const [effort, setEffort] = useState(() => stored("saker_effort", "medium"));
  useEffect(() => { workApi.models().then(setCatalog).catch(() => setCatalog(null)); }, []);
  useEffect(() => { try { localStorage.setItem("saker_model_v2", model); localStorage.setItem("saker_effort", effort); } catch { /* storage unavailable */ } }, [model, effort]);
  const models = catalog?.models ?? [];
  const efforts = catalog?.efforts ?? [];
  // If the saved model isn't offered on this server, fall back to the first one that is.
  const current = models.find(m => m.id === model && m.available) || models.find(m => m.available)
    || { id: model, label: "Claude Sonnet 5.6", description: "", provider: "anthropic", provider_name: "Anthropic", available: true, reason: null };
  const currentEffort = efforts.find(e => e.id === effort) || { id: "medium", label: "Medium", description: "" };
  // Like Claude: name and one line on what the model is for, plus how fast it uses the limits.
  const menuModels: MenuModel[] = models.map(m => ({
    id: m.id,
    label: m.label,
    short: m.label.replace(/^Claude\s+/i, ""),
    description: m.usage != null && m.usage >= 1.5 ? `${m.description} · uses your limits ${m.usage}× faster`
      : m.usage != null && m.usage <= 0.5 ? `${m.description} · stretches your limits` : m.description,
    available: m.available,
    reason: m.reason,
    more: !MAIN_PROVIDERS.has(m.provider),
    // Claude Fable and GPT Astra are on Max and above: shown, locked, on other plans.
    tag: m.plan_locked ? (m.plan_needed === "pro" ? "Pro" : "Max") : undefined,
    brand: m.provider,
  }));
  const [projectFiles, setProjectFiles] = useState<FileEntry[] | null>(null);
  const [google, setGoogle] = useState<GoogleStatus | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const photoPicker = useRef<HTMLInputElement>(null);
  // From the Android widget's camera button: offer a photo in one tap (a page can't open the camera by itself).
  const [arrivedWith] = useState(() => takeAttach());
  const [photoPrompt, setPhotoPrompt] = useState(() => arrivedWith === "photo");
  const root = useRef<HTMLDivElement>(null);
  const dictation = useDictation(text => onChange(value ? `${value.trimEnd()} ${text}` : text));

  useEffect(() => {
    if (!menu) return;
    const close = (e: MouseEvent) => { if (!root.current?.contains(e.target as Node)) setMenu(null); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setMenu(null); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [menu]);

  useEffect(() => {
    if (menu === "main" && google === null) workApi.google().then(setGoogle).catch(() => undefined);
    if (menu === "files" && projectFiles === null) {
      workApi.files(project.id).then(list => setProjectFiles(list.filter(f => f.type === "file"))).catch(() => setProjectFiles([]));
    }
  }, [menu, google, projectFiles, project.id]);

  const [dragging, setDragging] = useState(false);
  // Photos or files shared to Saker from another app go straight into the message box.
  useEffect(() => {
    if (arrivedWith !== "shared") return;
    void takeSharedFiles().then(files => { if (files.length) void upload(files); });
  }, [arrivedWith]); // eslint-disable-line react-hooks/exhaustive-deps

  async function upload(list: FileList | File[] | null) {
    setMenu(null);
    for (const file of Array.from(list ?? [])) {
      const key = `${file.name}-${file.size}-${Date.now()}`;
      const kind = file.type.startsWith("video/") || /\.(mp4|mov|m4v|webm|mkv)$/i.test(file.name) ? "video"
        : file.type.startsWith("audio/") || /\.(mp3|wav|m4a)$/i.test(file.name) ? "audio"
        : file.type.startsWith("image/") ? "photo" : "file";
      if (!canAttach(file.name)) {  // say so at once, instead of after an upload the server would refuse
        setAttachments(a => [...a, { key, name: file.name, kind, state: "error", error: cantAttachReason(file.name) }]);
        continue;
      }
      const cap = isMedia(file) ? MAX_MEDIA_BYTES : MAX_BYTES;
      if (file.size > cap) {
        setAttachments(a => [...a, { key, name: file.name, kind, state: "error", error: `Larger than ${cap / (1024 * 1024)} MB` }]);
        continue;
      }
      const thumb = kind === "photo" || kind === "video" ? URL.createObjectURL(file) : undefined;
      setAttachments(a => [...a, { key, name: file.name, kind, state: "uploading", progress: 0, thumb }]);
      try {
        const doc = await workApi.upload(project.id, file, p => setAttachments(a => a.map(x => x.key === key ? { ...x, progress: p } : x)));
        setAttachments(a => a.map(x => x.key !== key ? x : doc.status === "failed"
          ? { ...x, state: "error", error: doc.error || "Saker couldn't read this file" }
          : { ...x, state: "ready", docId: doc.id }));
      } catch (e) {
        setAttachments(a => a.map(x => x.key === key ? { ...x, state: "error", error: e instanceof Error ? e.message : "Upload failed" } : x));
      }
    }
  }

  function useProjectFile(path: string) {
    setMenu(null);
    if (!attachments.some(a => a.kind === "project" && a.name === path)) {
      setAttachments(a => [...a, { key: `p-${path}`, name: path, kind: "project", state: "ready" }]);
    }
    inputRef.current?.focus();
  }

  const uploading = attachments.some(a => a.state === "uploading");
  // While Saker works you can still send: the message waits and goes as soon as the answer is done.
  const canSend = !!value.trim() && !busy && !uploading && !locked;
  const send = () => {
    if (!canSend) return;
    const sent = attachments.filter(a => a.state === "ready");
    const wasResearch = research;
    const result = onSubmit(sent, `${current.id}:${currentEffort.id}`, { style, research });
    setAttachments([]);
    setResearch(false);
    // It didn't go: nothing you added is lost.
    if (result && typeof result.then === "function") {
      void result.then(ok => { if (ok === false) { putBack(sent); if (wasResearch) setResearch(true); } }, () => putBack(sent));
    }
  };
  const putBack = (items: Attachment[]) => {
    if (items.length) setAttachments(list => [...items.filter(a => !list.some(x => x.key === a.key)), ...list]);
  };
  const restored = useRef<number | null>(null);
  useEffect(() => {
    if (!restore || restored.current === restore.id) return;
    restored.current = restore.id;
    putBack(restore.attachments);
    if (restore.research) setResearch(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [restore]);
  const googleOn = google?.connected;

  // Voice mode: what you say goes into the box and is sent when you pause.
  const voiceSend = useRef(false);
  const talk = useVoiceListener(said => { voiceSend.current = true; onChange(said); });
  useEffect(() => {
    if (voiceSend.current && value.trim()) { voiceSend.current = false; send(); }
  }, [value]); // eslint-disable-line react-hooks/exhaustive-deps
  const canTalk = voiceSupported() && !locked;

  return (
    <div className="sk-composer-wrap" ref={root}>
    {talk.phase !== "off" && (
      <div className="sk-voice" role="status" aria-live="polite" data-phase={talk.phase}>
        <button type="button" className="sk-voice-orb" aria-label={talk.phase === "speaking" ? "Stop talking and listen" : "Voice mode"}
                onClick={() => talk.phase === "speaking" ? voice.interrupt() : undefined}>
          <span /><span /><span />
        </button>
        <div className="sk-voice-text">
          <strong>{talk.phase === "listening" ? "Listening…" : talk.phase === "thinking" ? "Working on it…" : "Speaking · tap to interrupt"}</strong>
          {talk.heard && <span>{talk.heard}</span>}
        </div>
        <button type="button" className="sk-btn-quiet sk-voice-end" onClick={() => voice.stop()}>End</button>
      </div>
    )}
    <div className="sk-composer" data-dragging={dragging || undefined}
         onDragOver={e => { if (!locked && e.dataTransfer.types.includes("Files")) { e.preventDefault(); setDragging(true); } }}
         onDragLeave={e => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setDragging(false); }}
         onDrop={e => { if (locked || !e.dataTransfer.files.length) return; e.preventDefault(); setDragging(false); void upload(e.dataTransfer.files); }}>
      {dragging && <div className="sk-drop-hint" aria-hidden>Drop to attach</div>}
      {attachments.length > 0 && (
        <ul className="sk-attachments" aria-label="Attached">
          {attachments.map(a => (
            <li key={a.key} data-state={a.state} title={a.error || a.name}>
              {a.thumb && a.kind === "photo" ? <img className="sk-att-thumb" src={a.thumb} alt="" />
                : a.thumb && a.kind === "video" ? <video className="sk-att-thumb" src={a.thumb} muted preload="metadata" />
                : (
                <span className="sk-att-icon" aria-hidden>
                  {a.state === "uploading" ? <Loader2 size={14} className="sk-spin" /> : a.kind === "photo" ? <ImageIcon size={14} />
                    : a.kind === "video" ? <Film size={14} /> : a.kind === "audio" ? <Music size={14} /> : a.kind === "project" ? <FolderOpen size={14} /> : <FileIcon name={a.name} />}
                </span>
              )}
              <span className="sk-att-name">{a.name}{a.state === "uploading" && typeof a.progress === "number" && a.progress < 1
                ? <small> · {Math.round(a.progress * 100)}%</small> : null}</span>
              {a.state === "error" && <span className="sk-att-error">{a.error}</span>}
              <button type="button" aria-label={`Remove ${a.name}`} onClick={() => setAttachments(list => list.filter(x => x.key !== a.key))}><X size={12} /></button>
            </li>
          ))}
        </ul>
      )}
      <label htmlFor="fw-goal" className="fw-sr">Describe the task</label>
      <textarea id="fw-goal" ref={inputRef} value={value} rows={2} maxLength={20000}
                placeholder={dictation.listening ? "Listening…" : placeholder ?? "What should Saker do?"}
                onChange={e => onChange(e.target.value)}
                onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }}
                onPaste={e => { if (e.clipboardData.files.length) { e.preventDefault(); void upload(e.clipboardData.files); } }} />
      {(research || style !== "normal" || photoPrompt) && (
        <div className="sk-chips-row">
          {photoPrompt && <button type="button" className="sk-chip sk-chip-accent" onClick={() => { setPhotoPrompt(false); photoPicker.current?.click(); }}><Camera size={13} />Take or choose a photo</button>}
          {research && <button type="button" className="sk-chip" onClick={() => setResearch(false)} title="Turn off Research"><Telescope size={13} />Research<X size={12} /></button>}
          {style !== "normal" && <button type="button" className="sk-chip" onClick={() => setStyle("normal")} title="Back to the normal style"><PenLine size={13} />{STYLES.find(x => x.id === style)?.label}<X size={12} /></button>}
        </div>
      )}
      <div className="sk-bar">
        <div className="sk-bar-left">
          <div className="sk-menu-anchor">
            <button type="button" className="sk-icon-btn sk-plus" aria-label="Add files, photos and more" aria-haspopup="menu"
                    aria-expanded={menu !== null} onClick={() => setMenu(m => m ? null : "main")}><Plus size={18} /></button>
            {menu === "main" && (
              <div className="sk-menu" role="menu">
                <button role="menuitem" onClick={() => picker.current?.click()}><Paperclip size={15} /><span>Add files or photos</span></button>
                <button role="menuitem" onClick={() => setMenu("files")}><FolderOpen size={15} /><span>From your Files</span><ChevronRight size={14} className="sk-trail" /></button>
                <hr />
                <button role="menuitemcheckbox" aria-checked={research} onClick={() => { setResearch(r => !r); setMenu(null); }}>
                  <Telescope size={15} /><span>Research</span>
                  <i className="sk-state" data-on={research || undefined} aria-hidden />
                </button>
                <button role="menuitem" onClick={() => setMenu("style")}>
                  <PenLine size={15} /><span>Use style</span><ChevronRight size={14} className="sk-trail" />
                </button>
                <hr />
                <a role="menuitem" href="#/customize" onClick={() => setMenu(null)}>
                  <Plug size={15} /><span>Connectors and skills</span>
                  <i className="sk-state" data-on={googleOn || undefined} aria-hidden />
                </a>
              </div>
            )}
            {menu === "style" && (
              <div className="sk-menu" role="menu" aria-label="Response style">
                <button role="menuitem" className="sk-menu-back" onClick={() => setMenu("main")}><ChevronRight size={14} className="sk-flip" /><span>Use style</span></button>
                {STYLES.map(x => (
                  <button key={x.id} role="menuitemradio" aria-checked={style === x.id} onClick={() => { setStyle(x.id); setMenu(null); }}>
                    <span>{x.label}<small>{x.hint}</small></span>{style === x.id && <Check size={14} className="sk-trail sk-model-on" />}
                  </button>
                ))}
              </div>
            )}
            {menu === "files" && (
              <div className="sk-menu" role="menu" aria-label="Your Files">
                <button role="menuitem" className="sk-menu-back" onClick={() => setMenu("main")}><ChevronRight size={14} className="sk-flip" /><span>Your Files</span></button>
                {projectFiles === null ? <p className="sk-menu-empty">Loading…</p>
                  : projectFiles.length === 0 ? <p className="sk-menu-empty">No files yet. Add some in Files.</p>
                  : projectFiles.slice(0, 12).map(f => (
                    <button key={f.path} role="menuitem" onClick={() => useProjectFile(f.path)}><FileText size={15} /><span>{f.path}</span></button>
                  ))}
              </div>
            )}
          </div>
          <input ref={picker} type="file" multiple hidden accept={ACCEPT} onChange={e => { void upload(e.target.files); e.target.value = ""; }} />
          <input ref={photoPicker} type="file" multiple hidden accept="image/png,image/jpeg,image/webp,image/gif,video/*" onChange={e => { void upload(e.target.files); e.target.value = ""; }} />
        </div>
        <div className="sk-bar-right">
          {dictation.supported && (
            <button type="button" className="sk-icon-btn sk-mic" data-on={dictation.listening || undefined}
                    aria-label={dictation.listening ? "Stop voice input" : "Voice input"} aria-pressed={dictation.listening}
                    onClick={dictation.toggle}>
              {dictation.listening ? <Square size={13} /> : <Mic size={17} />}
            </button>
          )}
          {canTalk && !value.trim() && !running && (
            <button type="button" className="sk-icon-btn sk-voice-btn" data-on={talk.phase !== "off" || undefined}
                    aria-label={talk.phase === "off" ? "Voice mode" : "End voice mode"} title="Voice mode: talk hands-free"
                    aria-pressed={talk.phase !== "off"} onClick={() => talk.phase === "off" ? voice.start() : voice.stop()}>
              <AudioLines size={17} />
            </button>
          )}
          {running && onStop && !value.trim() ? (
            <button type="button" className="sk-send sk-stop" aria-label="Stop" title="Stop Saker" onClick={onStop}>
              <Square size={13} fill="currentColor" />
            </button>
          ) : (
            <button type="button" className="sk-send" aria-label={busy ? "Sending…" : submitLabel} title={`${submitLabel} (Enter)`}
                    disabled={!canSend || locked} onClick={send}>
              {busy ? <Loader2 size={17} className="sk-spin" /> : <ArrowUp size={18} />}
            </button>
          )}
        </div>
      </div>
    </div>
    <div className="sk-below">
      <div className="sk-below-left"><UsageDial usage={usage} plan={plan} /></div>
      <div className="sk-below-right">
        <ModelMenu models={menuModels} value={current.id} onChange={setModel}
                   efforts={efforts} effort={currentEffort.id} onEffort={setEffort} />
          {onMode && (
          <div className="sk-menu-anchor">
            <button type="button" className="sk-mode" aria-haspopup="menu" aria-expanded={menu === "mode"}
                    aria-label={mode === "together" ? "Ask first" : "On its own"}
                    title={mode === "together" ? "Saker asks before each change" : "Saker works on its own and asks only before sending or changing things"}
                    onClick={() => setMenu(m => m === "mode" ? null : "mode")}>
              {mode === "together" ? <Hand size={14} /> : <Zap size={14} />}<span>{mode === "together" ? "Ask first" : "On its own"}</span><ChevronDown size={13} />
            </button>
            {menu === "mode" && (
              <div className="sk-menu sk-menu-right" role="menu" aria-label="How Saker works">
                <button role="menuitemradio" aria-checked={mode !== "together"} onClick={() => { onMode("autonomous"); setMenu(null); }}>
                  <Zap size={15} /><span>On its own<small>Works by itself. Asks before sending email or changing your apps.</small></span>
                  {mode !== "together" && <Check size={14} className="sk-trail sk-model-on" />}
                </button>
                <button role="menuitemradio" aria-checked={mode === "together"} onClick={() => { onMode("together"); setMenu(null); }}>
                  <Hand size={15} /><span>Ask first<small>Checks with you before every change.</small></span>
                  {mode === "together" && <Check size={14} className="sk-trail sk-model-on" />}
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
    </div>
  );
}

function stored(key: string, fallback: string) {
  try { return localStorage.getItem(key) || fallback; } catch { return fallback; }
}

function FileIcon({ name }: { name: string }) {
  const look = fileLook(name);
  return look === "sheet" ? <FileSpreadsheet size={14} /> : look === "slides" ? <Presentation size={14} />
    : look === "code" ? <FileCode size={14} /> : <FileText size={14} />;
}
