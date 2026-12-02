import { useEffect, useRef, useState } from "react";
import {
  ArrowUp, CalendarClock, Check, ChevronDown, ChevronRight, FileText, FolderOpen, Image as ImageIcon, Loader2, Mic, Paperclip, Plug, Plus, SlidersHorizontal, Square, X,
} from "lucide-react";
import UsageDial from "./UsageDial";
import { workApi, type FileEntry, type GoogleStatus, type ModelChoice, type Project, type Usage } from "./api";
import { useDictation } from "./useDictation";

export type Attachment = { key: string; name: string; kind: "photo" | "file" | "project"; docId?: string; state: "uploading" | "ready" | "error"; error?: string };

const ACCEPT = ".pdf,.docx,.txt,.md,.csv,.png,.jpg,.jpeg,.webp";
const MAX_BYTES = 20 * 1024 * 1024;

// The Saker message bar: one "+" for everything you can hand Saker, voice input,
// the usage dial, and send. Saker Code uses the same layout.
export default function Composer({ project, value, onChange, onSubmit, busy, submitLabel, usage, plan, inputRef }: {
  project: Project; value: string; onChange: (v: string) => void;
  onSubmit: (attachments: Attachment[], model: string) => void; busy: boolean; submitLabel: string;
  usage: Usage | null; plan: string | null; inputRef: React.RefObject<HTMLTextAreaElement>;
}) {
  const [attachments, setAttachments] = useState<Attachment[]>([]);
  const [menu, setMenu] = useState<null | "main" | "files" | "model">(null);
  const [models, setModels] = useState<ModelChoice[]>([]);
  const [model, setModel] = useState(() => { try { return localStorage.getItem("saker_work_model") || "auto"; } catch { return "auto"; } });
  useEffect(() => { workApi.models().then(r => setModels(r.choices)).catch(() => setModels([])); }, []);
  useEffect(() => { try { localStorage.setItem("saker_work_model", model); } catch { /* storage unavailable */ } }, [model]);
  const current = models.find(m => m.id === model) || { id: "auto", label: "Auto" };
  const [projectFiles, setProjectFiles] = useState<FileEntry[] | null>(null);
  const [google, setGoogle] = useState<GoogleStatus | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const photoPicker = useRef<HTMLInputElement>(null);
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

  async function upload(list: FileList | null) {
    setMenu(null);
    for (const file of Array.from(list ?? [])) {
      const key = `${file.name}-${file.size}-${Date.now()}`;
      const kind = file.type.startsWith("image/") ? "photo" : "file";
      if (file.size > MAX_BYTES) {
        setAttachments(a => [...a, { key, name: file.name, kind, state: "error", error: "Larger than 20 MB" }]);
        continue;
      }
      setAttachments(a => [...a, { key, name: file.name, kind, state: "uploading" }]);
      try {
        const doc = await workApi.upload(project.id, file);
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
  const canSend = !!value.trim() && !busy && !uploading;
  const send = () => {
    if (!canSend) return;
    onSubmit(attachments.filter(a => a.state === "ready"), model);
  };
  const googleOn = google?.connected;

  return (
    <div className="sk-composer-wrap">
    <div className="sk-composer" ref={root}>
      {attachments.length > 0 && (
        <ul className="sk-attachments" aria-label="Attached">
          {attachments.map(a => (
            <li key={a.key} data-state={a.state} title={a.error || a.name}>
              <span className="sk-att-icon" aria-hidden>
                {a.state === "uploading" ? <Loader2 size={14} className="sk-spin" /> : a.kind === "photo" ? <ImageIcon size={14} /> : a.kind === "project" ? <FolderOpen size={14} /> : <FileText size={14} />}
              </span>
              <span className="sk-att-name">{a.name}</span>
              {a.state === "error" && <span className="sk-att-error">{a.error}</span>}
              <button type="button" aria-label={`Remove ${a.name}`} onClick={() => setAttachments(list => list.filter(x => x.key !== a.key))}><X size={12} /></button>
            </li>
          ))}
        </ul>
      )}
      <label htmlFor="fw-goal" className="fw-sr">Describe the task</label>
      <textarea id="fw-goal" ref={inputRef} value={value} rows={2} maxLength={20000}
                placeholder={dictation.listening ? "Listening…" : "Describe the outcome you want. Saker will plan it, do it, and prove it's done."}
                onChange={e => onChange(e.target.value)}
                onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }}
                onPaste={e => { if (e.clipboardData.files.length) { e.preventDefault(); void upload(e.clipboardData.files); } }} />
      <div className="sk-bar">
        <div className="sk-bar-left">
          <div className="sk-menu-anchor">
            <button type="button" className="sk-icon-btn sk-plus" aria-label="Add files, photos and more" aria-haspopup="menu"
                    aria-expanded={menu !== null} onClick={() => setMenu(m => m ? null : "main")}><Plus size={18} /></button>
            {menu === "main" && (
              <div className="sk-menu" role="menu">
                <button role="menuitem" onClick={() => picker.current?.click()}><Paperclip size={15} /><span>Add files<small>PDF, Word, text or CSV</small></span></button>
                <button role="menuitem" onClick={() => photoPicker.current?.click()}><ImageIcon size={15} /><span>Add photos<small>Saker reads what's in them</small></span></button>
                <button role="menuitem" onClick={() => setMenu("files")}><FolderOpen size={15} /><span>From your Files</span><ChevronRight size={14} className="sk-trail" /></button>
                <hr />
                <a role="menuitem" href="#/connections" onClick={() => setMenu(null)}>
                  <Plug size={15} /><span>Gmail, Calendar and Drive<small>{google ? (googleOn ? "Connected" : "Not connected") : " "}</small></span>
                  <i className="sk-state" data-on={googleOn || undefined} aria-hidden />
                </a>
                <a role="menuitem" href="#/routines" onClick={() => setMenu(null)}><CalendarClock size={15} /><span>Run on a schedule</span></a>
                <a role="menuitem" href="#/settings/personalization" onClick={() => setMenu(null)}><SlidersHorizontal size={15} /><span>Personal instructions</span></a>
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
          <input ref={photoPicker} type="file" multiple hidden accept="image/png,image/jpeg,image/webp" onChange={e => { void upload(e.target.files); e.target.value = ""; }} />
        </div>
        <div className="sk-bar-right">
          <div className="sk-menu-anchor">
            <button type="button" className="sk-model" aria-haspopup="menu" aria-expanded={menu === "model"}
                    title={"description" in current ? current.description : "Saker picks the best model"}
                    onClick={() => setMenu(m => m === "model" ? null : "model")}>
              {current.label}<ChevronDown size={13} />
            </button>
            {menu === "model" && (
              <div className="sk-menu sk-menu-right" role="menu" aria-label="Model">
                {models.filter(m => !m.id.startsWith("provider:")).map(m => (
                  <button key={m.id} role="menuitemradio" aria-checked={m.id === model} onClick={() => { setModel(m.id); setMenu(null); }}>
                    <span>{m.label}<small>{m.description}</small></span>{m.id === model && <Check size={14} className="sk-trail" />}
                  </button>
                ))}
                <hr />
                {models.filter(m => m.id.startsWith("provider:")).map(m => (
                  <button key={m.id} role="menuitemradio" aria-checked={m.id === model} disabled={!m.available}
                          onClick={() => { setModel(m.id); setMenu(null); }}>
                    <span>{m.label}<small>{m.available ? m.description : "Not connected on this server"}</small></span>{m.id === model && <Check size={14} className="sk-trail" />}
                  </button>
                ))}
              </div>
            )}
          </div>
          {dictation.supported && (
            <button type="button" className="sk-icon-btn sk-mic" data-on={dictation.listening || undefined}
                    aria-label={dictation.listening ? "Stop voice input" : "Voice input"} aria-pressed={dictation.listening}
                    onClick={dictation.toggle}>
              {dictation.listening ? <Square size={13} /> : <Mic size={17} />}
            </button>
          )}
          <button type="button" className="sk-send" aria-label={busy ? "Starting…" : submitLabel} title={`${submitLabel} (Enter)`}
                  disabled={!canSend} onClick={send}>
            {busy ? <Loader2 size={17} className="sk-spin" /> : <ArrowUp size={18} />}
          </button>
        </div>
      </div>
    </div>
    <div className="sk-below"><UsageDial usage={usage} plan={plan} /></div>
    </div>
  );
}
