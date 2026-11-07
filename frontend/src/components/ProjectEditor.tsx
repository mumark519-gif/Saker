import { useEffect, useId, useRef, useState } from "react";
import { updateProject, type Project } from "../lib/api";

export default function ProjectEditor({ project, onSaved }: { project: Project; onSaved: (project: Project) => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(project.name);
  const [description, setDescription] = useState(project.description);
  const [instructions, setInstructions] = useState(project.instructions);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pending = useRef(false);
  const toggle = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  const id = useId();
  useEffect(() => {
    if (!open && wasOpen.current) toggle.current?.focus();
    wasOpen.current = open;
  }, [open]);
  function close() { if (!pending.current) setOpen(false); }
  return <div className="project-editor">
    <button ref={toggle} type="button" className="soft-button" disabled={busy} aria-label={`${open ? "Close editor for" : "Edit project"} ${project.name}`} aria-expanded={open} aria-controls={open ? id : undefined} onClick={() => {
      if (open) { close(); return; }
      setName(project.name); setDescription(project.description); setInstructions(project.instructions); setError(null); setOpen(true);
    }}>{open ? "Close editor" : "Edit project"}</button>
    {open && <form id={id} aria-label={`Edit ${project.name}`} aria-busy={busy} onKeyDown={event => { if (event.key === "Escape") { event.stopPropagation(); close(); } }} onSubmit={async event => {
      event.preventDefault();
      if (!name.trim() || pending.current) return;
      pending.current = true; setBusy(true); setError(null);
      try {
        const saved = await updateProject(project.id, { name: name.trim(), description, instructions });
        onSaved(saved); setOpen(false);
      } catch { setError("Project could not be saved. Your edits are preserved; try again."); }
      finally { pending.current = false; setBusy(false); }
    }}>
      <label>Name<input value={name} maxLength={120} autoFocus disabled={busy} onChange={event => setName(event.target.value)} /></label>
      <label>Description<textarea value={description} rows={2} disabled={busy} onChange={event => setDescription(event.target.value)} /></label>
      <label>Project instructions<textarea value={instructions} rows={5} disabled={busy} onChange={event => setInstructions(event.target.value)} /></label>
      <p>Saved instructions provide context for Falcon work associated with this project. They do not grant tool permissions.</p>
      {error && <p role="alert" className="finance-error">{error}</p>}
      <div><button type="submit" className="primary-button" disabled={busy || !name.trim()}>{busy ? "Saving…" : "Save project"}</button><button type="button" className="soft-button" disabled={busy} onClick={close}>Cancel</button></div>
    </form>}
  </div>;
}
