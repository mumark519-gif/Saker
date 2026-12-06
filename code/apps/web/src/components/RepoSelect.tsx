import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Check, ChevronDown, FolderGit2, FolderPlus, Github, GitBranch, Loader2, Lock, Search, X } from "lucide-react";
import { api, type Project } from "../lib/api";
import { friendlyError } from "../lib/friendlyError";

type Props = {
  projects: Project[];
  projectId: string;
  onSelect: (projectId: string) => void;
  /** Called after a clone or a new project so the parent can reload its list. */
  onCreated: (project: { id: string }) => void | Promise<void>;
  /** Open the clone dialog right away (e.g. coming back from connecting GitHub). */
  autoOpenClone?: boolean | number;
};

type GhRepo = { full_name: string; default_branch: string; private: boolean };

/** The repo you're working in, picked right from the message bar — like Codex and Claude Code on the web. */
export default function RepoSelect({ projects, projectId, onSelect, onCreated, autoOpenClone }: Props) {
  const [open, setOpen] = useState(false);
  const [dialog, setDialog] = useState<false | "clone" | "new">(autoOpenClone ? "clone" : false);
  const [q, setQ] = useState("");
  const root = useRef<HTMLDivElement>(null);
  const current = projects.find((p) => p.id === projectId);

  useEffect(() => { if (autoOpenClone) setDialog("clone"); }, [autoOpenClone]);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);

  const list = useMemo(() => {
    const s = q.trim().toLowerCase();
    return s ? projects.filter((p) => p.name.toLowerCase().includes(s) || (p.github_repo || "").toLowerCase().includes(s)) : projects;
  }, [projects, q]);

  return (
    <div className="sk-menu-anchor sk-repo" ref={root}>
      <button type="button" className="sk-mode sk-repo-btn" aria-haspopup="menu" aria-expanded={open}
              title={current?.github_repo ? `${current.github_repo} · ${current.github_branch || current.default_branch}` : "Choose a repository"}
              onClick={() => setOpen((v) => !v)}>
        {current?.github_repo ? <Github size={14} /> : <FolderGit2 size={14} />}
        <span>{current ? current.name : "Choose repo"}</span>
        <ChevronDown size={13} />
      </button>
      {open && (
        <div className="sk-menu sk-repo-menu" role="menu" aria-label="Repository">
          {projects.length > 6 && (
            <input className="sk-model-search" placeholder="Search repositories" value={q} onChange={(e) => setQ(e.target.value)} autoFocus />
          )}
          <div className="sk-model-list">
            {list.map((p) => (
              <button key={p.id} type="button" role="menuitemradio" aria-checked={p.id === projectId}
                      onClick={() => { onSelect(p.id); setOpen(false); }}>
                {p.github_repo ? <Github size={15} /> : <FolderGit2 size={15} />}
                <span>{p.name}<small>{p.github_repo ? `${p.github_repo} · ${p.github_branch || p.default_branch}` : "Saker workspace"}</small></span>
                {p.id === projectId && <Check size={14} className="sk-trail sk-model-on" />}
              </button>
            ))}
            {list.length === 0 && <p className="sk-repo-empty">{projects.length ? "No matches" : "No repositories yet"}</p>}
          </div>
          <hr />
          <button type="button" role="menuitem" onClick={() => { setOpen(false); setDialog("clone"); }}>
            <Github size={15} /><span>Clone from GitHub<small>Any public repo, or your private ones</small></span>
          </button>
          <button type="button" role="menuitem" onClick={() => { setOpen(false); setDialog("new"); }}>
            <FolderPlus size={15} /><span>New empty project</span>
          </button>
        </div>
      )}
      {dialog === "clone" && <CloneDialog onClose={() => setDialog(false)} onDone={async (id) => { await onCreated({ id }); onSelect(id); setDialog(false); }} />}
      {dialog === "new" && <NewProjectDialog onClose={() => setDialog(false)} onDone={async (id) => { await onCreated({ id }); onSelect(id); setDialog(false); }} />}
    </div>
  );
}

function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [onClose]);
  // Rendered at the page root so the dialog's form isn't nested inside the message bar's form.
  return createPortal(
    <div className="sk-modal-backdrop" onMouseDown={onClose}>
      <div className="sk-modal" role="dialog" aria-modal="true" aria-label={title} onMouseDown={(e) => e.stopPropagation()}>
        <div className="sk-modal-head">
          <h2>{title}</h2>
          <button type="button" className="sk-icon-btn" aria-label="Close" onClick={onClose}><X size={17} /></button>
        </div>
        {children}
      </div>
    </div>,
    document.body,
  );
}

