import { useRef, useState } from "react";
import { deleteProject } from "../lib/api";
import ConfirmDialog from "./ConfirmDialog";

export default function ProjectDeleteButton({ project, onDeleted }: {
  project: { id: string; name: string };
  onDeleted: (id: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pending = useRef(false);

  async function remove() {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError(null);
    try {
      await deleteProject(project.id);
    } catch {
      setError("Project could not be deleted. Try again when your connection is available.");
      return;
    } finally {
      pending.current = false;
      setBusy(false);
    }
    setOpen(false);
    onDeleted(project.id);
  }

  return <>
    <button type="button" className="ghost-button" aria-label={`Delete project ${project.name}`} onClick={() => { setError(null); setOpen(true); }}>Delete</button>
    {open && <ConfirmDialog
      title={`Delete ${project.name}?`}
      description="This permanently removes the project, its Code files and workspace, and its Work missions and run history. Chats, uploaded documents, saved artifacts and research are kept outside the project. This cannot be undone."
      confirmLabel="Delete project"
      busy={busy}
      error={error}
      onConfirm={() => { void remove(); }}
      onCancel={() => { if (!pending.current) setOpen(false); }}
    />}
  </>;
}
