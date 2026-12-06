import "../ide/monacoSetup";
import { FolderPlus, PanelRight } from "lucide-react";
import { DiffEditor } from "@monaco-editor/react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { type ActivityEvent } from "../components/AgentActivity";
import AgentTurn from "../components/AgentTurn";
import YouMessage from "../components/YouMessage";
import CloudPanel from "../components/CloudPanel";
import BranchSelect from "../components/BranchSelect";
import { saveModel, savedModel, usableModel } from "../lib/modelChoice";
import RepoSelect from "../components/RepoSelect";
import TrustCard, { type Pending } from "../components/TrustCard";
import { needsTrust, trustProject, trustedProjects } from "../lib/trust";
import AgentComposer, { type AgentMode, type PermissionMode } from "../components/AgentComposer";
import ChatMarkdown from "../components/ChatMarkdown";
import { parseAtMentions } from "../ide/fileTree";
import { api, type AgentTask, type Project } from "../lib/api";
import { parseSlashInvokes } from "../lib/slash";
import { useToast } from "../lib/toast";
import { useTheme } from "../lib/theme";

const LIVE = new Set(["queued", "planning", "running", "awaiting_approval", "paused"]);

const STATUS_LABEL: Record<string, string> = {
  queued: "Starting", pending: "Starting", running: "Working", leased: "Working", awaiting_approval: "Needs your OK",
  paused: "Paused", completed: "Done", failed: "Didn't finish", cancelled: "Stopped",
};