function CloneDialog({ onClose, onDone }: { onClose: () => void; onDone: (projectId: string) => void | Promise<void> }) {
  const [repo, setRepo] = useState("");
  const [branch, setBranch] = useState("");
  const [showBranch, setShowBranch] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [gh, setGh] = useState<{ connected?: boolean; oauth_configured?: boolean; login?: string } | null>(null);
  const [repos, setRepos] = useState<GhRepo[] | null>(null);
  const [q, setQ] = useState("");

  useEffect(() => {
    void api.githubStatus().then((s) => {
      setGh(s as typeof gh);
      if ((s as { connected?: boolean }).connected) void api.githubRepos().then((r) => setRepos(r.repos)).catch(() => setRepos([]));
    }).catch(() => setGh(null));
  }, []);

  const shown = useMemo(() => {
    const s = q.trim().toLowerCase();
    return (repos || []).filter((r) => !s || r.full_name.toLowerCase().includes(s)).slice(0, 50);
  }, [repos, q]);

  async function clone(target: string, br?: string) {
    if (!target.trim() || busy) return;
    setBusy(true);
    setError("");
    try {
      const res = await api.githubClone(target.trim(), br?.trim() || undefined);
      await onDone(res.project_id);
    } catch (e) {
      setError(friendlyError(e));
      setBusy(false);
    }
  }

  function connect() {
    try { sessionStorage.setItem("saker_after_github", window.location.pathname + window.location.search.replace(/[?&]repo=pick/, "")); } catch { /* storage unavailable */ }
    void api.githubConnect().then((r) => { window.location.href = r.authorize_url; }).catch((e) => setError(friendlyError(e)));
  }

  return (
    <Modal title="Clone a repository" onClose={onClose}>
      <form className="sk-clone-form" onSubmit={(e: FormEvent) => { e.preventDefault(); void clone(repo, branch); }}>
        <label htmlFor="sk-clone-repo">GitHub repository</label>
        <div className="sk-clone-row">
          <input id="sk-clone-repo" autoFocus placeholder="owner/name or https://github.com/owner/name" value={repo}
                 onChange={(e) => setRepo(e.target.value)} disabled={busy} autoComplete="off" spellCheck={false} />
          <button type="submit" className="sk-btn sk-btn-primary" disabled={busy || !repo.trim()}>
            {busy ? <><Loader2 size={15} className="sk-spin" /> Cloning…</> : "Clone"}
          </button>
        </div>
        {showBranch ? (
          <div className="sk-clone-branch"><GitBranch size={14} />
            <input placeholder="Branch (leave empty for the default)" value={branch} onChange={(e) => setBranch(e.target.value)} disabled={busy} />
          </div>
        ) : (
          <button type="button" className="sk-link" onClick={() => setShowBranch(true)}><GitBranch size={13} /> Choose a branch</button>
        )}
        {error && <p className="sk-form-error" role="alert">{error}</p>}
        {busy && <p className="sk-muted">Large repositories can take a minute.</p>}
      </form>

      <div className="sk-clone-yours">
        {gh?.connected ? (
          <>
            <div className="sk-clone-yours-head"><span>Your repositories{gh.login ? ` · ${gh.login}` : ""}</span></div>
            <div className="sk-clone-search"><Search size={14} /><input placeholder="Search" value={q} onChange={(e) => setQ(e.target.value)} /></div>
            <div className="sk-clone-list">
              {repos === null && <p className="sk-muted"><Loader2 size={14} className="sk-spin" /> Loading…</p>}
              {repos && shown.length === 0 && <p className="sk-muted">No repositories found.</p>}
              {shown.map((r) => (
                <button key={r.full_name} type="button" disabled={busy} onClick={() => void clone(r.full_name, r.default_branch)}>
                  <Github size={15} /><span>{r.full_name}</span>{r.private && <Lock size={12} aria-label="Private" />}
                </button>
              ))}
            </div>
          </>
        ) : gh?.oauth_configured ? (
          <div className="sk-clone-connect">
            <p>Connect GitHub to clone private repositories and open pull requests.</p>
            <button type="button" className="sk-btn" onClick={connect}><Github size={15} /> Connect GitHub</button>
          </div>
        ) : null}
      </div>
    </Modal>
  );
}

function NewProjectDialog({ onClose, onDone }: { onClose: () => void; onDone: (projectId: string) => void | Promise<void> }) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function create(e: FormEvent) {
    e.preventDefault();
    if (!name.trim() || busy) return;
    setBusy(true);
    try {
      const p = await api.createProject({ name: name.trim() });
      await onDone(p.id);
    } catch (err) {
      setError(friendlyError(err));
      setBusy(false);
    }
  }
  return (
    <Modal title="New project" onClose={onClose}>
      <form className="sk-clone-form" onSubmit={create}>
        <label htmlFor="sk-new-name">Name</label>
        <div className="sk-clone-row">
          <input id="sk-new-name" autoFocus placeholder="my-app" value={name} onChange={(e) => setName(e.target.value)} disabled={busy} />
          <button type="submit" className="sk-btn sk-btn-primary" disabled={busy || !name.trim()}>{busy ? "Creating…" : "Create"}</button>
        </div>
        {error && <p className="sk-form-error" role="alert">{error}</p>}
      </form>
    </Modal>
  );
}
