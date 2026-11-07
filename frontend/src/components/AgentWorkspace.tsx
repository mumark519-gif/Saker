import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError, approveTask, createAgentDefinition, deleteAgentDefinition, listAgentDefinitionRuns,
  listAgentDefinitions, listDocuments, listProjects, runAgentDefinition, updateAgentDefinition,
  type AgentDefinition, type AgentTask, type DocumentFile, type Project,
} from "../lib/api";
import { startWorkPolling } from "../lib/workPolling";

const TOOL_OPTIONS = ["web_search", "document_search", "python"];
const RUN_PAGE_SIZE = 25;
type AgentForm = { name:string; description:string; instructions:string; model_mode:"auto"|"fast"|"reasoning"; tools:string[]; knowledge_document_ids:string[]; project_id:string; approval_required:boolean; enabled:boolean };
const emptyForm: AgentForm = { name: "", description: "", instructions: "", model_mode: "auto", tools: ["web_search", "document_search"], knowledge_document_ids: [], project_id: "", approval_required: false, enabled: true };
const STARTER_AGENTS: Array<Pick<AgentForm, "name" | "description" | "instructions" | "tools" | "approval_required">> = [
  { name: "Research agent", description: "Multi-source research with citations.", instructions: "Research the request, use current sources when the question needs them, and cite what you actually retrieved. Say when a source is missing.", tools: ["web_search", "document_search"], approval_required: false },
  { name: "Coding agent", description: "Inspect code and propose reviewed changes.", instructions: "Inspect the repository, explain the change, and leave a reviewable diff. Do not claim tests passed unless a run recorded that result.", tools: ["document_search"], approval_required: true },
  { name: "Data agent", description: "Analyze files and show the calculation.", instructions: "Analyze the supplied data, show the calculation, and separate measured results from estimates.", tools: ["python", "document_search"], approval_required: false },
  { name: "Document agent", description: "Draft documents, slides, and applications.", instructions: "Draft the document the user asked for. Leave it for review. Do not send, submit, or publish it.", tools: ["document_search"], approval_required: false },
  { name: "Finance agent", description: "Company and market questions from sourced data.", instructions: "Answer from sourced market or filing data. Do not invent prices, and do not place trades.", tools: ["web_search"], approval_required: false },
  { name: "Operator agent", description: "Browser and connector tasks that wait for approval.", instructions: "Plan the web or connector task, list the steps, and wait for approval before any booking, application, purchase, or send.", tools: ["web_search"], approval_required: true },
];
function errorMessage(error: unknown) { return error instanceof ApiError || error instanceof Error ? error.message : "Falcon could not complete this agent operation."; }

