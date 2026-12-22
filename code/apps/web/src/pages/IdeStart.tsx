import { FormEvent, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowLeft, Cloud, Download, FolderOpen, Github, HardDrive, Laptop, Loader2, Plus, Search, X } from "lucide-react";
import { api, type Project } from "../lib/api";
import { canLinkFolders, isDesktopShell, linkFolder, linkedFolders, pickFolder, type LinkedFolder } from "../lib/desktop";
import { SakerMark } from "../components/SakerMark";
import { usePageTitle } from "../lib/pageTitle";

// Saker Code's editor starts here, like Cursor's welcome window: open a folder on this computer,
// clone a repository or start a new project, or pick up a recent one. Then the editor opens on it.

const RECENT_KEY = "saker_ide_recent";
export function rememberIdeProject(id: string) {
  try {
    const list = JSON.parse(localStorage.getItem(RECENT_KEY) || "[]") as string[];
    localStorage.setItem(RECENT_KEY, JSON.stringify([id, ...list.filter((x) => x !== id)].slice(0, 20)));
  } catch { /* storage unavailable */ }
}
function recentIds(): string[] {
  try { return JSON.parse(localStorage.getItem(RECENT_KEY) || "[]") as string[]; } catch { return []; }
}

type Panel = null | "clone" | "new";

