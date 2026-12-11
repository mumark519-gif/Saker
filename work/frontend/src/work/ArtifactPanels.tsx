import { useCallback, useEffect, useRef, useState } from "react";
import { Check, CornerDownRight, Loader2, RotateCcw, Sparkles, Trash2, X } from "lucide-react";
import { workApi, type ArtifactComment, type ArtifactVersion, type EditableArtifact } from "./api";
import { useConfirm } from "./useConfirm";

const when = (iso: string | null) => {
  if (!iso) return "";
  const d = new Date(iso.endsWith("Z") || /[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`);
  return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
};

/** Every saved version, newest first. Restoring makes a new version, so nothing is ever lost. */
export function HistoryPanel({ item, onRestored, onClose }: { item: EditableArtifact; onRestored: (next: EditableArtifact) => void; onClose: () => void }) {
  const [versions, setVersions] = useState<ArtifactVersion[] | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { confirm, element } = useConfirm();
  useEffect(() => {
    workApi.artifactVersions(item.id).then(v => setVersions([...v].sort((a, b) => b.version - a.version)))
      .catch(e => setError(e instanceof Error ? e.message : "Couldn't load the history."));
  }, [item.id, item.current_version]);
  async function restore(v: ArtifactVersion) {
    if (!(await confirm(`Go back to version ${v.version}?`, { body: "This saves it as a new version, so the current one stays in the history.", confirmLabel: "Restore" }))) return;
    setBusy(v.version); setError(null);
    try { onRestored(await workApi.restoreArtifact(item.id, v.version, item.current_version)); }
    catch (e) { setError(e instanceof Error ? e.message : "Couldn't restore it."); }
    finally { setBusy(null); }
  }
  return (
    <aside className="sk-av-side" aria-label="Version history">
      <header><strong>History</strong><button type="button" className="sk-icon-btn" aria-label="Close history" onClick={onClose}><X size={16} /></button></header>
      {error && <p className="fw-banner fw-banner-error" role="alert">{error}</p>}
      {!versions ? <div className="sk-av-loading"><Loader2 size={18} className="sk-spin" /></div> : (
        <ol className="sk-av-versions">
          {versions.map(v => (
            <li key={v.version} data-current={v.version === item.current_version || undefined}>
              <button type="button" className="sk-av-version" aria-expanded={open === v.version} onClick={() => setOpen(open === v.version ? null : v.version)}>
                <span>Version {v.version}{v.version === item.current_version ? " · current" : ""}</span>
                <small>{when(v.created_at)}</small>
              </button>
              {open === v.version && <>
                <pre className="sk-av-version-text">{v.content.slice(0, 4000)}{v.content.length > 4000 ? "\n…" : ""}</pre>
                {v.version !== item.current_version && (
                  <button type="button" className="fw-btn fw-btn-small" disabled={busy !== null} onClick={() => void restore(v)}>
                    {busy === v.version ? <Loader2 size={13} className="sk-spin" /> : <RotateCcw size={13} />}Restore this version</button>
                )}
              </>}
            </li>
          ))}
        </ol>
      )}
      {element}
    </aside>
  );
}

/** Comments like Claude Docs: on a part or the whole thing, threads, resolve. Ask Saker and it makes the change. */
export function CommentsPanel({ item, quote, onQuoteUsed, onChanged, onClose }: {
  item: EditableArtifact; quote: string; onQuoteUsed: () => void; onChanged: () => void; onClose: () => void;
}) {
  const [comments, setComments] = useState<ArtifactComment[] | null>(null);
  const [text, setText] = useState("");
  const [replyTo, setReplyTo] = useState<string | null>(null);
  const [replyText, setReplyText] = useState("");
  const [showResolved, setShowResolved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const working = useRef(false);
  const box = useRef<HTMLTextAreaElement>(null);

  const load = useCallback(async () => {
    try {
      const next = await workApi.artifactComments(item.id);
      const wasWorking = working.current;
      working.current = next.some(c => c.working);
      setComments(next);
      if (wasWorking && !working.current) onChanged(); // Saker finished: show its change
    } catch (e) { setError(e instanceof Error ? e.message : "Couldn't load comments."); }
  }, [item.id, onChanged]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!comments?.some(c => c.working)) return;
    const t = window.setInterval(() => void load(), 2500);
    return () => window.clearInterval(t);
  }, [comments, load]);
  useEffect(() => { if (quote) box.current?.focus(); }, [quote]);

  async function send(body: string, opts: { parent_id?: string | null; ask_saker?: boolean; quote?: string }) {
    if (!body.trim()) return;
    setBusy(true); setError(null);
    try {
      await workApi.addArtifactComment(item.id, { body: body.trim(), ...opts });
      await load();
      return true;
    } catch (e) { setError(e instanceof Error ? e.message : "Couldn't add the comment."); return false; }
    finally { setBusy(false); }
  }
  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try { await fn(); await load(); } catch (e) { setError(e instanceof Error ? e.message : "That didn't work."); }
  }

  const roots = (comments ?? []).filter(c => !c.parent_id && (showResolved || !c.resolved));
  const resolvedCount = (comments ?? []).filter(c => !c.parent_id && c.resolved).length;
  const replies = (rootId: string) => (comments ?? []).filter(c => c.parent_id === rootId);

  return (
    <aside className="sk-av-side" aria-label="Comments">
      <header><strong>Comments</strong><button type="button" className="sk-icon-btn" aria-label="Close comments" onClick={onClose}><X size={16} /></button></header>
      <form className="sk-cm-new" onSubmit={e => { e.preventDefault(); void send(text, { quote }).then(ok => { if (ok) { setText(""); onQuoteUsed(); } }); }}>
        {quote && <blockquote className="sk-cm-quote">{quote.slice(0, 280)}{quote.length > 280 ? "…" : ""}
          <button type="button" className="sk-icon-btn" aria-label="Comment on the whole thing instead" onClick={onQuoteUsed}><X size={13} /></button></blockquote>}
        {!quote && <p className="sk-cm-hint">Select text in the document to comment on that part.</p>}
        <label className="sr-only" htmlFor="sk-cm-text">Comment</label>
        <textarea id="sk-cm-text" ref={box} rows={3} value={text} onChange={e => setText(e.target.value)}
                  placeholder={quote ? "Comment on this part, or ask Saker to change it…" : "Add a comment, or ask Saker to change something…"} />
        <div className="sk-cm-actions">
          <button type="submit" className="fw-btn fw-btn-small fw-btn-quiet" disabled={busy || !text.trim()}>Comment</button>
          <button type="button" className="fw-btn fw-btn-small fw-btn-primary" disabled={busy || !text.trim()}
                  onClick={() => void send(text, { quote, ask_saker: true }).then(ok => { if (ok) { setText(""); onQuoteUsed(); } })}>
            <Sparkles size={13} />Ask Saker to do it</button>
        </div>
      </form>
      {error && <p className="fw-banner fw-banner-error" role="alert">{error}</p>}
      {!comments ? <div className="sk-av-loading"><Loader2 size={18} className="sk-spin" /></div> : (
        <div className="sk-cm-list">
          {roots.length === 0 && <p className="sk-cm-hint">No comments yet.</p>}
          {roots.map(c => (
            <article key={c.id} className="sk-cm" data-resolved={c.resolved || undefined}>
              {c.quote && <blockquote className="sk-cm-quote">{c.quote.slice(0, 280)}</blockquote>}
              {[c, ...replies(c.id)].map(m => (
                <div key={m.id} className="sk-cm-msg" data-saker={m.author === "saker" || undefined}>
                  <div className="sk-cm-meta"><b>{m.author === "saker" ? "Saker" : "You"}</b><small>{when(m.created_at)}{m.version ? ` · v${m.version}` : ""}</small>
                    {m.author === "person" && <button type="button" className="sk-icon-btn" aria-label="Delete comment"
                      onClick={() => void act(() => workApi.deleteArtifactComment(item.id, m.id))}><Trash2 size={13} /></button>}
                  </div>
                  <p>{m.body}</p>
                  {m.working && <p className="sk-cm-working"><Loader2 size={13} className="sk-spin" />Saker is making this change…
                    {m.job_id && <a href={`#/run/${m.job_id}`}>Watch</a>}</p>}
                </div>
              ))}
              {replyTo === c.id ? (
                <form className="sk-cm-reply" onSubmit={e => { e.preventDefault(); void send(replyText, { parent_id: c.id }).then(ok => { if (ok) { setReplyText(""); setReplyTo(null); } }); }}>
                  <label className="sr-only" htmlFor={`reply-${c.id}`}>Reply</label>
                  <textarea id={`reply-${c.id}`} rows={2} autoFocus value={replyText} onChange={e => setReplyText(e.target.value)} placeholder="Reply…" />
                  <div className="sk-cm-actions">
                    <button type="button" className="fw-btn fw-btn-small fw-btn-quiet" onClick={() => setReplyTo(null)}>Cancel</button>
                    <button type="submit" className="fw-btn fw-btn-small fw-btn-quiet" disabled={busy || !replyText.trim()}>Reply</button>
                    <button type="button" className="fw-btn fw-btn-small fw-btn-primary" disabled={busy || !replyText.trim()}
                            onClick={() => void send(replyText, { parent_id: c.id, ask_saker: true }).then(ok => { if (ok) { setReplyText(""); setReplyTo(null); } })}>
                      <Sparkles size={13} />Ask Saker</button>
                  </div>
                </form>
              ) : (
                <div className="sk-cm-actions">
                  <button type="button" className="fw-btn fw-btn-small fw-btn-quiet" onClick={() => { setReplyTo(c.id); setReplyText(""); }}><CornerDownRight size={13} />Reply</button>
                  <button type="button" className="fw-btn fw-btn-small fw-btn-quiet" onClick={() => void act(() => workApi.resolveArtifactComment(item.id, c.id, !c.resolved))}>
                    <Check size={13} />{c.resolved ? "Reopen" : "Resolve"}</button>
                </div>
              )}
            </article>
          ))}
          {resolvedCount > 0 && <button type="button" className="sk-cm-toggle" onClick={() => setShowResolved(v => !v)}>
            {showResolved ? "Hide resolved" : `Show ${resolvedCount} resolved`}</button>}
        </div>
      )}
    </aside>
  );
}

