import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown, FolderInput, Link2, Pencil, Star, Trash2 } from "lucide-react";
import { workApi, type Job, type Project } from "./api";
import { useConfirm } from "./useConfirm";

/** The task's title in its header, like a Claude chat's: click it to star, rename, move to a project or delete.
 *  Share copies a link to a read-only copy of the conversation. */
export default function TaskTitleMenu({ job, onChange, share }: { job: Job; onChange: () => void; share: () => Promise<string | null> }) {
  const [open, setOpen] = useState(false);
  const [renaming, setRenaming] = useState(false);
  const [title, setTitle] = useState(job.title || job.goal);
  const [starred, setStarred] = useState(Boolean(job.starred));
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [moving, setMoving] = useState(false);
  const [copied, setCopied] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const { confirm, element } = useConfirm();

  useEffect(() => { setTitle(job.title || job.goal); setStarred(Boolean(job.starred)); }, [job.id, job.title, job.goal, job.starred]);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!root.current?.contains(e.target as Node)) { setOpen(false); setMoving(false); } };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") { setOpen(false); setMoving(false); } };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);

  async function rename() {
    const next = title.trim();
    setRenaming(false);
    if (!next || next === (job.title || job.goal)) { setTitle(job.title || job.goal); return; }
    try { await workApi.renameJob(job.id, next); onChange(); } catch { setTitle(job.title || job.goal); }
  }
  async function star() {
    setOpen(false); setStarred(s => !s);
    try { await workApi.starJob(job.id, !starred); onChange(); } catch { setStarred(starred); }
  }
  async function move(projectId: string) {
    setOpen(false); setMoving(false);
    await workApi.moveJob(job.id, projectId).catch(() => undefined);
    onChange();
  }
  async function remove() {
    setOpen(false);
    if (!(await confirm("Delete this task?", { body: "Its conversation and history are deleted. Files it made stay in your library.", confirmLabel: "Delete", danger: true }))) return;
    await workApi.deleteJob(job.id);
    onChange();
    window.location.hash = "#/";
  }
  async function copyLink() {
    const url = await share();
    if (!url) return;
    try { await navigator.clipboard.writeText(url); } catch { /* the link is still made */ }
    setCopied(true); window.setTimeout(() => setCopied(false), 1800);
  }

  return (
    <div className="sk-title-menu" ref={root}>
      {renaming ? (
        <input className="sk-title-input" value={title} autoFocus maxLength={200} aria-label="Task name"
               onChange={e => setTitle(e.target.value)} onBlur={() => void rename()}
               onKeyDown={e => { if (e.key === "Enter") void rename(); if (e.key === "Escape") { setTitle(job.title || job.goal); setRenaming(false); } }} />
      ) : (
        <button type="button" className="sk-title-btn" aria-haspopup="menu" aria-expanded={open} title={job.goal}
                onClick={() => { setOpen(o => !o); setMoving(false); }}>
          {starred && <Star size={14} className="sk-title-star" aria-label="Starred" />}
          <h1>{title}</h1>
          <ChevronDown size={15} aria-hidden />
        </button>
      )}
      {open && (
        <div className="sk-menu sk-title-pop" role="menu">
          {!moving ? <>
            <button type="button" role="menuitem" onClick={() => void star()}><Star size={15} />{starred ? "Unstar" : "Star"}</button>
            <button type="button" role="menuitem" onClick={() => { setOpen(false); setRenaming(true); }}><Pencil size={15} />Rename</button>
            <button type="button" role="menuitem" onClick={() => { setMoving(true); if (!projects) void workApi.projects().then(setProjects).catch(() => setProjects([])); }}>
              <FolderInput size={15} />Move to project</button>
            <hr />
            <button type="button" role="menuitem" className="sk-menu-danger" onClick={() => void remove()}><Trash2 size={15} />Delete</button>
          </> : <>
            <p className="sk-menu-head">Move to project</p>
            {projects === null ? <p className="sk-menu-head">Loading…</p> : projects.map(p => (
              <button key={p.id} type="button" role="menuitemradio" aria-checked={p.id === job.project_id} onClick={() => void move(p.id)}>
                <FolderInput size={15} />{p.name}{p.id === job.project_id && <Check size={14} className="sk-trail" />}
              </button>
            ))}
          </>}
        </div>
      )}
      <button type="button" className="fw-btn fw-btn-quiet sk-share-btn" onClick={() => void copyLink()} title="Copy a link to a read-only copy of this task">
        {copied ? <Check size={14} aria-hidden /> : <Link2 size={14} aria-hidden />}<span className="sk-run-word">{copied ? "Link copied" : "Share"}</span>
      </button>
      {element}
    </div>
  );
}
