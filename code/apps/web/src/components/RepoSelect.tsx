import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Check, ChevronDown, Copy, Plus, FolderGit2, FolderPlus, FolderUp, Github, GitBranch, Laptop, Loader2, Lock, Search, X } from "lucide-react";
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
  /** "add": a primary "Add project" button with only the ways to add one (Projects page). */
  variant?: "picker" | "add";
};

type GhRepo = { full_name: string; default_branch: string; private: boolean };

/** The repo you're working in, picked right from the message bar — like Codex and Claude Code on the web. */
export default function RepoSelect({ projects, projectId, onSelect, onCreated, autoOpenClone, variant = "picker" }: Props) {
  const adding = variant === "add";
  const [open, setOpen] = useState(false);
  const [dialog, setDialog] = useState<false | "clone" | "new" | "connect">(autoOpenClone ? "clone" : false);
  const [online, setOnline] = useState<Record<string, boolean>>({});
  const [upload, setUpload] = useState<null | { done: number; total: number; error?: string }>(null);
  const folderInput = useRef<HTMLInputElement>(null);
  const [q, setQ] = useState("");
  const root = useRef<HTMLDivElement>(null);
  const current = projects.find((p) => p.id === projectId);

  useEffect(() => { if (autoOpenClone) setDialog("clone"); }, [autoOpenClone]);
  // "Runs on → Your computer" in the message bar opens the same Connect a folder dialog.
  useEffect(() => {
    if (adding) return;
    const openConnect = () => setDialog("connect");
    window.addEventListener("saker:connect-computer", openConnect);
    return () => window.removeEventListener("saker:connect-computer", openConnect);
  }, [adding]);

  // Which folders on the person's computer are connected right now.
  const hasLocal = projects.some((p) => p.local_path);
  useEffect(() => {
    if (!hasLocal) return;
    let live = true;
    const load = () => api.bridgeProjects().then((r) => live && setOnline(Object.fromEntries(r.projects.map((p) => [p.id, p.online])))).catch(() => undefined);
    void load();
    const t = window.setInterval(load, 15000);
    return () => { live = false; window.clearInterval(t); };
  }, [hasLocal, open]);

  async function uploadFolder(list: FileList | null) {
    if (!list || list.length === 0) return;
    const skip = /(^|\/)(\.git|node_modules|\.venv|venv|__pycache__|dist|build|\.next)(\/|$)/;
    const items = Array.from(list)
      .map((file) => ({ file, path: (file as File & { webkitRelativePath?: string }).webkitRelativePath || file.name }))
      .filter((it) => !skip.test(it.path) && it.file.size <= 5 * 1024 * 1024 && !it.path.endsWith(".DS_Store"));
    if (items.length === 0) { setUpload({ done: 0, total: 0, error: "That folder has no files Saker can use." }); return; }
    const top = items[0].path.split("/")[0] || "My folder";
    const strip = (p: string) => (p.startsWith(`${top}/`) ? p.slice(top.length + 1) : p);
    setUpload({ done: 0, total: items.length });
    try {
      const project = await api.createProject({ name: top });
      let done = 0;
      let batch: typeof items = [];
      let bytes = 0;
      const send = async () => {
        if (!batch.length) return;
        await api.importFiles(project.id, batch.map((it) => ({ file: it.file, path: strip(it.path) })));
        done += batch.length;
        setUpload({ done, total: items.length });
        batch = []; bytes = 0;
      };
      for (const it of items) {
        if (batch.length >= 100 || bytes + it.file.size > 20 * 1024 * 1024) await send();
        batch.push(it); bytes += it.file.size;
      }
      await send();
      await onCreated({ id: project.id });
      onSelect(project.id);
      setUpload(null);
    } catch (e) {
      setUpload({ done: 0, total: items.length, error: friendlyError(e) });
    }
  }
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
      {adding ? (
        <button type="button" className="set-btn set-btn-primary" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          <Plus size={14} />Add project<ChevronDown size={13} />
        </button>
      ) : (
      <button type="button" className="sk-mode sk-repo-btn" aria-haspopup="menu" aria-expanded={open} data-empty={!current || undefined}
              title={current?.github_repo ? `${current.github_repo} · ${current.github_branch || current.default_branch}` : "Choose a repository"}
              onClick={() => setOpen((v) => !v)}>
        {current?.local_path ? <Laptop size={14} /> : current?.github_repo ? <Github size={14} /> : <FolderGit2 size={14} />}
        <span>{current ? current.name : "Start from scratch"}</span>
        {current?.local_path && <i className="sk-repo-dot" data-on={online[current.id] || undefined} aria-label={online[current.id] ? "Connected" : "Not connected"} />}
        <ChevronDown size={13} />
      </button>
      )}
      {open && (
        <div className={`sk-menu sk-repo-menu ${adding ? "sk-menu-right sk-menu-down" : ""}`} role="menu" aria-label="Repository">
          {!adding && <>
          <input className="sk-model-search" placeholder="Search" aria-label="Search projects and repositories" value={q} onChange={(e) => setQ(e.target.value)} autoFocus />
          {!q && (
            <button type="button" role="menuitem" onClick={() => { setOpen(false); setDialog("new"); }}>
              <Plus size={15} /><span>Start from scratch<small>A new, empty project on Saker's cloud computer</small></span>
            </button>
          )}
          <div className="sk-model-list">
            {list.map((p) => (
              <button key={p.id} type="button" role="menuitemradio" aria-checked={p.id === projectId}
                      onClick={() => { onSelect(p.id); setOpen(false); }}>
                {p.local_path ? <Laptop size={15} /> : p.github_repo ? <Github size={15} /> : <FolderGit2 size={15} />}
                <span>{p.name}<small>{p.local_path ? (online[p.id] ? "On your computer · connected" : "On your computer · not connected")
                  : p.github_repo ? `${p.github_repo} · ${p.github_branch || p.default_branch}` : "Saker workspace"}</small></span>
                {p.id === projectId && <Check size={14} className="sk-trail sk-model-on" />}
              </button>
            ))}
            {list.length === 0 && <p className="sk-repo-empty">{projects.length ? "No matches" : "No repositories yet"}</p>}
          </div>
          <hr />
          </>}
          <button type="button" role="menuitem" onClick={() => { setOpen(false); setDialog("clone"); }}>
            <Github size={15} /><span>Clone from GitHub<small>Any public repo, or your private ones</small></span>
          </button>
          <button type="button" role="menuitem" onClick={() => { setOpen(false); setDialog("connect"); }}>
            <Laptop size={15} /><span>Connect your computer<small>Work in a folder on your own machine</small></span>
          </button>
          <button type="button" role="menuitem" onClick={() => { setOpen(false); folderInput.current?.click(); }}>
            <FolderUp size={15} /><span>Upload a folder<small>Copy a folder from this device</small></span>
          </button>
          {adding && (
            <button type="button" role="menuitem" onClick={() => { setOpen(false); setDialog("new"); }}>
              <FolderPlus size={15} /><span>New empty project</span>
            </button>
          )}
        </div>
      )}
      {dialog === "clone" && <CloneDialog onClose={() => setDialog(false)} onDone={async (id) => { await onCreated({ id }); onSelect(id); setDialog(false); }} />}
      <input ref={folderInput} type="file" hidden multiple
             {...({ webkitdirectory: "", directory: "" } as Record<string, string>)}
             onChange={(e) => { void uploadFolder(e.target.files); e.target.value = ""; }} />
      {upload && (
        <Modal title="Upload a folder" onClose={() => { if (upload.error || upload.done >= upload.total) setUpload(null); }}>
          {upload.error ? <p className="sk-form-error" role="alert">{upload.error}</p> : (
            <div className="sk-upload">
              <p className="sk-muted"><Loader2 size={14} className="sk-spin" /> Uploading {upload.done} of {upload.total} files…</p>
              <div className="sk-progress"><i style={{ width: `${upload.total ? (upload.done / upload.total) * 100 : 0}%` }} /></div>
            </div>
          )}
        </Modal>
      )}
      {dialog === "connect" && <ConnectDialog onClose={() => setDialog(false)} onDone={async (id) => { await onCreated({ id }); onSelect(id); setDialog(false); }} />}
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


/** Saker Connect: one command on the person's computer, and Saker can work in that folder. */
function ConnectDialog({ onClose, onDone }: { onClose: () => void; onDone: (projectId: string) => void | Promise<void> }) {
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [os, setOs] = useState<"unix" | "windows">(() => (/windows/i.test(navigator.userAgent) ? "windows" : "unix"));
  const [copied, setCopied] = useState(false);
  const origin = window.location.origin;
  const phone = typeof window !== "undefined" && window.matchMedia?.("(max-width: 700px) and (pointer: coarse)").matches;

  useEffect(() => {
    void api.bridgePair().then((r) => setCode(r.code)).catch((e) => setError(friendlyError(e)));
  }, []);

  // Wait for the computer to come online, then open that folder.
  useEffect(() => {
    if (!code) return;
    let live = true;
    let before: Record<string, boolean> | null = null;
    const check = async () => {
      try {
        const r = await api.bridgeProjects();
        const now = Object.fromEntries(r.projects.map((p) => [p.id, p.online]));
        if (before) {
          const fresh = r.projects.find((p) => p.online && !before![p.id]);
          if (fresh && live) { await onDone(fresh.id); return; }
        }
        before = now;
      } catch { /* keep waiting */ }
    };
    void check();
    const t = window.setInterval(() => void check(), 2000);
    return () => { live = false; window.clearInterval(t); };
  }, [code, onDone]);

  const command = !code ? "" : os === "windows"
    ? `curl.exe -fsSL ${origin}/saker-connect.mjs -o $env:TEMP\\saker-connect.mjs; node $env:TEMP\\saker-connect.mjs --server ${origin} ${code}`
    : `curl -fsSL ${origin}/saker-connect.mjs -o /tmp/saker-connect.mjs && node /tmp/saker-connect.mjs --server ${origin} ${code}`;

  async function copy() {
    try { await navigator.clipboard.writeText(command); setCopied(true); window.setTimeout(() => setCopied(false), 1600); } catch { /* select manually */ }
  }

  return (
    <Modal title="Connect your computer" onClose={onClose}>
      <div className="sk-connect">
        <p className="sk-connect-lead">Saker will work in a folder on your computer: read and edit its files and run commands there, and nowhere else. You see every action in the window, and Ctrl+C disconnects.</p>
        {phone && <p className="sk-connect-note">Do this on the computer that has your files. This page will update on its own.</p>}
        <ol className="sk-connect-steps">
          <li>Open a terminal in your project folder.</li>
          <li>
            Run this command. It needs <a href="https://nodejs.org" target="_blank" rel="noreferrer">Node.js 22</a> or newer.
            <div className="sk-seg" role="tablist" aria-label="Your computer">
              <button type="button" role="tab" aria-selected={os === "unix"} onClick={() => setOs("unix")}>Mac or Linux</button>
              <button type="button" role="tab" aria-selected={os === "windows"} onClick={() => setOs("windows")}>Windows</button>
            </div>
            <div className="sk-cmd">
              <code>{command || "Getting your code…"}</code>
              <button type="button" className="sk-icon-btn" aria-label="Copy command" disabled={!command} onClick={() => void copy()}>
                {copied ? <Check size={15} /> : <Copy size={15} />}
              </button>
            </div>
          </li>
          <li>Come back here. Saker opens the folder as soon as it connects.</li>
        </ol>
        {error ? <p className="sk-form-error" role="alert">{error}</p> : (
          <p className="sk-muted"><Loader2 size={14} className="sk-spin" /> Waiting for your computer… The code works once and expires in 10 minutes.</p>
        )}
      </div>
    </Modal>
  );
}
