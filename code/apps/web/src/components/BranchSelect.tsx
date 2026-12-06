import { useEffect, useMemo, useRef, useState } from "react";
import { Check, GitBranch, Loader2 } from "lucide-react";
import { api, type Project } from "../lib/api";
import { friendlyError } from "../lib/friendlyError";

/** The branch the next task starts from, for repos cloned from GitHub (like Claude Code on the web). */
export default function BranchSelect({ project, onChanged }: { project: Project; onChanged?: (branch: string) => void }) {
  const [open, setOpen] = useState(false);
  const [branches, setBranches] = useState<string[] | null>(null);
  const [current, setCurrent] = useState(project.github_branch || project.default_branch);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => { setCurrent(project.github_branch || project.default_branch); setBranches(null); }, [project.id, project.github_branch, project.default_branch]);
  useEffect(() => {
    if (!open) return;
    setError("");
    if (branches === null) {
      void api.githubBranches(project.id)
        .then((r) => { setBranches(r.branches.map((b) => b.name)); if (r.current) setCurrent(r.current); })
        .catch((e) => { setBranches([]); setError(friendlyError(e)); });
    }
    const close = (e: MouseEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open, branches, project.id]);

  const shown = useMemo(() => {
    const s = q.trim().toLowerCase();
    return (branches || []).filter((b) => !s || b.toLowerCase().includes(s)).slice(0, 80);
  }, [branches, q]);

  async function pick(b: string) {
    if (b === current) { setOpen(false); return; }
    setBusy(b);
    setError("");
    try {
      await api.githubCheckout(project.id, b);
      setCurrent(b);
      onChanged?.(b);
      setOpen(false);
    } catch (e) {
      setError(friendlyError(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="sk-menu-anchor sk-branch" ref={root}>
      <button type="button" className="sk-mode sk-branch-btn" aria-haspopup="menu" aria-expanded={open} title="Branch the next task starts from"
              onClick={() => setOpen((v) => !v)}>
        <GitBranch size={14} /><span>{current}</span>
      </button>
      {open && (
        <div className="sk-menu sk-repo-menu" role="menu" aria-label="Branch">
          {(branches?.length || 0) > 8 && <input className="sk-model-search" placeholder="Search branches" value={q} onChange={(e) => setQ(e.target.value)} autoFocus />}
          <div className="sk-model-list">
            {branches === null && <p className="sk-muted" style={{ padding: "8px 10px" }}><Loader2 size={14} className="sk-spin" /> Loading branches…</p>}
            {shown.map((b) => (
              <button key={b} type="button" role="menuitemradio" aria-checked={b === current} disabled={!!busy} onClick={() => void pick(b)}>
                <GitBranch size={15} /><span>{b}{b === (project.default_branch || "main") && <small>Default branch</small>}</span>
                {busy === b ? <Loader2 size={14} className="sk-trail sk-spin" /> : b === current ? <Check size={14} className="sk-trail sk-model-on" /> : null}
              </button>
            ))}
          </div>
          {error && <p className="sk-form-error" style={{ padding: "6px 10px" }}>{error}</p>}
          <p className="sk-repo-empty">Agents put their changes on a new branch and open a pull request into this one.</p>
        </div>
      )}
    </div>
  );
}
