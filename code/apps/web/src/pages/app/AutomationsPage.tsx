import { FormEvent, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../lib/api";
import { useToast } from "../../lib/toast";

type Automation = {
  id: string;
  name: string;
  kind: string;
  trigger: string;
  prompt: string;
  enabled: boolean;
  project_id: string | null;
};

export default function AutomationsPage() {
  const nav = useNavigate();
  const { push: toast } = useToast();
  const [items, setItems] = useState<Automation[]>([]);
  const [projects, setProjects] = useState<{ id: string; name: string }[]>([]);
  const [name, setName] = useState("");
  const [prompt, setPrompt] = useState("");
  const [trigger, setTrigger] = useState("manual");
  const [projectId, setProjectId] = useState("");
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);

  async function refresh() {
    const r = await api.automations();
    setItems(r.automations as Automation[]);
  }

  useEffect(() => {
    void refresh().catch((e) => setError(e instanceof Error ? e.message : "Failed"));
    void api.projects().then((p) => {
      setProjects(p);
      if (p[0]) setProjectId(p[0].id);
    }).catch(() => undefined);
  }, []);

  async function onCreate(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await api.createAutomation({
        name,
        prompt,
        trigger,
        kind: "rule",
        project_id: projectId || null,
      });
      setName("");
      setPrompt("");
      await refresh();
      toast({ title: "Automation created", tone: "success" });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Create failed");
    }
  }

  async function onRun(a: Automation) {
    setBusyId(a.id);
    setError("");
    try {
      const res = await api.runAutomation(a.id, { project_id: a.project_id || projectId || undefined });
      toast({ title: "Automation queued", body: res.status, tone: "success" });
      nav(`/app/agents/${res.project_id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Run failed");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="app-page">
      <header className="app-page-head">
        <div>
          <p className="eyebrow">Automations</p>
          <h1>Rules & hooks</h1>
          <p className="muted">
            Manual Run queues a cloud agent. On project open fires once/hour. Schedule fires hourly when the worker is running.
            Tool hooks live in <code>.kernel/hooks.json</code> (<code>pre_tool</code> / <code>post_tool</code>, optional <code>block</code>).
          </p>
        </div>
      </header>

      <div className="customize-split">
        <form className="panel-card form-stack" onSubmit={onCreate}>
          <h3>New automation</h3>
          <label>Name<input value={name} onChange={(e) => setName(e.target.value)} required /></label>
          <label>Project
            <select value={projectId} onChange={(e) => setProjectId(e.target.value)}>
              <option value="">Any / latest</option>
              {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </label>
          <label>Trigger
            <select value={trigger} onChange={(e) => setTrigger(e.target.value)}>
              <option value="manual">Manual</option>
              <option value="on_open">On project open</option>
              <option value="schedule">Schedule (hourly via worker)</option>
            </select>
          </label>
          <label>Prompt<textarea rows={5} value={prompt} onChange={(e) => setPrompt(e.target.value)} required /></label>
          <button className="primary" type="submit">Create</button>
          {error && <p className="error">{error}</p>}
        </form>

        <div className="model-grid">
          {items.length === 0 && <p className="muted">No automations yet.</p>}
          {items.map((a) => (
            <div key={a.id} className="model-card">
              <div className="model-card-top">
                <span className="status-pill">{a.trigger}</span>
                <span className={`status-pill ${a.enabled ? "ok" : ""}`}>{a.enabled ? "on" : "off"}</span>
              </div>
              <h3>{a.name}</h3>
              <p className="muted">{a.prompt.slice(0, 160)}</p>
              <div className="cta-row">
                <button type="button" className="primary" disabled={busyId === a.id || !a.enabled} onClick={() => void onRun(a)}>
                  {busyId === a.id ? "Queuing…" : "Run now"}
                </button>
                <button type="button" onClick={() => void api.updateAutomation(a.id, { enabled: !a.enabled }).then(refresh)}>
                  {a.enabled ? "Disable" : "Enable"}
                </button>
                <button type="button" className="danger" onClick={() => void api.deleteAutomation(a.id).then(refresh)}>Delete</button>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
