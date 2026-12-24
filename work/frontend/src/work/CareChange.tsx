import { useEffect, useRef } from "react";

// "Change it" on a Saker Care idea: edit the draft Saker will use (what you approve is what gets done, word for
// word) and add anything else it should do differently. Same on the Care page and in a project.
export default function CareChange({ id, example, draft, onDraft, note, onNote }: {
  id: string; example: string; draft: string; onDraft: (text: string) => void; note: string; onNote: (text: string) => void;
}) {
  const box = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { box.current?.focus(); }, []);
  const lines = Math.min(12, Math.max(4, draft.split("\n").length + 1));
  return (
    <div className="sk-idea-change">
      {example && (
        <label className="sk-idea-field" htmlFor={`draft-${id}`}>
          <span>The version Saker will use{draft.trim() !== example.trim() && <em> · edited</em>}</span>
          <textarea id={`draft-${id}`} ref={box} className="sk-idea-note" rows={lines} maxLength={8000} value={draft}
                    onChange={e => onDraft(e.target.value)} aria-describedby={`draft-help-${id}`} />
          <small id={`draft-help-${id}`}>Saker uses exactly this wording. {draft.trim() !== example.trim() && (
            <button type="button" className="sk-link-btn" onClick={() => onDraft(example)}>Undo my edits</button>
          )}</small>
        </label>
      )}
      <label className="sk-idea-field" htmlFor={`note-${id}`}>
        <span>Anything else to change?</span>
        <textarea id={`note-${id}`} ref={example ? undefined : box} className="sk-idea-note" rows={2} maxLength={2000} value={note}
                  onChange={e => onNote(e.target.value)}
                  placeholder="e.g. Use our brand colors, post it on Friday morning" />
      </label>
    </div>
  );
}

/** What to send when approving: the edited example only if it really changed. */
export function editedExample(example: string, draft: string): string | undefined {
  return example && draft.trim() && draft.trim() !== example.trim() ? draft.trim() : undefined;
}
