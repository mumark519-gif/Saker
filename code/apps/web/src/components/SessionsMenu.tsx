import { useEffect, useRef, useState } from "react";
import { Check, Layers, Loader2, Plus } from "lucide-react";
import { api, type ParallelSession, type Project } from "../lib/api";
import { friendlyError } from "../lib/friendlyError";

/** Parallel sessions, like Claude Code's worktrees: copies of the project on their own branch, so several agents
 *  work at once without touching each other's files. Each one opens its own pull request. */
export default function SessionsMenu({ project, projects, onPick, onCreated }: {
  project: Project; projects: Project[]; onPick: (projectId: string) => void; onCreated: () => Promise<void> | void;
}) {
  const main = project.parent_project_id ? projects.find((p) => p.id === project.parent_project_id) ?? project : project;
  const [open, setOpen] = useState(false);
  const [sessions, setSessions] = useState<ParallelSession[] | null>(null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => { setSessions(null); }, [main.id]);
  useEffect(() => {
    if (!open) return;
    setError("");
    void api.parallelSessions(main.id).then(setSessions).catch((e) => { setSessions([]); setError(friendlyError(e)); });
    const close = (e: MouseEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open, main.id]);

  async function start() {
    setBusy(true); setError("");
    try {
      const made = await api.startParallelSession(main.id, name.trim());
      await onCreated();
      onPick(made.id);
      setName(""); setOpen(false);
    } catch (e) { setError(friendlyError(e)); }
    finally { setBusy(false); }
  }

  const count = sessions?.length ?? 0;
  const short = (n: string) => (n.startsWith(`${main.name} · `) ? n.slice(main.name.length + 3) : n);
  return (
    <div className="sk-menu-anchor sk-branch" ref={root}>
      <button type="button" className="sk-mode sk-branch-btn" aria-haspopup="menu" aria-expanded={open}
              title="Parallel sessions: several agents at once, each on its own branch" onClick={() => setOpen((v) => !v)}>
        <Layers size={14} /><span>{project.parent_project_id ? short(project.name) : "Main"}</span>
      </button>
      {open && (
        <div className="sk-menu sk-repo-menu" role="menu" aria-label="Parallel sessions">
          <div className="sk-model-list">
            <button type="button" role="menuitemradio" aria-checked={project.id === main.id} onClick={() => { onPick(main.id); setOpen(false); }}>
              <Layers size={15} /><span>Main<small>{main.github_branch || main.default_branch}</small></span>
              {project.id === main.id && <Check size={14} className="sk-trail sk-model-on" />}
            </button>
            {sessions === null && <p className="sk-muted" style={{ padding: "8px 10px" }}><Loader2 size={14} className="sk-spin" /> Loading sessions…</p>}
            {sessions?.map((s) => (
              <button key={s.id} type="button" role="menuitemradio" aria-checked={s.id === project.id} onClick={() => { onPick(s.id); setOpen(false); }}>
                <span className="sk-session-dot" data-running={s.running || undefined} aria-hidden="true" />
                <span>{short(s.name)}<small>{[s.running ? "Agent working" : null, s.branch,
                  s.changed_files ? `${s.changed_files} changed file${s.changed_files === 1 ? "" : "s"}` : "No changes yet"].filter(Boolean).join(" · ")}</small></span>
                {s.id === project.id && <Check size={14} className="sk-trail sk-model-on" />}
              </button>
            ))}
          </div>
          <form className="sk-session-new" onSubmit={(e) => { e.preventDefault(); void start(); }}>
            <label className="sk-visually-hidden" htmlFor="sk-session-name">New session name</label>
            <input id="sk-session-name" className="sk-model-search" placeholder="New session, e.g. Dark mode" value={name}
                   onChange={(e) => setName(e.target.value)} maxLength={80} />
            <button type="submit" className="sk-btn sk-btn-primary" disabled={busy}>
              {busy ? <Loader2 size={14} className="sk-spin" /> : <Plus size={14} />}Start</button>
          </form>
          {error && <p className="sk-form-error" style={{ padding: "6px 10px" }}>{error}</p>}
          <p className="sk-repo-empty">{count ? `${count} parallel session${count === 1 ? "" : "s"}. ` : ""}Each session is a copy of the project on its own branch, so agents can work at the same time. Open a pull request from each one when it's ready.</p>
        </div>
      )}
    </div>
  );
}
