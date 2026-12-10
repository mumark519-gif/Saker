import { useEffect, useRef, useState } from "react";
import { Check, ChevronLeft, ChevronRight, Copy, Pencil } from "lucide-react";

// Your message in a conversation. The latest one can be edited, which asks again. Same in Saker and Saker Code.
// After an edit or a retry, the earlier answers stay: flip between them with ‹ 1 / 2 ›, like Claude.
export type Versions = { current: number; count: number; onPick: (index: number) => void; busy?: boolean };

export default function YouMessage({ text, onEdit, note, images, files, versions }: {
  text: string; onEdit?: (text: string) => void; note?: string; images?: string[]; files?: string[]; versions?: Versions;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(text);
  const [copied, setCopied] = useState(false);
  const box = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { if (editing) { box.current?.focus(); box.current?.setSelectionRange(draft.length, draft.length); } }, [editing]); // eslint-disable-line react-hooks/exhaustive-deps

  if (editing) {
    const save = () => { const next = draft.trim(); setEditing(false); if (next && next !== text) onEdit?.(next); };
    return (
      <div className="sk-turn sk-turn-you sk-you-editing">
        <textarea ref={box} value={draft} rows={Math.min(10, Math.max(2, draft.split("\n").length))} aria-label="Edit your message"
                  onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); save(); } if (e.key === "Escape") setEditing(false); }} />
        <div className="sk-you-edit-actions">
          <button type="button" className="sk-btn-quiet" onClick={() => { setDraft(text); setEditing(false); }}>Cancel</button>
          <button type="button" className="sk-btn-go" disabled={!draft.trim()} onClick={save}>Send</button>
        </div>
      </div>
    );
  }
  return (
    <div className="sk-you">
      {((images && images.length > 0) || (files && files.length > 0)) && (
        <div className="sk-you-attach">
          {images?.map((src) => <img key={src} src={src} alt="Attached image" />)}
          {files?.map((f) => <span key={f} className="sk-you-file">{f}</span>)}
        </div>
      )}
      <div className="sk-turn sk-turn-you"><p>{text}</p></div>
      {note && <span className="sk-you-note">{note}</span>}
      <div className="sk-you-actions">
        {versions && versions.count > 1 && (
          <span className="sk-versions" role="group" aria-label="Answers to this message">
            <button type="button" className="sk-action" aria-label="Earlier answer" title="Earlier answer"
                    disabled={versions.busy || versions.current === 0} onClick={() => versions.onPick(versions.current - 1)}>
              <ChevronLeft size={14} />
            </button>
            <span className="sk-versions-count" aria-live="polite">{versions.current + 1} / {versions.count}</span>
            <button type="button" className="sk-action" aria-label="Later answer" title="Later answer"
                    disabled={versions.busy || versions.current >= versions.count - 1} onClick={() => versions.onPick(versions.current + 1)}>
              <ChevronRight size={14} />
            </button>
          </span>
        )}
        <button type="button" className="sk-action" aria-label={copied ? "Copied" : "Copy message"} title={copied ? "Copied" : "Copy"}
                onClick={() => void navigator.clipboard?.writeText(text).then(() => { setCopied(true); window.setTimeout(() => setCopied(false), 1500); })}>
          {copied ? <Check size={14} /> : <Copy size={14} />}
        </button>
        {onEdit && (
          <button type="button" className="sk-action" aria-label="Edit message" title="Edit" onClick={() => { setDraft(text); setEditing(true); }}>
            <Pencil size={14} />
          </button>
        )}
      </div>
    </div>
  );
}