export default function IdeStart() {
  usePageTitle("/app/ide", "Open a project · Saker Editor");
  const nav = useNavigate();
  const desktop = isDesktopShell();
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [linked, setLinked] = useState<LinkedFolder[]>([]);
  const [query, setQuery] = useState("");
  const [panel, setPanel] = useState<Panel>(null);
  const [repo, setRepo] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    void api.projects().then(setProjects).catch(() => setProjects([]));
    void linkedFolders().then(setLinked);
  }, []);

  const open = (id: string) => { rememberIdeProject(id); nav(`/app/ide/${id}`); };

  async function openFolder() {
    setError("");
    try {
      const path = await pickFolder("Open a folder in Saker");
      if (!path) return;
      setBusy("folder");
      const f = await linkFolder(path, async () => (await api.bridgePair()).code);
      if (!f.project_id) throw new Error("Couldn't open that folder.");
      open(f.project_id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }

  async function clone(e: FormEvent) {
    e.preventDefault();
    const r = repo.trim().replace(/\.git$/, "").replace(/^https?:\/\/github\.com\//i, "");
    if (!r) return;
    setError("");
    setBusy("clone");
    try {
      const res = await api.githubClone(r);
      open(res.project_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't clone that repository.");
    } finally {
      setBusy(null);
    }
  }

  async function create(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setError("");
    setBusy("new");
    try {
      const p = await api.createProject({ name: name.trim() });
      open(p.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't create the project.");
    } finally {
      setBusy(null);
    }
  }

  // Recent first (the ones you opened in the editor), then the rest, newest first.
  const list = useMemo(() => {
    const order = recentIds();
    const rank = (p: Project) => { const i = order.indexOf(p.id); return i < 0 ? 1000 : i; };
    const q = query.trim().toLowerCase();
    return (projects || [])
      .filter((p) => !p.parent_project_id)
      .filter((p) => !q || `${p.name} ${p.github_repo || ""} ${p.local_path || ""}`.toLowerCase().includes(q))
      .sort((a, b) => rank(a) - rank(b) || String(b.created_at).localeCompare(String(a.created_at)));
  }, [projects, query]);
  const online = new Set(linked.filter((l) => l.online && l.project_id).map((l) => l.project_id));
  const folderOk = desktop && canLinkFolders();

  return (
    <div className="ide-start">
      <header className="ide-start-bar">
        <button type="button" className="ide-start-back" onClick={() => nav("/app/chat")}><ArrowLeft size={15} />Back to chat</button>
        <span className="ide-start-title"><SakerMark size={16} />Saker Editor</span>
        <span />
      </header>
      <main className="ide-start-main">
        <div className="ide-start-hero">
          <SakerMark size={44} />
          <h1>Open a project</h1>
          <p>Edit, run and debug with the agent beside you.</p>
        </div>

        <div className="ide-start-actions">
          <button type="button" className="ide-start-tile" onClick={() => void openFolder()} disabled={!folderOk || busy !== null}
                  title={folderOk ? "Open a folder on this computer" : "Opening a folder on your computer needs Saker for desktop"}>
            {busy === "folder" ? <Loader2 size={20} className="spin" /> : <FolderOpen size={20} />}
            <strong>Open folder</strong>
            <span>{folderOk ? "A project on this computer" : "In Saker for desktop"}</span>
          </button>
          <button type="button" className={`ide-start-tile ${panel === "clone" ? "is-on" : ""}`} onClick={() => setPanel(panel === "clone" ? null : "clone")} disabled={busy !== null}>
            <Github size={20} />
            <strong>Clone repository</strong>
            <span>From GitHub</span>
          </button>
          <button type="button" className={`ide-start-tile ${panel === "new" ? "is-on" : ""}`} onClick={() => setPanel(panel === "new" ? null : "new")} disabled={busy !== null}>
            <Plus size={20} />
            <strong>New project</strong>
            <span>Start empty, in the cloud</span>
          </button>
        </div>

        {panel === "clone" && (
          <form className="ide-start-form" onSubmit={clone}>
            <Github size={16} aria-hidden />
            <input autoFocus value={repo} onChange={(e) => setRepo(e.target.value)} placeholder="owner/repo or https://github.com/owner/repo" aria-label="Repository" />
            <button type="submit" className="sk-btn-go" disabled={!repo.trim() || busy !== null}>{busy === "clone" ? "Cloning…" : "Clone"}</button>
            <button type="button" className="ide-start-x" aria-label="Cancel" onClick={() => setPanel(null)}><X size={15} /></button>
          </form>
        )}
        {panel === "new" && (
          <form className="ide-start-form" onSubmit={create}>
            <Plus size={16} aria-hidden />
            <input autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="Project name" aria-label="Project name" />
            <button type="submit" className="sk-btn-go" disabled={!name.trim() || busy !== null}>{busy === "new" ? "Creating…" : "Create"}</button>
            <button type="button" className="ide-start-x" aria-label="Cancel" onClick={() => setPanel(null)}><X size={15} /></button>
          </form>
        )}
        {error && <p className="ide-start-error" role="alert">{error}</p>}
        {!desktop && (
          <p className="ide-start-note"><Laptop size={14} />The editor runs in Saker for desktop, with your folders and a real terminal.
            <a href="/download"><Download size={13} />Download</a></p>
        )}

        <section className="ide-start-recent" aria-label="Recent projects">
          <div className="ide-start-recent-head">
            <h2>Recent</h2>
            {(projects?.length || 0) > 6 && (
              <label className="ide-start-search"><Search size={13} aria-hidden />
                <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search projects" aria-label="Search projects" />
              </label>
            )}
          </div>
          {projects === null ? <p className="ide-start-empty">Loading…</p>
            : list.length === 0 ? <p className="ide-start-empty">{query ? "No projects match." : "No projects yet. Open a folder, clone a repository or start a new one."}</p>
            : (
              <ul>
                {list.slice(0, 30).map((p) => {
                  const where = p.local_path ? "computer" : p.github_repo ? "repo" : "cloud";
                  return (
                    <li key={p.id}>
                      <button type="button" onClick={() => open(p.id)} title={p.local_path || p.github_repo || p.name}>
                        <span className="ide-start-ico" data-kind={where}>
                          {where === "computer" ? <HardDrive size={15} /> : where === "repo" ? <Github size={15} /> : <Cloud size={15} />}
                        </span>
                        <span className="ide-start-name">{p.name}</span>
                        <span className="ide-start-path">{p.local_path || p.github_repo || "Saker cloud"}</span>
                        {where === "computer" && <span className={`ide-start-dot ${online.has(p.id) ? "on" : ""}`} title={online.has(p.id) ? "Linked on this computer" : "Not open on this computer"} />}
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
        </section>
      </main>
    </div>
  );
}
