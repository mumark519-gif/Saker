import { FormEvent, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Pause, Play, Plus, Trash2, Zap } from "lucide-react";
import { api } from "../../lib/api";
import { useToast } from "../../lib/toast";
import { useIdeDialog } from "../../ide/useIdeDialog";
import { Empty, Group, Page, PageHeader, Row, Tag } from "../../components/ui/Page";

type Automation = {
  id: string;
  name: string;
  kind: string;
  trigger: string;
  prompt: string;
  enabled: boolean;
  project_id: string | null;
};

const TRIGGERS: { id: string; label: string; hint: string }[] = [
  { id: "manual", label: "When I run it", hint: "Runs only when you press Run." },
  { id: "on_open", label: "When I open the project", hint: "At most once an hour." },
  { id: "schedule", label: "Every hour", hint: "Runs in the background while Saker's agents are on." },
];
const triggerLabel = (t: string) => TRIGGERS.find((x) => x.id === t)?.label ?? t;

export default function AutomationsPage() {
  const nav = useNavigate();
  const { push: toast } = useToast();
  const { confirm, element: dialog } = useIdeDialog();
  const [items, setItems] = useState<Automation[] | null>(null);
  const [projects, setProjects] = useState<{ id: string; name: string }[]>([]);
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [prompt, setPrompt] = useState("");
  const [trigger, setTrigger] = useState("manual");
  const [projectId, setProjectId] = useState("");
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);

  const refresh = () => api.automations().then((r) => setItems(r.automations as Automation[]));

  useEffect(() => {
    void refresh().catch((e) => { setItems([]); setError(e instanceof Error ? e.message : "Couldn't load automations."); });
    void api.projects().then((p) => { setProjects(p); if (p[0]) setProjectId(p[0].id); }).catch(() => undefined);
  }, []);

  const projectName = (id: string | null) => projects.find((p) => p.id === id)?.name ?? "Latest project";

  async function onCreate(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await api.createAutomation({ name: name.trim(), prompt: prompt.trim(), trigger, kind: "rule", project_id: projectId || null });
      setName(""); setPrompt(""); setTrigger("manual"); setCreating(false);
      await refresh();
      toast({ title: "Automation saved", tone: "success" });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't save the automation.");
    }
  }

  async function onRun(a: Automation) {
    setBusyId(a.id);
    setError("");
    try {
      const res = await api.runAutomation(a.id, { project_id: a.project_id || projectId || undefined });
      toast({ title: `${a.name} started`, body: "An agent is working on it.", tone: "success" });
      nav(`/app/agents/${res.project_id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't start the automation.");
    } finally {
      setBusyId(null);
    }
  }

  async function onDelete(a: Automation) {
    if (!(await confirm({ title: `Delete ${a.name}?`, description: "Past runs stay in Agents.", confirmLabel: "Delete", danger: true }))) return;
    await api.deleteAutomation(a.id).then(refresh).catch((e) => setError(e.message));
  }

  return (
    <Page>
      {dialog}
      <PageHeader
        title="Automations"
        description="Save a task you hand an agent again and again. Run it yourself, when you open a project, or every hour."
        actions={<button type="button" className="set-btn set-btn-primary" onClick={() => setCreating(true)}><Plus size={14} />New automation</button>}
      />
      {error && <div className="pg-alert is-error" role="alert">{error}</div>}

      {creating && (
        <Group title="New automation">
          <form className="pg-form" onSubmit={onCreate}>
            <div className="pg-form-row">
              <label>Name<input autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="Nightly dependency check" required maxLength={120} /></label>
              <label>Project
                <select value={projectId} onChange={(e) => setProjectId(e.target.value)}>
                  <option value="">Latest project</option>
                  {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </label>
            </div>
            <label>When it runs
              <select value={trigger} onChange={(e) => setTrigger(e.target.value)}>
                {TRIGGERS.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
              </select>
              <small>{TRIGGERS.find((t) => t.id === trigger)?.hint}</small>
            </label>
            <label>What the agent should do
              <textarea rows={4} value={prompt} onChange={(e) => setPrompt(e.target.value)} required
                placeholder="Update outdated dependencies, run the tests, and open a pull request if everything passes." />
            </label>
            <div className="pg-form-actions">
              <button type="button" className="set-btn" onClick={() => setCreating(false)}>Cancel</button>
              <button type="submit" className="set-btn set-btn-primary" disabled={!name.trim() || !prompt.trim()}>Save automation</button>
            </div>
          </form>
        </Group>
      )}

      {items === null ? (
        <div className="pg-rows"><div className="pg-empty"><p>Loading automations…</p></div></div>
      ) : items.length === 0 ? (
        <div className="pg-rows">
          <Empty icon={<Zap size={18} />} title="No automations yet"
            body="Turn a task you repeat, like a dependency check or a weekly test run, into one click or a schedule."
            action={<button type="button" className="set-btn set-btn-primary" onClick={() => setCreating(true)}>New automation</button>} />
        </div>
      ) : (
        <Group title="Your automations">
          {items.map((a) => (
            <Row key={a.id}
              icon={<Zap size={16} />}
              title={<><span>{a.name}</span>{a.enabled ? <Tag tone="ok">On</Tag> : <Tag tone="muted">Paused</Tag>}</>}
              meta={`${triggerLabel(a.trigger)} · ${projectName(a.project_id)} · ${a.prompt}`}>
              <button type="button" className="set-btn" disabled={busyId === a.id || !a.enabled} onClick={() => void onRun(a)}>
                <Play size={13} />{busyId === a.id ? "Starting…" : "Run"}
              </button>
              <button type="button" className="set-btn" aria-label={a.enabled ? `Pause ${a.name}` : `Resume ${a.name}`}
                onClick={() => void api.updateAutomation(a.id, { enabled: !a.enabled }).then(refresh)}>
                {a.enabled ? <><Pause size={13} />Pause</> : <><Play size={13} />Resume</>}
              </button>
              <button type="button" className="set-btn set-btn-danger" aria-label={`Delete ${a.name}`} onClick={() => void onDelete(a)}><Trash2 size={14} /></button>
            </Row>
          ))}
        </Group>
      )}
      <p className="pg-note">To run your own command before or after an agent uses a tool, add <code>.saker/hooks.json</code> to the project.</p>
    </Page>
  );
}
