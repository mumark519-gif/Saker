import { useConfirm } from "./useConfirm";
import { useCallback, useEffect, useState } from "react";
import { AppWindow, Check, Code2, Copy, Download, ExternalLink, Eye, History, Link2, Loader2, MessageSquare, PanelRightClose, PenLine, X, Trash2 } from "lucide-react";
import { workApi, type EditableArtifact } from "./api";
import Markdown from "./Markdown";
import SheetEditor from "./SheetEditor";
import SlidesEditor from "./SlidesEditor";
import BoardEditor from "./BoardEditor";
import { CommentsPanel, DocEditor, HistoryPanel } from "./ArtifactPanels";

const LIVE: Record<string, { label: string; downloads: { format: "xlsx" | "csv" | "pptx" | "svg" | "mp4"; label: string }[] }> = {
  sheet: { label: "Spreadsheet", downloads: [{ format: "xlsx", label: "Excel" }, { format: "csv", label: "CSV" }] },
  slides: { label: "Slides", downloads: [{ format: "pptx", label: "PowerPoint" }] },
  board: { label: "Whiteboard", downloads: [{ format: "svg", label: "Image" }] },
  motion: { label: "Video", downloads: [{ format: "mp4", label: "Video (MP4)" }] },
};

// An artifact opened like Claude's: a live preview (websites run for real, documents read like a page), the source,
// and the things you do with it: copy, download, share a link anyone can open, open it in its own tab.
export default function ArtifactViewer({ artifactId, onClose }: { artifactId: string; onClose?: () => void }) {
  const [item, setItem] = useState<EditableArtifact | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [view, setView] = useState<"preview" | "code">("preview");
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState<"text" | "link" | null>(null);
  const [sharing, setSharing] = useState(false);
  const [panel, setPanel] = useState<"history" | "comments" | null>(null);
  const [editing, setEditing] = useState(false);
  const [selection, setSelection] = useState("");
  const [quote, setQuote] = useState("");
  const { confirm, element: confirmDialog } = useConfirm();
  const [saving, setSaving] = useState<string | null>(null); // a download being made (videos take a little while)
  const [revision, setRevision] = useState(0); // bumps when a change comes from elsewhere (restore, Saker), so editors reload
  const reload = useCallback(() => {
    workApi.editableArtifact(artifactId).then(a => { setItem(a); setEditing(false); setRevision(r => r + 1); }).catch(() => undefined);
    workApi.artifactPreview(artifactId).then(p => setPreview(p.path)).catch(() => undefined);
  }, [artifactId]);
  const saved = useCallback((next: EditableArtifact) => setItem(i => (i ? { ...i, ...next } : next)), []);
  function pickSelection() {
    const text = window.getSelection()?.toString().trim() ?? "";
    setSelection(text.length > 1 ? text.slice(0, 4000) : "");
  }

  useEffect(() => {
    let live = true;
    setItem(null); setPreview(null); setError(null); setPanel(null); setEditing(false); setSelection(""); setQuote("");
    workApi.editableArtifact(artifactId).then(a => { if (live) setItem(a); }).catch(e => live && setError(e instanceof Error ? e.message : "Couldn't open it."));
    workApi.artifactPreview(artifactId).then(p => { if (live) setPreview(p.path); }).catch(() => undefined);
    return () => { live = false; };
  }, [artifactId]);
  useEffect(() => {
    if (!onClose) return;
    // Escape closes one thing at a time: a slide show, a dialog, or what's being edited comes before the panel.
    const esc = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented || document.querySelector(".sk-present, .fw-dialog-backdrop")) return;
      // The path, not the target: a text box that Escape just closed is already off the page.
      if (e.composedPath().some(n => n instanceof Element && n.classList.contains("sk-av-body"))) return;
      onClose();
    };
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [onClose]);
  useEffect(() => { if (!copied) return; const t = window.setTimeout(() => setCopied(null), 1600); return () => window.clearTimeout(t); }, [copied]);

  const live = item ? LIVE[item.kind] : undefined;
  const website = item && !live ? item.kind === "website" || /^\s*(<!doctype|<html)/i.test(item.content) : false;
  const shareUrl = item?.share_path ? `${window.location.origin}${item.share_path}` : null;
  const appUrl = item?.shared && item.share_path ? appShellUrl(item.share_path) : null;

  async function rename(box: HTMLInputElement) {
    const title = box.value.trim();
    if (!item || title === item.title) return;
    if (!title) { box.value = item.title; return; }
    try { const next = await workApi.renameArtifact(item.id, title); setItem(i => (i ? { ...i, title: next.title } : i)); }
    catch (e) { box.value = item.title; setError(e instanceof Error ? e.message : "Couldn't rename it."); }
  }
  async function remove() {
    if (!item || !(await confirm(`Delete “${item.title}”?`, { body: "It goes away for good, with its history, comments and share link.", confirmLabel: "Delete", danger: true }))) return;
    try { await workApi.deleteArtifact(item.id); onClose?.(); }
    catch (e) { setError(e instanceof Error ? e.message : "Couldn't delete it."); }
  }
  async function toggleShare() {
    if (!item) return;
    setSharing(true);
    try {
      const r = await workApi.shareArtifact(item.id, !item.shared);
      setItem({ ...item, shared: r.shared, share_path: r.share_path });
      if (r.share_path) { await navigator.clipboard?.writeText(`${window.location.origin}${r.share_path}`).catch(() => undefined); setCopied("link"); }
    } catch (e) { setError(e instanceof Error ? e.message : "Couldn't change sharing."); }
    finally { setSharing(false); }
  }
  function downloadSource() {
    if (!item) return;
    const blob = new Blob([item.content], { type: website ? "text/html" : "text/markdown" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${item.title.replace(/[^\p{L}\p{N} ._-]+/gu, "").trim().slice(0, 80) || "Saker"}.${website ? "html" : "md"}`;
    document.body.appendChild(a); a.click(); a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  const body = (
    <section className="sk-av" aria-label={item?.title ?? "Artifact"}>
      {confirmDialog}
      <header className="sk-av-head">
        <div className="sk-av-title">
          {item ? (
            <input key={item.title} className="sk-av-name" defaultValue={item.title} maxLength={200} aria-label="Name" title="Rename"
                   onKeyDown={e => { if (e.key === "Enter") e.currentTarget.blur(); if (e.key === "Escape") { e.stopPropagation(); e.nativeEvent.stopImmediatePropagation(); e.currentTarget.value = item.title; e.currentTarget.blur(); } }}
                   onBlur={e => void rename(e.currentTarget)} />
          ) : <strong>Opening…</strong>}
          {item && <small>{live ? live.label : website ? "Website" : item.kind.charAt(0).toUpperCase() + item.kind.slice(1)} · version {item.current_version}</small>}
        </div>
        {!live && <div className="sk-av-switch" role="tablist" aria-label="View">
          <button type="button" role="tab" aria-selected={view === "preview"} onClick={() => setView("preview")}><Eye size={14} />Preview</button>
          <button type="button" role="tab" aria-selected={view === "code"} onClick={() => setView("code")}><Code2 size={14} />{website ? "Code" : "Source"}</button>
        </div>}
        {onClose && <button type="button" className="sk-icon-btn" aria-label="Close" onClick={onClose}><X size={17} /></button>}
      </header>
      <div className="sk-av-actions">
        {live && item ? live.downloads.map(d => (
          <button key={d.format} type="button" className="fw-btn fw-btn-quiet" disabled={saving === d.format} onClick={async () => {
            setSaving(d.format); setError(null);
            try { await workApi.downloadArtifact(item.id, d.format, item.title); }
            catch (e) { setError(e instanceof Error ? e.message : "Couldn't download it. Try again."); }
            finally { setSaving(null); }
          }}>{saving === d.format ? <Loader2 size={14} className="sk-spin" /> : <Download size={14} />}{saving === d.format && d.format === "mp4" ? "Making video…" : d.label}</button>
        )) : <>
        <button type="button" className="fw-btn fw-btn-quiet sk-av-fold" title="Copy" disabled={!item} onClick={async () => {
          if (!item) return;
          try { await navigator.clipboard.writeText(item.content); setCopied("text"); } catch { /* blocked */ }
        }}>{copied === "text" ? <Check size={14} /> : <Copy size={14} />}{copied === "text" ? "Copied" : "Copy"}</button>
        <button type="button" className="fw-btn fw-btn-quiet" disabled={!item} onClick={downloadSource}><Download size={14} />{website ? "HTML" : "Markdown"}</button>
        {item && !website && <button type="button" className="fw-btn fw-btn-quiet" onClick={() => void workApi.downloadArtifact(item.id, "docx", item.title)}><Download size={14} />Word</button>}
        </>}
        {item && !live && !website && view === "preview" && (
          <button type="button" className="fw-btn fw-btn-quiet sk-av-fold" title={editing ? "Done editing" : "Edit"} aria-pressed={editing} onClick={() => setEditing(e => !e)}>
            {editing ? <Eye size={14} /> : <PenLine size={14} />}{editing ? "Done editing" : "Edit"}</button>
        )}
        {selection && !editing && (
          <button type="button" className="fw-btn fw-btn-quiet" onMouseDown={e => e.preventDefault()}
                  onClick={() => { setQuote(selection); setSelection(""); setPanel("comments"); }}><MessageSquare size={14} />Comment on selection</button>
        )}
        <button type="button" className="fw-btn fw-btn-quiet sk-av-fold" title="Comments" disabled={!item} aria-pressed={panel === "comments"}
                onClick={() => setPanel(p => (p === "comments" ? null : "comments"))}><MessageSquare size={14} />Comments</button>
        <button type="button" className="fw-btn fw-btn-quiet sk-av-fold" title="History" disabled={!item} aria-pressed={panel === "history"}
                onClick={() => setPanel(p => (p === "history" ? null : "history"))}><History size={14} />History</button>
        {preview && <a className="fw-btn fw-btn-quiet sk-av-fold" title="Open on its own page" href={preview} target="_blank" rel="noopener"><ExternalLink size={14} />Open</a>}
        <button type="button" className={`fw-btn ${item?.shared ? "fw-btn-quiet" : "fw-btn-primary"}`} disabled={!item || sharing} onClick={() => void toggleShare()}>
          {sharing ? <Loader2 size={14} className="sk-spin" /> : <Link2 size={14} />}{item?.shared ? "Stop sharing" : "Share link"}
        </button>
        <button type="button" className="sk-icon-btn sk-av-delete" aria-label="Delete" title="Delete" disabled={!item} onClick={() => void remove()}><Trash2 size={15} /></button>
      </div>
      {shareUrl && (
        <div className="sk-av-share">
          <span>Anyone with the link can open it:</span>
          <input readOnly value={shareUrl} onFocus={e => e.currentTarget.select()} aria-label="Share link" />
          <button type="button" className="fw-btn fw-btn-quiet" onClick={async () => { await navigator.clipboard?.writeText(shareUrl).catch(() => undefined); setCopied("link"); }}>
            {copied === "link" ? "Copied" : "Copy link"}</button>
          {appUrl && website && (
            <button type="button" className="fw-btn fw-btn-quiet" onClick={() => openAsApp(appUrl, item?.title || "Saker page")}
                    title={inDesktop() ? "Open this page in its own window" : "Open it on its own page, then choose Install to add it to your computer like any app"}>
              <AppWindow size={14} />{inDesktop() ? "Open as app" : "Install as app"}</button>
          )}
        </div>
      )}
      {error && <p className="fw-banner fw-banner-error" role="alert">{error}</p>}
      <div className="sk-av-body">
        {!item ? <div className="sk-av-loading"><Loader2 size={20} className="sk-spin" /></div>
          : item.kind === "sheet" ? <SheetEditor key={`${item.id}-${revision}`} item={item} onSaved={saved} />
          : item.kind === "slides" ? <SlidesEditor key={`${item.id}-${revision}`} item={item} onSaved={saved} />
          : item.kind === "board" ? <BoardEditor key={`${item.id}-${revision}`} item={item} onSaved={saved} />
          : view === "code" ? <pre className="sk-av-code"><code>{item.content}</code></pre>
          : website || item.kind === "motion" ? (preview
              ? <iframe className="sk-av-frame" src={preview} title={`${item.title} preview`} sandbox="allow-scripts allow-forms allow-popups allow-modals" />
              : <div className="sk-av-loading"><Loader2 size={20} className="sk-spin" /></div>)
          : editing ? <DocEditor key={item.id} item={item} onSaved={saved} />
          : <div className="sk-av-doc" onMouseUp={pickSelection} onKeyUp={pickSelection}><Markdown text={item.content} /></div>}
        {item && panel === "history" && <HistoryPanel item={item} onRestored={next => { saved(next); reload(); }} onClose={() => setPanel(null)} />}
        {item && panel === "comments" && <CommentsPanel item={item} quote={quote} onQuoteUsed={() => setQuote("")} onChanged={reload} onClose={() => setPanel(null)} />}
      </div>
    </section>
  );
  return <ViewerFrame onClose={onClose}>{body}</ViewerFrame>;
}

/** Wide screens: docked beside the chat like Claude's side panel, so you can keep talking to Saker about it.
 *  Narrow screens: slides over the page. */
function useWide() {
  const query = "(min-width: 1100px)";
  const [wide, setWide] = useState(() => typeof window !== "undefined" && window.matchMedia(query).matches);
  useEffect(() => {
    const list = window.matchMedia(query);
    const change = () => setWide(list.matches);
    list.addEventListener("change", change);
    return () => list.removeEventListener("change", change);
  }, []);
  return wide;
}

function ViewerFrame({ children, onClose }: { children: React.ReactNode; onClose?: () => void }) {
  const wide = useWide();
  useEffect(() => {
    if (!wide) return;
    document.body.classList.add("sk-av-docked");
    return () => document.body.classList.remove("sk-av-docked");
  }, [wide]);
  if (wide) return <aside className="sk-av-dock" aria-label="Side panel">{children}</aside>;
  return (
    <div className="sk-av-backdrop" onMouseDown={e => { if (e.target === e.currentTarget) onClose?.(); }}>
      <div className="sk-av-sheet" role="dialog" aria-modal="true">{children}</div>
    </div>
  );
}

export type MadeFile = { url: string; title: string; kind?: string; size?: number };

/** A file Saker made (Excel, Word, PowerPoint, PDF, picture, CSV, code…), opened in the side panel without downloading. */
function FileViewer({ file, onClose }: { file: MadeFile; onClose: () => void }) {
  const [view, setView] = useState<{ kind: string; html?: string; src?: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true, made: string | null = null;
    setView(null); setError(null);
    workApi.filePreview(file.url).then(async p => {
      if (p.kind === "page") { if (live) setView(p); return; }
      if (p.kind === "none") { if (live) setView({ kind: "none" }); return; }
      made = await workApi.fileBlobUrl(file.url);
      if (live) setView({ kind: p.kind, src: made });
    }).catch(e => live && setError(e instanceof Error ? e.message : "Couldn't open it."));
    return () => { live = false; if (made) URL.revokeObjectURL(made); };
  }, [file.url]);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [onClose]);
  const type = file.title.split(".").pop()?.toUpperCase() ?? "File";
  return (
    <ViewerFrame onClose={onClose}>
      <section className="sk-av" aria-label={file.title}>
        <header className="sk-av-head">
          <div className="sk-av-title"><strong>{file.title}</strong><small>{type}{file.size ? ` · ${Math.max(1, Math.round(file.size / 1024))} KB` : ""}</small></div>
          <button type="button" className="fw-btn fw-btn-quiet" onClick={() => void workApi.downloadFile(file.url, file.title)}><Download size={14} />Download</button>
          <button type="button" className="sk-icon-btn" aria-label="Close" onClick={onClose}><PanelRightClose size={17} /></button>
        </header>
        <div className="sk-av-body">
          {error ? <p className="sk-av-error">{error}</p>
            : !view ? <div className="sk-av-loading"><Loader2 size={20} className="sk-spin" /></div>
            : view.kind === "page" ? <iframe className="sk-av-frame" sandbox="" srcDoc={view.html} title={`${file.title} preview`} />
            : view.kind === "pdf" ? <iframe className="sk-av-frame" src={view.src} title={file.title} />
            : view.kind === "image" ? <div className="sk-av-media"><img src={view.src} alt={file.title} /></div>
            : view.kind === "video" ? <div className="sk-av-media"><video src={view.src} controls playsInline /></div>
            : view.kind === "audio" ? <div className="sk-av-media"><audio src={view.src} controls /></div>
            : <div className="sk-av-empty"><p>Saker can't show this kind of file here.</p>
                <button type="button" className="fw-btn fw-btn-primary" onClick={() => void workApi.downloadFile(file.url, file.title)}><Download size={14} />Download it</button></div>}
        </div>
      </section>
    </ViewerFrame>
  );
}

/** Open an artifact from anywhere (a chat, Artifacts, a notification). */
export function openArtifact(artifactId: string) {
  window.dispatchEvent(new CustomEvent("saker:open-artifact", { detail: artifactId }));
}

/** Open a file Saker made in the side panel. */
export function openFile(file: MadeFile) {
  window.dispatchEvent(new CustomEvent("saker:open-file", { detail: file }));
}

/** Mounted once in the app: shows the side panel when something asks for it. Leaving the page closes it. */
export function ArtifactHost() {
  const [open, setOpen] = useState<{ artifact: string } | { file: MadeFile } | null>(null);
  useEffect(() => {
    const show = (e: Event) => { const id = String((e as CustomEvent).detail || ""); setOpen(id ? { artifact: id } : null); };
    const showFile = (e: Event) => { const file = (e as CustomEvent).detail as MadeFile | undefined; setOpen(file?.url ? { file } : null); };
    const away = () => setOpen(null);
    window.addEventListener("saker:open-artifact", show);
    window.addEventListener("saker:open-file", showFile);
    window.addEventListener("hashchange", away);
    return () => { window.removeEventListener("saker:open-artifact", show); window.removeEventListener("saker:open-file", showFile); window.removeEventListener("hashchange", away); };
  }, []);
  // The library shows what is open and picks up a new title once it closes.
  const shown = open && "artifact" in open ? open.artifact : "";
  useEffect(() => { window.dispatchEvent(new CustomEvent("saker:artifact-shown", { detail: shown })); }, [shown]);
  if (!open) return null;
  if ("file" in open) return <FileViewer key={open.file.url} file={open.file} onClose={() => setOpen(null)} />;
  return <ArtifactViewer key={open.artifact} artifactId={open.artifact} onClose={() => setOpen(null)} />;
}

/** The installable app page for a shared link (/p/<token> → /api/v1/public/pages/<token>/app). */
export function appShellUrl(sharePath: string): string | null {
  const token = sharePath.replace(/^\/p\//, "");
  if (!/^[A-Za-z0-9._~-]{16,128}$/.test(token)) return null;
  return `${window.location.origin}/api/v1/public/pages/${token}/app`;
}

function inDesktop(): boolean {
  return typeof window !== "undefined" && "__SAKER_DESKTOP__" in window;
}

/** In Saker for desktop the page opens in its own window; in a browser it opens where Install is offered. */
export function openAsApp(url: string, title: string) {
  if (inDesktop()) {
    window.location.href = `saker://app?url=${encodeURIComponent(url)}&title=${encodeURIComponent(title)}`;
    return;
  }
  window.open(url, "_blank", "noopener");
}
