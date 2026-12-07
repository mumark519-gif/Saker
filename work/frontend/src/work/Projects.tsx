import { useEffect, useState } from "react";
import { FolderClosed, Plus } from "lucide-react";
import { workApi, type Job, type Project } from "./api";
import CarePanel from "./CarePanel";
import FilesView from "./FilesView";
import SignedInSites from "./SignedInSites";
import { JobList } from "./Home";

// Projects keep related tasks and files together. The active one is where new tasks go.
export default function Projects({ active, onActive }: { active: Project; onActive: (p: Project) => void }) {
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [name, setName] = useState("");
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = () => workApi.projects().then(setProjects).catch(e => setError(e instanceof Error ? e.message : "Couldn't load projects."));
  useEffect(() => { void load(); workApi.jobs().then(setJobs).catch(() => undefined); }, []);

  async function create() {
    if (!name.trim()) return;
    setCreating(true); setError(null);
    try {
      const project = await workApi.createProject(name.trim());
      setName(""); onActive(project); await load();
    } catch (e) { setError(e instanceof Error ? e.message : "Couldn't create the project."); }
    finally { setCreating(false); }
  }

  const tasks = jobs.filter(j => j.project_id === active.id).slice(0, 8);

  return (
    <div className="fw-page sk-projects">
      <header className="fw-page-head">
        <h1>Projects</h1>
        <p>Keep related tasks and files together. New tasks go into the project you have open.</p>
      </header>
      <form className="sk-inline-form" onSubmit={e => { e.preventDefault(); void create(); }}>
        <input value={name} maxLength={120} onChange={e => setName(e.target.value)} placeholder="New project name" aria-label="New project name" />
        <button className="fw-btn fw-btn-primary" disabled={creating || !name.trim()}><Plus size={15} aria-hidden />Create project</button>
      </form>
      {error && <p className="fw-banner fw-banner-error">{error}</p>}
      <ul className="sk-project-grid">
        {(projects ?? []).map(p => (
          <li key={p.id}>
            <button type="button" className="sk-project" aria-pressed={p.id === active.id} onClick={() => onActive(p)}>
              <FolderClosed size={18} aria-hidden />
              <span><strong>{p.name}</strong><small>{p.id === active.id ? "Open now" : p.description || "Open this project"}</small></span>
            </button>
          </li>
        ))}
      </ul>
      <CarePanel key={`care-${active.id}`} project={active} />
      <SignedInSites key={`signins-${active.id}`} project={active} />
      <section className="sk-project-detail" aria-label={`${active.name} tasks`}>
        <h2 className="fw-section-title">Tasks in {active.name}</h2>
        {tasks.length === 0 ? <p className="fw-empty">No tasks in this project yet.</p> : <div className="fw-panel fw-panel-flush"><JobList jobs={tasks} /></div>}
      </section>
      <FilesView key={active.id} project={active} embedded />
    </div>
  );
}