/** Edit a document's text yourself. Saves on its own a moment after you stop; each save is a new version. */
export function DocEditor({ item, onSaved }: { item: EditableArtifact; onSaved: (next: EditableArtifact) => void }) {
  const [text, setText] = useState(item.content);
  const [state, setState] = useState<"saved" | "saving" | "unsaved" | "conflict" | "error">("saved");
  const version = useRef(item.current_version);
  const timer = useRef<number | null>(null);
  const latest = useRef(text);
  latest.current = text;
  const save = useCallback(async () => {
    setState("saving");
    try {
      const saved = await workApi.saveArtifact(item.id, { title: item.title, content: latest.current, expected_version: version.current, project_id: item.project_id });
      version.current = saved.current_version;
      onSaved(saved);
      setState(latest.current === saved.content ? "saved" : "unsaved");
    } catch (e) {
      setState(/changed since|409/i.test(e instanceof Error ? e.message : "") ? "conflict" : "error");
    }
  }, [item.id, item.title, item.project_id, onSaved]);
  useEffect(() => () => { if (timer.current) window.clearTimeout(timer.current); }, []);
  return (
    <div className="sk-doc-edit">
      <p className="sk-doc-state" role="status">{{ saved: "All changes saved", saving: "Saving…", unsaved: "Editing…",
        conflict: "Saker or another tab changed this. Close and reopen to get the latest.", error: "Couldn't save. Keep typing to try again." }[state]}</p>
      <label className="sr-only" htmlFor="sk-doc-text">Document text</label>
      <textarea id="sk-doc-text" value={text} spellCheck onChange={e => {
        setText(e.target.value); setState("unsaved");
        if (timer.current) window.clearTimeout(timer.current);
        timer.current = window.setTimeout(() => void save(), 900);
      }} />
    </div>
  );
}
