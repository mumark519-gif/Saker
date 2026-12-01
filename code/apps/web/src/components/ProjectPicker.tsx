import { useEffect, useMemo, useState } from "react";
import { api, type Project } from "../lib/api";

type Props = {
  open: boolean;
  onClose: () => void;
  onSelect: (project: Project) => void;
  title?: string;
};

/** Cursor-like project/repo picker for desktop IDE. */
export default function ProjectPicker({ open, onClose, onSelect, title = "Open project" }: Props) {
  const [projects, setProjects] = useState<Project[]>([]);
  const [q, setQ] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState("");

  useEffect(() => {
    if (!open) return;
    setQ("");
    void api
      .projects()
      .then(setProjects)
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load"));
  }, [open]);

  const filtered = useMemo(() => {
    const s = q.trim().toLowerCase();
    if (!s) return projects;
    return projects.filter(
      (p) => p.name.toLowerCase().includes(s) || (p.github_repo || "").toLowerCase().includes(s),
    );
  }, [projects, q]);

  if (!open) return null;

  async function create() {
    if (!name.trim()) return;
    setBusy(true);
    setError("");
    try {
      const p = await api.createProject({ name: name.trim() });
      setName("");
      onSelect(p);
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Create failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="kide-palette-backdrop project-picker-backdrop" onMouseDown={onClose}>
      <div className="kide-palette project-picker" onMouseDown={(e) => e.stopPropagation()}>
        <div className="project-picker-head">
          <strong>{title}</strong>
          <button type="button" className="ghost" onClick={onClose}>
            Esc
          </button>
        </div>
        <input
          autoFocus
          placeholder="Search projects or repos…"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        <div className="kide-palette-list">
          {filtered.length === 0 && <div className="app-cmdk-empty">No projects</div>}
          {filtered.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => {
                onSelect(p);
                onClose();
              }}
            >
              <span>{p.name}</span>
              <kbd>{p.github_repo || "local"}</kbd>
            </button>
          ))}
        </div>
        <div className="project-picker-create">
          <input
            placeholder="New project name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void create();
            }}
          />
          <button type="button" className="primary" disabled={busy || !name.trim()} onClick={() => void create()}>
            Create
          </button>
        </div>
        {error ? <p className="error" style={{ padding: "0 0.75rem 0.75rem" }}>{error}</p> : null}
      </div>
    </div>
  );
}