export default function AgentWorkspace() {
  const { projectId: routeProjectId } = useParams();
  const nav = useNavigate();
  const { push: toast } = useToast();
  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedProject, setSelectedProjectRaw] = useState("");
  const setSelectedProject = (id: string) => { setSelectedProjectRaw(id); try { if (id) localStorage.setItem("saker_code_project", id); } catch { /* storage unavailable */ } };
  const [cloneSignal, setCloneSignal] = useState(0);
  const [tasks, setTasks] = useState<AgentTask[]>([]);
  const [activeId, setActiveIdRaw] = useState<string | null>(null);
  const setActiveId = (id: string | null) => {
    setActiveIdRaw(id);
    setStreamText("");
  };
  const [events, setEvents] = useState<ActivityEvent[]>([]);
  const [goal, setGoal] = useState("");
  const [mode, setMode] = useState<AgentMode>("agent");
  const [permissionMode, setPermissionMode] = useState<PermissionMode>("default");
  const [models, setModels] = useState<{ id: string; name: string; configured: boolean; popular?: boolean; tier?: string }[]>([]);
  const [modelId, setModelIdRaw] = useState(savedModel);
  const setModelId = (id: string) => { setModelIdRaw(id); saveModel(id); };
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [cloudNote, setCloudNote] = useState("Agents keep running in the cloud. Close the tab any time.");
  const [checkpoints, setCheckpoints] = useState<Array<{ task_id: string; files?: string[] }>>([]);
  const [attachNote, setAttachNote] = useState("");
  const [fileChanges, setFileChanges] = useState<
    Array<{
      path: string;
      diff: string;
      before?: string;
      after?: string;
      hunks?: Array<{ index: number; tag: string; before: string; after: string }>;
      rejectedHunks?: number[];
    }>
  >([]);
  const [streamText, setStreamText] = useState("");
  const [computerOpen, setComputerOpen] = useState(() => { try { return localStorage.getItem("saker_code_computer") !== "off"; } catch { return true; } });
  useEffect(() => { try { localStorage.setItem("saker_code_computer", computerOpen ? "on" : "off"); } catch { /* storage unavailable */ } }, [computerOpen]);
  const [mentionFiles, setMentionFiles] = useState<string[]>([]);
  const { theme } = useTheme();

  const active = useMemo(() => tasks.find((t) => t.id === activeId) || null, [tasks, activeId]);
  const runningCount = tasks.filter((t) => LIVE.has(t.status)).length;
  const backgroundLive = tasks.filter((t) => LIVE.has(t.status) && t.id !== activeId).length;

  async function refreshTasks(projectId: string) {
    const list = await api.agentTasks(projectId);
    setTasks(list);
    if (!activeId && list[0]) setActiveId(list[0].id);
  }

  useEffect(() => {
    void (async () => {
      try {
        const [p, m, u] = await Promise.all([api.projects(), api.models(), api.usage()]);
        setProjects(p);
        let stored = "";
        try { stored = localStorage.getItem("saker_code_project") || ""; } catch { /* storage unavailable */ }
        const preferred = routeProjectId && p.some((x) => x.id === routeProjectId) ? routeProjectId
          : stored && p.some((x) => x.id === stored) ? stored : p[0]?.id || "";
        setSelectedProject(preferred);
        setModels(m.models);
        setModelIdRaw((id) => usableModel(id, m.models));
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load");
      }
    })();
  }, [routeProjectId]);

  useEffect(() => {
    if (!selectedProject) return;
    void refreshTasks(selectedProject).catch((e) => setError(e.message));
    void api
      .checkpoints(selectedProject)
      .then((r) => setCheckpoints(r.checkpoints))
      .catch(() => setCheckpoints([]));
    void api
      .fileTree(selectedProject)
      .then((t) => setMentionFiles((t.entries || []).filter((e) => e.type === "file").map((e) => e.path).slice(0, 400)))
      .catch(() => setMentionFiles([]));
    void api.fireAutomations("on_open", selectedProject).catch(() => undefined);
  }, [selectedProject]);

  useEffect(() => {
    if (!activeId) return;
    setEvents([]);
    setFileChanges([]);
    const es = new EventSource(api.agentEventsStreamUrl(activeId), { withCredentials: true } as EventSourceInit);
    es.onmessage = (msg) => {
      try {
        const data = JSON.parse(msg.data) as {
          type: string;
          kind?: string;
          payload?: Record<string, unknown>;
          status?: string;
          id?: string;
          created_at?: string;
        };
        if (data.type === "event" && data.kind) {
          const ev: ActivityEvent = {
            id: data.id,
            kind: data.kind,
            payload: data.payload || {},
            created_at: data.created_at,
          };
          setEvents((prev) => [...prev.slice(-200), ev]);
          if (data.kind === "assistant_delta" && data.payload?.text) {
            setStreamText((t) => t + String(data.payload?.text || ""));
          }
          if (data.kind === "file_change" && data.payload) {
            const path = String(data.payload.path || "");
            const diff = String(data.payload.diff || "");
            const before = data.payload.before != null ? String(data.payload.before) : undefined;
            const after = data.payload.after != null ? String(data.payload.after) : undefined;
            if (path && (diff || before != null || after != null)) {
              const hunks = Array.isArray(data.payload.hunks)
                ? (data.payload.hunks as Array<{ index: number; tag: string; before: string; after: string }>)
                : undefined;
              setFileChanges((prev) => [...prev.slice(-40), { path, diff, before, after, hunks, rejectedHunks: [] }]);
            }
          }
        }
        if (data.type === "status" && data.status) {
          setTasks((prev) => prev.map((t) => (t.id === activeId ? { ...t, status: data.status! } : t)));
        }
        if (data.type === "done") {
          void refreshTasks(selectedProject);
          es.close();
        }
      } catch {
        /* ignore */
      }
    };
    es.onerror = () => {
      es.close();
      void api.agentEvents(activeId).then(setEvents).catch(() => undefined);
    };
    return () => es.close();
  }, [activeId, selectedProject]);

  const [pending, setPending] = useState<Pending | null>(null);

  async function onRun(trusted = false) {
    if (!selectedProject) {
      setCloneSignal((n) => n + 1);
      return;
    }
    if (!goal.trim()) return;
    const proj = projects.find((p) => p.id === selectedProject);
    if (!trusted && proj && needsTrust(proj) && !(await trustedProjects()).has(proj.id)) {
      setPending({ kind: "trust", project: proj, text: goal });
      return;
    }
    setBusy(true);
    setError("");
    setAttachNote("");
    try {
      const text = goal.trim();
      const task = await api.createAgentTask({
        project_id: selectedProject,
        goal: text,
        mode,
        model_id: modelId || undefined,
        surface: "agent",
        approve_dangerous: permissionMode === "yolo",
        context: {
          mode,
          permission_mode: permissionMode,
          mentions: parseAtMentions(text),
          skills: parseSlashInvokes(text),
        },
      });
      setGoal("");
      await refreshTasks(selectedProject);
      setActiveId(task.id);
      setCloudNote("Task queued in cloud. Safe to close this tab — worker continues independently.");
      toast({ title: "Task queued", body: "Cloud worker running", tone: "success" });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Task failed";
      setError(msg);
      toast({ title: "Queue failed", body: msg, tone: "error" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="agents-window agents-bg">
      <header className="agents-window-top">
        <div className="agents-window-brand">
          <span>Background agents</span>
          <span className="agents-window-meta">
            {runningCount} running
            {backgroundLive > 0 ? ` · ${backgroundLive} other` : ""}
          </span>
        </div>
        <div className="agents-window-actions">
          {selectedProject ? (
            <button type="button" className={`ghost-link agents-computer-toggle ${computerOpen ? "on" : ""}`} aria-pressed={computerOpen}
                    onClick={() => setComputerOpen(v => !v)} title="Terminal and browser">
              <PanelRight size={15} aria-hidden />Computer
            </button>
          ) : null}
        </div>
      </header>

      <div className={`agents-window-body ${computerOpen && selectedProject ? "with-computer" : ""}`}>
        <aside className="agents-window-rail">
          <div className="agents-rail-section">
            <div className="agents-rail-label">Agents</div>
            {tasks.length === 0 ? (
              <p className="agents-rail-empty">Tasks you hand an agent show up here.</p>
            ) : (
              tasks.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  className={`agents-rail-item ${activeId === t.id ? "active" : ""}`}
                  onClick={() => setActiveId(t.id)}
                >
                  <span className="agents-rail-item-title">{t.goal.slice(0, 72)}</span>
                  <span className="agents-rail-item-meta">{STATUS_LABEL[t.status] ?? "Finished"}</span>
                </button>
              ))
            )}
          </div>
          <div className="agents-rail-section">
            <div className="agents-rail-label">Checkpoints</div>
            {checkpoints.length === 0 ? (
              <p className="agents-rail-empty">Saved before each change, so you can undo it.</p>
            ) : (
              checkpoints.slice(0, 8).map((c) => (
                <div key={c.task_id} className="agents-checkpoint">
                  <span className="muted micro">
                    {c.task_id.slice(0, 8)} · {(c.files || []).length} files
                  </span>
                  <button
                    type="button"
                    className="linkish"
                    onClick={() =>
                      void api
                        .restoreCheckpoint(selectedProject, c.task_id)
                        .then(() => toast({ title: "Checkpoint restored", tone: "success" }))
                        .catch((e) => toast({ title: "Restore failed", body: e.message, tone: "error" }))
                    }
                  >
                    Restore
                  </button>
                </div>
              ))
            )}
          </div>
          <p className="agents-rail-note muted micro">{cloudNote}</p>
        </aside>

        <main className={`agents-window-main ${!active && events.length === 0 ? "is-empty" : ""}`}>
          {(() => {
            const composer = (
              <AgentComposer
                mode={mode}
                onModeChange={setMode}
                modes={["ask", "plan", "agent", "debug", "review"]}
                modelId={modelId}
                onModelChange={setModelId}
                models={models}
                value={goal}
                onChange={setGoal}
                onSubmit={() => void onRun()}
                busy={busy}
                placeholder={selectedProject ? "Describe the change you want…  @ to add files, / for commands" : "Clone a repository to start an agent"}
                submitLabel={busy ? "Queuing…" : "Queue"}
                onOpenMcp={() => nav("/app/customize/tools")}
                onOpenSkills={() => nav("/app/customize/skills")}
                mentionFiles={mentionFiles}
                permissionMode={permissionMode}
                onPermissionModeChange={setPermissionMode}
                repoSlot={<>
                  <RepoSelect projects={projects} projectId={selectedProject} onSelect={setSelectedProject}
                              autoOpenClone={cloneSignal || new URLSearchParams(window.location.search).get("repo") === "pick"}
                              onCreated={async () => { setProjects(await api.projects()); }} />
                  {(() => { const cp = projects.find((p) => p.id === selectedProject);
                    return cp?.github_repo && !cp.local_path ? <BranchSelect project={cp} onChanged={() => void api.projects().then(setProjects)} /> : null; })()}
                </>}
                onAttachFiles={(files) => {
                  void (async () => {
                    try {
                      const uploaded: string[] = [];
                      for (const file of Array.from(files)) {
                        const res = await api.uploadFile(file, selectedProject || undefined);
                        uploaded.push(res.path);
                      }
                      setAttachNote(`Uploaded: ${uploaded.join(", ")}`);
                      setGoal((g) => `${g}${g ? "\n" : ""}Attachments: ${uploaded.join(", ")}`);
                      toast({ title: "Uploaded", body: `${uploaded.length} file(s)`, tone: "success" });
                    } catch (e) {
                      const msg = e instanceof Error ? e.message : "Upload failed";
                      setError(msg);
                      toast({ title: "Upload failed", body: msg, tone: "error" });
                    }
                  })();
                }}
              />
            );
            const empty = !active && events.length === 0;
            if (empty) {
              return (
                <div className="agents-center-stage">
                  <h1 className="code-hello">Hand an agent a task.</h1>
                  <p className="muted agents-center-sub">It works in the cloud after you close the tab and hands the change back as a diff for you to review.</p>
                  {projects.length === 0 && (
                    <div className="code-first">
                      <FolderPlus size={18} aria-hidden />
                      <span><strong>Start with a repository.</strong> Clone one from GitHub and the agent works on a real copy of it, then opens a pull request.</span>
                      <button type="button" className="code-first-btn" onClick={() => setCloneSignal((n) => n + 1)}>Clone from GitHub</button>
                    </div>
                  )}
                  <div className="agents-composer-inner agents-composer-center">{composer}</div>
                  {attachNote ? <p className="muted micro agents-attach-note">{attachNote}</p> : null}
{pending && <TrustCard pending={pending} onCancel={() => setPending(null)}
                    onContinue={() => { const id = pending.kind === "trust" ? pending.project.id : ""; setPending(null); void trustProject(id).then(() => onRun(true)); }} />}
                  {error ? <div className="error agents-error">{error}</div> : null}
                </div>
              );
            }
            return (
              <>
                <div className="agents-thread">
                  {active ? (
                    <article className="agents-task sk-thread">
                      <YouMessage text={active.goal} />
                      <AgentTurn key={active.id} taskId={active.id} project={projects.find((p) => p.id === selectedProject)} onFinished={() => void refreshTasks(selectedProject)} />
                      {Array.isArray((active.plan as { steps?: unknown[] })?.steps) && (active.plan as { steps: unknown[] }).steps.length > 0
                        && (active.plan as { mode?: string }).mode === "plan" ? (
                        <div className="agents-plan-ready">
                          <ol>
                            {((active.plan as { steps: Array<{ action?: string; detail?: string }> }).steps).map((st, i) => (
                              <li key={i}><strong>{st.action}</strong>{st.detail ? <span> {st.detail}</span> : null}</li>
                            ))}
                          </ol>
                          <button
                            type="button"
                            className="set-btn set-btn-primary"
                            disabled={busy}
                            onClick={() => {
                              const steps = (active.plan as { steps?: Array<{ action?: string; detail?: string }> }).steps || [];
                              const title = String((active.plan as { title?: string }).title || "Implement plan");
                              setMode("agent");
                              setGoal(`${title}\n\n${steps.map((st, i) => `${i + 1}. ${st.action || ""}${st.detail ? ` — ${st.detail}` : ""}`).join("\n")}\n\nOriginal ask: ${active.goal}`);
                              toast({ title: "Plan is in the message bar", body: "Check it, then send to build it.", tone: "info" });
                            }}
                          >
                            Build with Agent
                          </button>
                        </div>
                      ) : null}
                      {fileChanges.length > 0 ? (
                        <div className="agents-diffs">
                          <div className="agents-rail-label">File changes</div>
                          <div className="cta-row">
                            <button
                              type="button"
                              className="primary"
                              onClick={() =>
                                void (async () => {
                                  for (const c of fileChanges) {
                                    try {
                                      await api.acceptCheckpoint(selectedProject, active.id, c.path);
                                    } catch {
                                      /* continue */
                                    }
                                  }
                                  setFileChanges([]);
                                  toast({ title: "Kept all changes", tone: "success" });
                                })()
                              }
                            >
                              Keep all
                            </button>
                            <button
                              type="button"
                              onClick={() =>
                                void (async () => {
                                  for (const c of fileChanges) {
                                    try {
                                      await api.restoreCheckpoint(selectedProject, active.id, c.path);
                                    } catch {
                                      /* continue remaining */
                                    }
                                  }
                                  setFileChanges([]);
                                  toast({ title: "Rejected all changes", tone: "info" });
                                })()
                              }
                            >
                              Reject all
                            </button>
                          </div>
                          {fileChanges.map((c, i) => (
                            <div key={`${c.path}-${i}`} className="agents-diff">
                              <strong>{c.path}</strong>
                              {typeof c.before === "string" && typeof c.after === "string" ? (
                                <div style={{ height: 200, margin: "0.5rem 0" }}>
                                  <DiffEditor
                                    height="200px"
                                    theme={theme === "dark" ? "vs-dark" : "light"}
                                    original={c.before}
                                    modified={c.after}
                                    options={{ readOnly: true, renderSideBySide: true, minimap: { enabled: false } }}
                                  />
                                </div>
                              ) : (
                                <pre>{c.diff}</pre>
                              )}
                              <div className="cta-row">
                                <button
                                  type="button"
                                  className="primary"
                                  onClick={() =>
                                    void api
                                      .acceptCheckpoint(selectedProject, active.id, c.path)
                                      .then(() => {
                                        setFileChanges((prev) => prev.filter((_, idx) => idx !== i));
                                        toast({ title: "Kept change", body: c.path, tone: "success" });
                                      })
                                      .catch((e) => toast({ title: "Keep failed", body: e.message, tone: "error" }))
                                  }
                                >
                                  Keep
                                </button>
                                <button
                                  type="button"
                                  onClick={() =>
                                    void api
                                      .restoreCheckpoint(selectedProject, active.id, c.path)
                                      .then(() => {
                                        setFileChanges((prev) => prev.filter((_, idx) => idx !== i));
                                        toast({ title: "Rejected change", body: c.path, tone: "info" });
                                      })
                                      .catch((e) => toast({ title: "Reject failed", body: e.message, tone: "error" }))
                                  }
                                >
                                  Reject
                                </button>
                              </div>
                              {c.hunks && c.hunks.length > 0 && typeof c.before === "string" && typeof c.after === "string" ? (
                                <div className="agents-hunks">
                                  <div className="agents-rail-label">Hunks</div>
                                  {c.hunks
                                    .filter((h) => !(c.rejectedHunks || []).includes(h.index))
                                    .map((h) => (
                                      <div key={h.index} className="agents-hunk">
                                        <span className="muted micro">
                                          #{h.index} {h.tag}
                                        </span>
                                        <pre className="agents-hunk-pre">{(h.after || h.before || "").slice(0, 400)}</pre>
                                        <div className="cta-row">
                                          <button
                                            type="button"
                                            className="primary"
                                            onClick={() =>
                                              void api
                                                .applyHunk(selectedProject, {
                                                  path: c.path,
                                                  before: c.before!,
                                                  after: c.after!,
                                                  hunk_index: h.index,
                                                  action: "keep",
                                                  checkpoint_task_id: active.id,
                                                })
                                                .then((res) => {
                                                  setFileChanges((prev) =>
                                                    prev.map((fc, idx) =>
                                                      idx === i
                                                        ? {
                                                            ...fc,
                                                            before: res.before,
                                                            after: res.content,
                                                            diff: res.diff,
                                                            rejectedHunks: [],
                                                            hunks: (res.remaining_hunks || []).map((rh) => ({
                                                              index: rh.index,
                                                              tag: rh.tag,
                                                              before: rh.before,
                                                              after: rh.after,
                                                            })),
                                                          }
                                                        : fc,
                                                    ),
                                                  );
                                                  toast({ title: `Kept hunk #${h.index}`, tone: "success" });
                                                })
                                                .catch((e) => toast({ title: "Hunk keep failed", body: e.message, tone: "error" }))
                                            }
                                          >
                                            Keep hunk
                                          </button>
                                          <button
                                            type="button"
                                            onClick={() =>
                                              void api
                                                .applyHunk(selectedProject, {
                                                  path: c.path,
                                                  before: c.before!,
                                                  after: c.after!,
                                                  hunk_index: h.index,
                                                  action: "reject",
                                                  checkpoint_task_id: active.id,
                                                })
                                                .then((res) => {
                                                  setFileChanges((prev) =>
                                                    prev.map((fc, idx) =>
                                                      idx === i
                                                        ? {
                                                            ...fc,
                                                            before: res.before ?? fc.before,
                                                            after: res.content,
                                                            diff: res.diff,
                                                            rejectedHunks: [],
                                                            hunks: (res.remaining_hunks || []).map((rh) => ({
                                                              index: rh.index,
                                                              tag: rh.tag,
                                                              before: rh.before,
                                                              after: rh.after,
                                                            })),
                                                          }
                                                        : fc,
                                                    ),
                                                  );
                                                  toast({ title: `Rejected hunk #${h.index}`, tone: "info" });
                                                })
                                                .catch((e) => toast({ title: "Hunk reject failed", body: e.message, tone: "error" }))
                                            }
                                          >
                                            Reject hunk
                                          </button>
                                        </div>
                                      </div>
                                    ))}
                                </div>
                              ) : null}
                            </div>
                          ))}
                        </div>
                      ) : null}
                      <div className="agents-task-actions">
                        {LIVE.has(active.status) && active.status !== "paused" ? (
                          <button type="button" className="set-btn" onClick={() => void api.pauseTask(active.id).then(() => refreshTasks(selectedProject))}>Pause</button>
                        ) : null}
                        {active.status === "paused" || active.pause_requested ? (
                          <button type="button" className="set-btn set-btn-primary" onClick={() => void api.resumeTask(active.id).then(() => refreshTasks(selectedProject))}>Resume</button>
                        ) : null}
                        {LIVE.has(active.status) ? (
                          <button type="button" className="set-btn" onClick={() => void api.cancelTask(active.id).then(() => refreshTasks(selectedProject))}>Stop</button>
                        ) : null}
                        <Link className="set-btn" to={`/app/ide/${selectedProject}`}>Open in IDE</Link>
                      </div>
                    </article>
                  ) : null}
                </div>
                <div className="agents-composer-dock">
                  {pending && <TrustCard pending={pending} onCancel={() => setPending(null)}
                    onContinue={() => { const id = pending.kind === "trust" ? pending.project.id : ""; setPending(null); void trustProject(id).then(() => onRun(true)); }} />}
                  <div className="agents-composer-inner">{composer}</div>
                  {attachNote ? <p className="muted micro agents-attach-note">{attachNote}</p> : null}
                  {error ? <div className="error agents-attach-note">{error}</div> : null}
                </div>
              </>
            );
          })()}
        </main>
        {computerOpen && selectedProject ? <CloudPanel projectId={selectedProject} /> : null}
      </div>
    </div>
  );
}