export default function AgentWorkspace({ tab, onTab, onOpenRun }: {
  tab: string;
  onTab: (tab: string) => void;
  onOpenRun?: (id: string) => void;
}) {
  const [agents, setAgents] = useState<AgentDefinition[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [documents, setDocuments] = useState<DocumentFile[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [form, setFormState] = useState(emptyForm);
  const formRevision = useRef(0);
  function setForm(next: AgentForm | ((current: AgentForm) => AgentForm)) {
    formRevision.current++;
    setFormState(next);
  }
  const [goal, setGoal] = useState("");
  const goalRevision = useRef(0);
  const [runs, setRuns] = useState<AgentTask[]>([]);
  const [historyPage, setHistoryPage] = useState({ agentId: "", offset: 0 });
  const [historyRefresh, setHistoryRefresh] = useState(0);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const historyOffset = historyPage.agentId === selectedId ? historyPage.offset : 0;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [catalogError, setCatalogError] = useState<string | null>(null);
  const catalogRevision = useRef(0);
  const runMutationPending = useRef(false);
  const runMutationRevision = useRef(0);
  const view = useRef({ id: selectedId, revision: 0, mounted: true });
  if (view.current.id !== selectedId) {
    view.current = { ...view.current, id: selectedId, revision: view.current.revision + 1 };
  }
  useEffect(() => {
    view.current.mounted = true;
    return () => { view.current.mounted = false; view.current.revision++; };
  }, []);

  const load = useCallback(async () => {
    const revision = ++catalogRevision.current;
    const current = () => view.current.mounted && catalogRevision.current === revision;
    try {
      const [nextAgents, nextProjects, nextDocuments] = await Promise.all([listAgentDefinitions(), listProjects(), listDocuments()]);
      if (!current()) return;
      setAgents(nextAgents); setProjects(nextProjects); setDocuments(nextDocuments);
      setSelectedId(current => nextAgents.some(agent => agent.id === current) ? current : nextAgents[0]?.id || ""); setCatalogError(null);
    } catch (loadError) { if (current()) setCatalogError(errorMessage(loadError)); }
  }, []);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    let cancelled = false;
    setRuns([]);
    setHistoryError(null);
    setHistoryLoading(Boolean(selectedId));
    if (selectedId) {
      void listAgentDefinitionRuns(selectedId, { limit: RUN_PAGE_SIZE, offset: historyOffset })
        .then(nextRuns => { if (!cancelled) setRuns(nextRuns); })
        .catch(loadError => { if (!cancelled) setHistoryError(errorMessage(loadError)); })
        .finally(() => { if (!cancelled) setHistoryLoading(false); });
    }
    return () => { cancelled = true; };
  }, [selectedId, historyOffset, historyRefresh]);
  const hasActiveRuns = runs.some(run => ["queued", "pending", "running", "awaiting_approval"].includes(run.status));
  useEffect(() => {
    if (typeof window === "undefined" || tab !== "Runs" || !selectedId || !hasActiveRuns || busy || historyLoading || historyError) return;
    const mutationRevision = runMutationRevision.current;
    const viewRevision = view.current.revision;
    const current = () => view.current.mounted && view.current.revision === viewRevision
      && runMutationRevision.current === mutationRevision && !runMutationPending.current;
    return startWorkPolling(async () => {
      if (runMutationPending.current || document.visibilityState === "hidden" || navigator.onLine === false) return undefined;
      return listAgentDefinitionRuns(selectedId, { limit: RUN_PAGE_SIZE, offset: historyOffset });
    }, next => { if (current() && next !== undefined) setRuns(next); }, cause => {
      if (current()) setHistoryError(errorMessage(cause));
    }, {
      schedule: (callback, delay) => window.setTimeout(callback, delay),
      cancel: handle => window.clearTimeout(handle),
    }, 10000);
  }, [tab, selectedId, historyOffset, historyRefresh, hasActiveRuns, busy, historyLoading, historyError]);

  function toggleTool(tool: string) { setForm(current => ({ ...current, tools: current.tools.includes(tool) ? current.tools.filter(item => item !== tool) : [...current.tools, tool] })); }
  function toggleKnowledge(id: string) { setForm(current => ({ ...current, knowledge_document_ids: current.knowledge_document_ids.includes(id) ? current.knowledge_document_ids.filter(item => item !== id) : [...current.knowledge_document_ids, id] })); }
  function edit(agent: AgentDefinition) { setEditingId(agent.id); setForm({ name: agent.name, description: agent.description, instructions: agent.instructions, model_mode: agent.model_mode, tools: agent.tools, knowledge_document_ids: agent.knowledge_document_ids, project_id: agent.project_id || "", approval_required: agent.approval_required, enabled: agent.enabled }); onTab("Builder"); }

  async function save() {
    if (busy || runMutationPending.current) return;
    if (!form.name.trim() || !form.instructions.trim()) { setError("Agent name and instructions are required."); return; }
    runMutationPending.current = true;
    runMutationRevision.current++;
    const submittedFormRevision = formRevision.current;
    setBusy(true);
    try {
      const payload = { ...form, name: form.name.trim(), description: form.description.trim(), instructions: form.instructions.trim(), project_id: form.project_id || null };
      const saved = editingId ? await updateAgentDefinition(editingId, payload) : await createAgentDefinition(payload);
      await load();
      if (view.current.mounted && formRevision.current === submittedFormRevision) {
        setSelectedId(saved.id); setEditingId(null); setForm(emptyForm); setError(null); onTab("Overview");
      }
    } catch (saveError) { if (view.current.mounted) setError(errorMessage(saveError)); }
    finally { runMutationPending.current = false; if (view.current.mounted) setBusy(false); }
  }
  async function remove(agent: AgentDefinition) {
    if (busy || runMutationPending.current) return;
    if (!window.confirm(`Delete ${agent.name}? Existing run history will remain in Tasks.`)) return;
    const submittedFormRevision = formRevision.current;
    runMutationPending.current = true;
    runMutationRevision.current++;
    setBusy(true);
    try {
      await deleteAgentDefinition(agent.id);
      if (!view.current.mounted) return;
      setAgents(current => current.filter(item => item.id !== agent.id));
      setSelectedId(current => current === agent.id ? "" : current);
      if (editingId === agent.id && formRevision.current === submittedFormRevision) { setEditingId(null); setForm(emptyForm); }
      setError(null);
      await load();
    }
    catch (removeError) { if (view.current.mounted) setError(errorMessage(removeError)); }
    finally { runMutationPending.current = false; if (view.current.mounted) setBusy(false); }
  }
  async function execute() {
    if (busy || runMutationPending.current || !selectedId || !goal.trim()) return;
    runMutationPending.current = true;
    runMutationRevision.current++;
    const revision = view.current.revision;
    const submittedGoalRevision = goalRevision.current;
    const current = () => view.current.mounted && view.current.revision === revision;
    setBusy(true);
    try {
      await runAgentDefinition(selectedId, goal.trim());
      if (current()) {
        setHistoryPage({ agentId: selectedId, offset: 0 });
        setHistoryRefresh(value => value + 1);
        if (goalRevision.current === submittedGoalRevision) setGoal("");
        setError(null);
      }
    } catch (runError) { if (current()) setError(errorMessage(runError)); }
    finally { runMutationPending.current = false; if (view.current.mounted) setBusy(false); }
  }
  async function approve(run: AgentTask) {
    if (busy || runMutationPending.current) return;
    runMutationPending.current = true;
    runMutationRevision.current++;
    const revision = view.current.revision;
    const current = () => view.current.mounted && view.current.revision === revision;
    setBusy(true);
    try {
      await approveTask(run.id);
      if (current()) { setHistoryRefresh(value => value + 1); setError(null); }
    } catch (approvalError) { if (current()) setError(errorMessage(approvalError)); }
    finally { runMutationPending.current = false; if (view.current.mounted) setBusy(false); }
  }

  return <div className="agent-workspace">
    {catalogError && <div className="finance-error" role="alert">{catalogError}
      <button className="soft-button" disabled={busy} onClick={() => void load()}>Retry agent catalog</button>
    </div>}
    {error && <div className="finance-error" role="alert">{error}</div>}
    {tab === "Runs" && selectedId && <section aria-label="Agent run history" aria-busy={historyLoading}>
      <div className="panel-actions">
        <button className="soft-button" disabled={busy || historyLoading || historyOffset === 0}
          onClick={() => setHistoryPage({ agentId: selectedId, offset: Math.max(0, historyOffset - RUN_PAGE_SIZE) })}>Newer runs</button>
        <span>History page {Math.floor(historyOffset / RUN_PAGE_SIZE) + 1}</span>
        <button className="soft-button" disabled={busy || historyLoading || Boolean(historyError) || runs.length < RUN_PAGE_SIZE}
          onClick={() => setHistoryPage({ agentId: selectedId, offset: historyOffset + RUN_PAGE_SIZE })}>Older runs</button>
        <button className="soft-button" disabled={busy || historyLoading}
          onClick={() => setHistoryRefresh(value => value + 1)}>{historyError ? "Retry history" : "Refresh history"}</button>
      </div>
      {historyLoading && <p role="status">Loading agent history…</p>}
      {historyError && <p role="alert">{historyError}</p>}
      {!historyLoading && !historyError && !runs.length && <p>No runs on this history page.</p>}
    </section>}
    {tab === "Builder" ? <div className="product-panel"><div className="builder-grid"><label>Agent name<input value={form.name} onChange={event => setForm(current => ({ ...current, name: event.target.value }))} placeholder="Investment research analyst" /></label><label>Model policy<select value={form.model_mode} onChange={event => setForm(current => ({ ...current, model_mode: event.target.value as typeof form.model_mode }))}><option value="auto">Auto</option><option value="reasoning">Reasoning</option><option value="fast">Fast</option></select></label><label className="wide-field">Description<input value={form.description} onChange={event => setForm(current => ({ ...current, description: event.target.value }))} /></label><label className="wide-field">Instructions<textarea rows={7} value={form.instructions} onChange={event => setForm(current => ({ ...current, instructions: event.target.value }))} placeholder="Define role, process, evidence standards and completion criteria…" /></label><label>Project<select value={form.project_id} onChange={event => setForm(current => ({ ...current, project_id: event.target.value }))}><option value="">No project</option>{projects.map(project => <option value={project.id} key={project.id}>{project.name}</option>)}</select></label><label><span>Run policy</span><span><input type="checkbox" checked={form.approval_required} onChange={event => setForm(current => ({ ...current, approval_required: event.target.checked }))} /> Require approval before every run</span><span><input type="checkbox" checked={form.enabled} onChange={event => setForm(current => ({ ...current, enabled: event.target.checked }))} /> Enabled</span></label><div className="builder-block wide-field"><span>Allowed tools</span><div className="choice-row">{TOOL_OPTIONS.map(tool => <button type="button" className={`choice${form.tools.includes(tool) ? " active" : ""}`} onClick={() => toggleTool(tool)} key={tool}>{tool.replace(/_/g, " ")}</button>)}</div></div><div className="builder-block wide-field"><span>Knowledge documents</span><div className="choice-row">{documents.map(document => <button type="button" className={`choice${form.knowledge_document_ids.includes(document.id) ? " active" : ""}`} onClick={() => toggleKnowledge(document.id)} key={document.id}>{document.filename}</button>)}{!documents.length && <small>No uploaded documents available.</small>}</div></div></div><div className="panel-actions"><button className="soft-button" onClick={() => { setEditingId(null); setForm(emptyForm); onTab("Overview"); }}>Cancel</button><button className="primary-button" disabled={busy} onClick={() => void save()}>{busy ? "Saving…" : editingId ? "Update agent" : "Save agent"}</button></div></div>
    : tab === "Runs" ? <div className="product-panel">
      <div className="builder-grid">
        <label>Saved agent<select value={selectedId} onChange={event => setSelectedId(event.target.value)}>
          <option value="">Select agent</option>
          {agents.map(agent => <option value={agent.id} key={agent.id}>{agent.name}</option>)}
        </select></label>
        <label className="wide-field">Goal<textarea rows={5} value={goal}
          onChange={event => { goalRevision.current++; setGoal(event.target.value); }} placeholder="What should this agent accomplish?" /></label>
      </div>
      <div className="panel-actions"><button className="primary-button" disabled={busy || !selectedId || !goal.trim()}
        onClick={() => void execute()}>{busy ? "Starting…" : "Run saved agent"}</button></div>
      <div className="task-list">{runs.map(run => <div className="task-row agent-run-row" key={run.id}>
        <span className={`task-state ${run.status}`} />
        <div>
          <strong>{run.goal}</strong><small>{run.error || run.status}</small>
          {Boolean(run.events?.length || run.output) && <details><summary>Run log and output</summary>
            {run.events?.map((event,index) => <p key={`${event.type}:${index}`}><strong>{event.type}</strong> · {event.message}</p>)}
            {run.output != null && <pre>{JSON.stringify(run.output,null,2)}</pre>}
          </details>}
        </div>
        {run.work_job_id && onOpenRun && <button className="soft-button"
          aria-label={`Open Work details for ${run.goal}`} onClick={() => onOpenRun(run.work_job_id!)}>View Work run</button>}
        {run.status === "awaiting_approval" && <button className="primary-button" disabled={busy}
          onClick={() => void approve(run)}>Approve run</button>}
      </div>)}</div>
    </div>
    : <div className="agent-workspace-home">
      <section className="agent-starters" aria-label="Starter agents">
        <h3>Starter agents</h3>
        <p>Claude-style workers Falcon can save. A template fills the builder. Nothing runs until you save it and start a run.</p>
        <div className="agent-grid">
          {STARTER_AGENTS.map(starter => <article className="agent-card" key={starter.name}>
            <div className="agent-card-top"><span className="agent-avatar">{starter.name.slice(0, 2).toUpperCase()}</span><span className="mini-badge">Template</span></div>
            <h3>{starter.name}</h3>
            <p>{starter.description}</p>
            <small>{starter.approval_required ? "Asks before side effects" : "Chat and research tools"}</small>
            <div className="agent-card-actions"><button type="button" onClick={() => { setEditingId(null); setForm({ ...emptyForm, ...starter }); onTab("Builder"); }}>Use template</button></div>
          </article>)}
        </div>
      </section>
      <div className="agent-grid">{agents.map(agent => <article className="agent-card" key={agent.id}><div className="agent-card-top"><span className="agent-avatar">{agent.name.slice(0,2).toUpperCase()}</span><span className="mini-badge">{agent.enabled ? agent.model_mode : "Disabled"}</span></div><h3>{agent.name}</h3><p>{agent.description || agent.instructions.slice(0,140)}</p><small>{agent.tools.length} tools · {agent.knowledge_document_ids.length} knowledge sources{agent.approval_required ? " · approval required" : ""}</small><div className="agent-card-actions"><button onClick={() => { setSelectedId(agent.id); onTab("Runs"); }}>Run</button><button onClick={() => edit(agent)}>Edit</button><button onClick={() => void remove(agent)}>Delete</button></div></article>)}{!agents.length && <button className="agent-card" onClick={() => onTab("Builder")}><span className="agent-avatar">+</span><h3>Create your first agent</h3><p>Persist instructions, tools, knowledge and approval policy.</p></button>}</div>
    </div>}
  </div>;
}
