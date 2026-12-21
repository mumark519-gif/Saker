import { FormEvent, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Bot, Code2, FolderGit2, FolderPlus, Github, Laptop, Search, Trash2 } from "lucide-react";
import RepoSelect from "../components/RepoSelect";
import { api, type Project } from "../lib/api";
import { useToast } from "../lib/toast";
import { isDesktopShell } from "../lib/desktop";
import { useIdeDialog } from "../ide/useIdeDialog";
import { Empty, Group, Page, PageHeader, Row } from "../components/ui/Page";
import { BRAND } from "../brand";

function since(iso: string) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const days = Math.floor((Date.now() - d.getTime()) / 86_400_000);
  if (days <= 0) return "Created today";
  if (days === 1) return "Created yesterday";
  if (days < 30) return `Created ${days} days ago`;
  return `Created ${d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })}`;
}

export default function Projects() {
  const { push: toast } = useToast();
  const navigate = useNavigate();
  const desktop = isDesktopShell();
  const { confirm, element: dialog } = useIdeDialog();
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = () => api.projects().then(setProjects).catch((e) => { setProjects([]); setError(e.message); });
  useEffect(() => { void load(); }, []);

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (projects || []).filter((p) => !q || p.name.toLowerCase().includes(q) || (p.description || "").toLowerCase().includes(q) || (p.github_repo || "").toLowerCase().includes(q));
  }, [projects, query]);

  async function onCreate(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setError("");
    setBusy(true);
    try {
      await api.createProject({ name: name.trim(), description: description.trim() });
      setName("");
      setDescription("");
      setCreating(false);
      await load();
      toast({ title: "Project created", tone: "success" });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't create the project.");
    } finally {
      setBusy(false);
    }
  }

  async function onDelete(p: Project) {
    const ok = await confirm({
      title: `Delete ${p.name}?`,
      description: "This removes the project's files, rules and agent history from Saker. Your GitHub repository isn't touched.",
      confirmLabel: "Delete project",
      danger: true,
    });
    if (!ok) return;
    try {
      await api.deleteProject(p.id);
      await load();
      toast({ title: "Project deleted", tone: "success" });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't delete the project.");
    }
  }

  const openLabel = desktop ? "Open in Saker Editor" : "Open Saker Editor";
  const openIde = (p: Project) => (desktop ? navigate(`/app/ide/${p.id}`) : navigate("/download"));

  return (
    <Page>
      {dialog}
      <PageHeader
        title="Projects"
        description="Each project holds your code, rules and agent history. Agents and Saker Editor work inside a project."
        actions={
          <>
            <RepoSelect variant="add" projects={projects || []} projectId="" onSelect={(id) => navigate(`/app/agents/${id}`)}
                        onCreated={async () => { await load(); }} />
          </>
        }
      />

      {error && <div className="pg-alert is-error" role="alert">{error}</div>}

      {creating && (
        <Group title="New project">
          <form className="pg-form" onSubmit={onCreate}>
            <div className="pg-form-row">
              <label>Name<input autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="checkout-service" required maxLength={120} /></label>
              <label><span>Description <small>(optional)</small></span><input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Payments API" maxLength={300} /></label>
            </div>
            <div className="pg-form-actions">
              <button type="button" className="set-btn" onClick={() => setCreating(false)}>Cancel</button>
              <button type="submit" className="set-btn set-btn-primary" disabled={busy || !name.trim()}>{busy ? "Creating…" : "Create project"}</button>
            </div>
          </form>
        </Group>
      )}

      {projects && projects.length > 4 && (
        <div className="pg-toolbar">
          <label className="pg-search"><Search size={14} aria-hidden /><input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search projects" aria-label="Search projects" /></label>
        </div>
      )}

      {projects === null ? (
        <div className="pg-rows"><div className="pg-empty"><p>Loading projects…</p></div></div>
      ) : projects.length === 0 ? (
        <div className="pg-rows">
          <Empty
            icon={<FolderPlus size={18} />}
            title="No projects yet"
            body="Clone a repository from GitHub, connect a folder on your computer, or start an empty project. Agents work inside a project."
            action={<RepoSelect variant="add" projects={[]} projectId="" onSelect={(id) => navigate(`/app/agents/${id}`)} onCreated={async () => { await load(); }} />}
          />
        </div>
      ) : (
        <Group title={`${projects.length} project${projects.length === 1 ? "" : "s"}`}>
          {shown.length === 0 && <div className="pg-empty"><p>No projects match "{query}".</p></div>}
          {shown.map((p) => (
            <Row
              key={p.id}
              icon={p.local_path ? <Laptop size={17} /> : p.github_repo ? <Github size={17} /> : <FolderGit2 size={17} />}
              title={<span>{p.name}</span>}
              meta={[p.local_path ? `On your computer · ${p.local_path}` : p.github_repo ? `${p.github_repo} · ${p.github_branch || p.default_branch}` : "Saker workspace", since(p.created_at)].filter(Boolean).join(" · ")}
              onClick={() => navigate(`/app/agents/${p.id}`)}
            >
              <Link className="set-btn" to={`/app/agents/${p.id}`}><Bot size={14} />Agents</Link>
              {desktop || BRAND.desktopApp ? (
                <button type="button" className="set-btn" onClick={() => openIde(p)} title={desktop ? undefined : "Saker Editor runs in the desktop app"}><Code2 size={14} />{openLabel}</button>
              ) : null}
              <button type="button" className="set-btn set-btn-danger" aria-label={`Delete ${p.name}`} title="Delete project" onClick={() => void onDelete(p)}><Trash2 size={14} /></button>
            </Row>
          ))}
        </Group>
      )}
      {!desktop && BRAND.desktopApp && projects && projects.length > 0 && (
        <p className="pg-note">Saker Editor runs in the Saker desktop app. <Link to="/download">Download it</Link>.</p>
      )}
    </Page>
  );
}
