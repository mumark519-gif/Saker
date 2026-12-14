import { useEffect, useState } from "react";
import { ArrowLeft, FolderClosed, Plus, Search } from "lucide-react";
import { when, workApi, type Job, type Project } from "./api";
import CarePanel from "./CarePanel";
import FilesView from "./FilesView";
import SignedInSites from "./SignedInSites";
import { JobList } from "./Home";

// Projects, like Claude's: a grid of projects; each opens a page with its tasks on the left and what Saker knows
// about it (instructions, files) on the right. The project you open is where new tasks go.
export default function Projects({ active, onActive }: { active: Project; onActive: (p: Project) => void }) {
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [viewing, setViewing] = useState<string | null>(() => sessionStorage.getItem("saker_project_view"));
  const [query, setQuery] = useState("");
  const [making, setMaking] = useState(false);
  const [name, setName] = useState("");
  const [about, setAbout] = useState("");
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = () => workApi.projects().then(setProjects).catch(e => setError(e instanceof Error ? e.message : "Couldn't load projects."));
  useEffect(() => { void load(); workApi.jobs().then(setJobs).catch(() => undefined); }, []);
  useEffect(() => { try { viewing ? sessionStorage.setItem("saker_project_view", viewing) : sessionStorage.removeItem("saker_project_view"); } catch { /* fine */ } }, [viewing]);

  async function create() {
    if (!name.trim()) return;
    setCreating(true); setError(null);
    try {
      let project = await workApi.createProject(name.trim());
      if (about.trim()) project = await workApi.updateProject(project.id, { description: about.trim() });
      setName(""); setAbout(""); setMaking(false); onActive(project); setViewing(project.id); await load();
    } catch (e) { setError(e instanceof Error ? e.message : "Couldn't create the project."); }
    finally { setCreating(false); }
  }

  const lastUsed = (id: string) => jobs.filter(j => j.project_id === id).map(j => j.updated_at || j.created_at || "").sort().pop() || "";
  const list = (projects ?? [])
    .filter(p => !query.trim() || `${p.name} ${p.description}`.toLowerCase().includes(query.trim().toLowerCase()))
    .sort((a, b) => lastUsed(b.id).localeCompare(lastUsed(a.id)));
  const open = (projects ?? []).find(p => p.id === viewing);

  if (open) {
    const tasks = jobs.filter(j => j.project_id === open.id);
    const isActive = open.id === active.id;
    return (
      <div className="fw-page sk-project-page">
        <button type="button" className="sk-back" onClick={() => setViewing(null)}><ArrowLeft size={15} aria-hidden />All projects</button>
        <header className="sk-project-head">
          <div>
            <h1>{open.name}</h1>
            {open.description && <p className="fw-muted">{open.description}</p>}
          </div>
          <a className="fw-btn fw-btn-primary" href="#/" onClick={() => onActive(open)}><Plus size={15} aria-hidden />New task here</a>
        </header>
        {!isActive && <p className="fw-muted sk-project-note">New tasks go into {active.name} until you start one here.</p>}
        <div className="sk-project-cols">
          <div className="sk-project-main">
            <section aria-label={`Tasks in ${open.name}`}>
              <h2 className="fw-section-title">Tasks</h2>
              {tasks.length === 0 ? <p className="fw-empty">No tasks here yet. Start one and it stays with this project.</p>
                : <div className="fw-panel fw-panel-flush"><JobList jobs={tasks.slice(0, 30)} /></div>}
            </section>
            <CarePanel key={`care-${open.id}`} project={open} />
          </div>
          <aside className="sk-project-side" aria-label="What Saker knows about this project">
            <ProjectInstructions key={`instructions-${open.id}`} project={open} onSaved={p => { if (p.id === active.id) onActive(p); void load(); }} />
            <FilesView key={open.id} project={open} embedded />
            <SignedInSites key={`signins-${open.id}`} project={open} />
          </aside>
        </div>
      </div>
    );
  }

  return (
    <div className="fw-page sk-projects">
      <header className="sk-lib-head">
        <h1>Projects</h1>
        <button type="button" className="fw-btn fw-btn-primary" onClick={() => setMaking(true)}><Plus size={15} aria-hidden />New project</button>
      </header>
      <p className="fw-muted sk-projects-intro">Keep related tasks and files together. Saker reads a project's instructions and files in every task in it.</p>
      <label className="sk-lib-search sk-projects-search">
        <Search size={15} aria-hidden />
        <input value={query} onChange={e => setQuery(e.target.value)} placeholder="Search projects" aria-label="Search projects" />
      </label>
      {error && <p className="fw-banner fw-banner-error" role="alert">{error}</p>}
      {projects === null ? <p className="fw-empty">Loading…</p> : (
        <ul className="sk-project-cards">
          {list.map(p => {
            const count = jobs.filter(j => j.project_id === p.id).length;
            const used = lastUsed(p.id);
            return (
              <li key={p.id}>
                <button type="button" className="sk-project-card" onClick={() => setViewing(p.id)}>
                  <strong><FolderClosed size={16} aria-hidden />{p.name}{p.id === active.id && <em>Current</em>}</strong>
                  {p.description ? <span>{p.description}</span> : <span className="sk-project-card-empty" />}
                  <small>{count >= 100 ? "100+ tasks" : `${count} task${count === 1 ? "" : "s"}`}{used ? ` · updated ${when(used)}` : ""}</small>
                </button>
              </li>
            );
          })}
          {list.length === 0 && <li className="fw-empty">No projects match.</li>}
        </ul>
      )}
      {making && (
        <div className="fw-dialog-backdrop" onMouseDown={() => setMaking(false)}>
          <form className="fw-dialog sk-new-project" role="dialog" aria-modal="true" aria-labelledby="np-title"
                onMouseDown={e => e.stopPropagation()} onKeyDown={e => { if (e.key === "Escape") setMaking(false); }}
                onSubmit={e => { e.preventDefault(); void create(); }}>
            <h2 id="np-title">New project</h2>
            <label>What are you working on?
              <input autoFocus value={name} maxLength={120} onChange={e => setName(e.target.value)} placeholder="Name your project" />
            </label>
            <label>What are you trying to achieve? <small>Optional</small>
              <textarea value={about} rows={3} maxLength={500} onChange={e => setAbout(e.target.value)} placeholder="Describe your project, goals or subject" />
            </label>
            <div className="fw-dialog-actions">
              <button type="button" className="fw-btn fw-btn-quiet" onClick={() => setMaking(false)}>Cancel</button>
              <button className="fw-btn fw-btn-primary" disabled={creating || !name.trim()}>{creating ? "Creating…" : "Create project"}</button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

/** Like Claude Projects: instructions Saker follows in every task in this project. */
function ProjectInstructions({ project, onSaved }: { project: Project; onSaved: (p: Project) => void }) {
  const [text, setText] = useState(project.instructions ?? "");
  const [saved, setSaved] = useState(project.instructions ?? "");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  useEffect(() => {
    // The list may not include instructions: read the project itself.
    workApi.project(project.id).then(p => { setText(p.instructions ?? ""); setSaved(p.instructions ?? ""); }).catch(() => undefined);
  }, [project.id]);
  async function save() {
    setBusy(true); setNote(null);
    try {
      const p = await workApi.updateProject(project.id, { instructions: text.trim() });
      setSaved(p.instructions ?? ""); setNote("Saved. Saker follows these in every task in this project.");
      onSaved(p);
    } catch (e) { setNote(e instanceof Error ? e.message : "Couldn't save."); }
    finally { setBusy(false); }
  }
  return (
    <section className="sk-project-instructions" aria-labelledby="pi-title">
      <h2 id="pi-title" className="fw-section-title">Instructions</h2>
      <p className="fw-muted">Tell Saker how to work in {project.name}: who it's for, the tone, what to always or never do.</p>
      <textarea value={text} onChange={e => setText(e.target.value)} rows={5} maxLength={8000}
                placeholder="e.g. This is for Rise Bakery in Lahore. Write warmly, prices in rupees, never post without asking."
                aria-label={`Instructions for ${project.name}`} />
      <div className="sk-project-instructions-foot">
        {note && <span role="status">{note}</span>}
        <button type="button" className="fw-btn fw-btn-primary" disabled={busy || text.trim() === saved.trim()} onClick={() => void save()}>
          {busy ? "Saving…" : "Save instructions"}
        </button>
      </div>
    </section>
  );
}
