import { useCallback, useEffect, useMemo, useRef, useState, type SetStateAction } from "react";
import WorkTrail from "./WorkTrail";
import ConfirmDialog from "./ConfirmDialog";
import MissionRunHistory from "./MissionRunHistory";
import { validRunOnceTime } from "../lib/routineSchedule";
import WorkProof from "./WorkProof";
import WorkProofLibrary from "./WorkProofLibrary";
import WorkRoutineLibrary from "./WorkRoutineLibrary";
import WorkCommandCenter from "./WorkCommandCenter";
import WorkDecisionInbox from "./WorkDecisionInbox";
import ArtifactWorkspace from "./ArtifactWorkspace";
import MissionRunEventControls from "./MissionRunEventControls";
import MissionCancellationRecovery from "./MissionCancellationRecovery";
import MissionFinanceConditionControls from "./MissionFinanceConditionControls";
import MissionDeliverableControls from "./MissionDeliverableControls";
import { buildMissionRequirements } from "../lib/missionRequirements";
import WorkRunControls from "./WorkRunControls";
import WorkRunStatus from "./WorkRunStatus";
import WorkRunResult from "./WorkRunResult";
import ResearchBudget from "./ResearchBudget";
import WorkBudgetControls from "./WorkBudgetControls";
import { parseWorkBudget, workBudgetError, type WorkBudgetDraft } from "../lib/workBudget";
import { loadSelectedProof } from "../lib/workProofLoad";
import { loadWorkSnapshot, refreshWorkState, startWorkPolling } from "../lib/workPolling";
import { createWorkSelectionGate } from "../lib/workSelection";
import { workStepLabel } from "../lib/workStepLabel";
import { initialWorkRunId } from "../lib/workRunLink";
import WorkDecisionControls from "./WorkDecisionControls";
import WorkActionReview from "./WorkActionReview";
import { browserDecisionDetails, canApproveBrowserAction } from "../lib/browserDecision";
import {
  ApiError,
  approveWorkJobStep,
  approveWorkAction,
  cancelWorkJob,
  changeWorkMissionState,
  configureWorkMissionWebhook,
  configureWorkMissionRunEvent,
  createWorkAction,
  createWorkJob,
  runWorkJob,
  createWorkMission,
  createWorkSession,
  deleteWorkSession,
  downloadEditableArtifact,
  downloadGeneratedArtifact,
  getWorkSession,
  getWorkScreenshot,
  getWorkJob,
  getWorkJobProof,
  listProjects,
  listWorkJobs,
  listWorkMissions,
  listWorkSessions,
  pauseWorkJob,
  resumeWorkJob,
  refreshWorkDecision,
  rejectWorkJobStep,
  rejectWorkAction,
  revokeWorkMissionWebhook,
  retryWorkAction,
  triggerWorkMission,
  workMissionWebhookUrl,
  type Project,
  type WorkAction,
  type WorkForm,
  type WorkJob,
  type WorkJobStep,
  type WorkMission,
  type WorkMissionDeliverableKind,
  type WorkPage,
  type WorkSession,
} from "../lib/api";

function message(error: unknown) {
  if (error instanceof ApiError && error.status >= 500) return "Falcon Work is temporarily unavailable. Your task draft is preserved; please try again shortly.";
  return error instanceof ApiError || error instanceof Error ? error.message : "Falcon Work could not complete this step.";
}

function canRetryBrowserAction(action: WorkAction, session: WorkSession) {
  return action.status === "failed" && (session.runtime_mode === "interactive"
    ? action.action_type === "navigate"
    : ["navigate", "read", "submit_form"].includes(action.action_type));
}

function codeChanges(step: WorkJobStep) {
  const source = step.kind === "code_proposal" ? step.result : step.kind === "code_apply" ? step.input : null;
  if (!source || typeof source !== "object") return [];
  const changes = (source as { changes?: unknown }).changes;
  if (!Array.isArray(changes)) return [];
  return changes.filter((item): item is { path?: string; new_path?: string; operation?: string; diff?: string } =>
    Boolean(item && typeof item === "object"));
}

function BrowserDecisionReview({ action }: { action: WorkAction }) {
  return <details className="work-browser-decision" open>
    <summary>Review exact browser action before deciding</summary>
    <dl>{browserDecisionDetails(action).map(detail => <div key={detail.label}>
      <dt>{detail.label}</dt><dd>{detail.value}</dd>
    </div>)}</dl>
    <p>The destination may act before Falcon receives a response. If the result is uncertain, Falcon will require review instead of retrying.</p>
  </details>;
}

type WorkSurface = "work" | "missions" | "runs" | "live-view" | "decisions" | "proof" | "routines";

export default function WorkView({ view = "runs", onNavigate, onRegisterLeaveCheck }: {
  view?: WorkSurface;
  onNavigate?: (surface: WorkSurface | "artifacts" | "connectors") => void;
  onRegisterLeaveCheck?: (check: (() => Promise<boolean>) | null) => void;
} = {}) {
  const viewRef = useRef(view);
  viewRef.current = view;
  const showRun = (requestedView: WorkSurface) => {
    if (requestedView !== "runs" && viewRef.current === requestedView) onNavigate?.("runs");
  };
  const editorLeaveCheck = useRef<(() => Promise<boolean>) | null>(null);
  const registerEditorLeaveCheck = useCallback((check: (() => Promise<boolean>) | null) => { editorLeaveCheck.current = check; onRegisterLeaveCheck?.(check); }, [onRegisterLeaveCheck]);
  const allowEditorLeave = async () => !editorLeaveCheck.current || await editorLeaveCheck.current();
  useEffect(() => {
    return () => onRegisterLeaveCheck?.(null);
  }, [onRegisterLeaveCheck]);
  const [jobs, updateJobs] = useState<WorkJob[]>([]);
  const [missions, updateMissions] = useState<WorkMission[]>([]);
  const jobListGate = useRef(createWorkSelectionGate());
  const missionListGate = useRef(createWorkSelectionGate());
  const setJobs = useCallback((value: SetStateAction<WorkJob[]>) => {
    jobListGate.current.invalidate(); updateJobs(value);
  }, []);
  const setMissions = useCallback((value: SetStateAction<WorkMission[]>) => {
    missionListGate.current.invalidate(); updateMissions(value);
  }, []);
  useEffect(() => () => {
    jobListGate.current.invalidate(); missionListGate.current.invalidate();
  }, []);
  const [missionTitle, setMissionTitle] = useState("");
  const [missionObjective, setMissionObjective] = useState("");
  const [missionCriteria, setMissionCriteria] = useState("");
  const [requireVerifiedRun, setRequireVerifiedRun] = useState(true);
  const [missionDeliverables, setMissionDeliverables] = useState<WorkMissionDeliverableKind[]>([]);
  const [missionSchedule, setMissionSchedule] = useState("");
  const [missionOnce, setMissionOnce] = useState("");
  const [missionDeadline, setMissionDeadline] = useState("");
  const [missionRunCap, setMissionRunCap] = useState(30);
  const [missionBudgetDraft, setMissionBudgetDraft] = useState<WorkBudgetDraft>({});
  const [webhookCaps, setWebhookCaps] = useState<Record<string, number>>({});
  const [eventSources, setEventSources] = useState<Record<string, string>>({});
  const [webhookCredential, setWebhookCredential] = useState<{ missionId: string; token: string; url: string } | null>(null);
  const [selectedJob, updateSelectedJob] = useState<WorkJob | null>(null);
  const selectedRunGate = useRef(createWorkSelectionGate());
  const setSelectedJob = useCallback((value: SetStateAction<WorkJob | null>) => {
    selectedRunGate.current.invalidate(); updateSelectedJob(value);
  }, []);
  const [editingDeliverable, setEditingDeliverable] = useState<string | null>(null);
  const selectionGate = useRef(createWorkSelectionGate());
  useEffect(() => () => {
    selectionGate.current.invalidate(); selectedRunGate.current.invalidate();
  }, []);
  const [goal, setGoal] = useState("");
  useEffect(() => {
    try {
      const draft = sessionStorage.getItem("falcon_work_draft");
      if (!draft) return;
      sessionStorage.removeItem("falcon_work_draft");
      setGoal(draft);
    } catch {
      /* sessionStorage unavailable */
    }
  }, []);
  const [jobKind, setJobKind] = useState<"general" | "coding_v1">("general");
  const [codingGrants, setCodingGrants] = useState<string[]>([]);
  const [jobBudgetDraft, setJobBudgetDraft] = useState<WorkBudgetDraft>({});
  const [jobProof, setJobProof] = useState<{runId: string; value: Record<string, unknown>} | null>(null);
  const [sessions, setSessions] = useState<WorkSession[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [selected, setSelected] = useState<WorkSession | null>(null);
  const [page, setPage] = useState<WorkPage | null>(null);
  const [url, setUrl] = useState("");
  const [runtimeMode, setRuntimeMode] = useState<"public_http" | "interactive">("interactive");
  const [screenshotUrl, setScreenshotUrl] = useState<string | null>(null);
  const [selectedRef, setSelectedRef] = useState("");
  const [interactiveValue, setInteractiveValue] = useState("");
  const [projectId, setProjectId] = useState("");
  const [formIndex, setFormIndex] = useState(0);
  const [fields, setFields] = useState<Record<string, string>>({});
  const [busy, updateBusy] = useState(false);
  const setBusy = useCallback((value: boolean) => {
    // Invalidate reads synchronously, before React commits effect cleanup.
    if (value) selectedRunGate.current.invalidate();
    updateBusy(value);
  }, []);
  const [loading, setLoading] = useState(true);
  const [activityAvailable, setActivityAvailable] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [webhookRevokeTarget, setWebhookRevokeTarget] = useState<WorkMission | null>(null);
  const [webhookRevokeError, setWebhookRevokeError] = useState<string | null>(null);
  const webhookRevocationPending = useRef(false);
  const [missionCancelTarget, setMissionCancelTarget] = useState<WorkMission | null>(null);
  const [missionCancelError, setMissionCancelError] = useState<string | null>(null);
  const missionCancellationPending = useRef(false);
  const [cancelTarget, setCancelTarget] = useState<{ id: string; title: string } | null>(null);
  const [cancelError, setCancelError] = useState<string | null>(null);
  const cancellationPending = useRef(false);
  const [sessionDeleteTarget, setSessionDeleteTarget] = useState<{ id: string; url: string } | null>(null);
  const [sessionDeleteError, setSessionDeleteError] = useState<string | null>(null);
  const sessionDeletionPending = useRef(false);
  const [rejectionTarget, setRejectionTarget] = useState<{ jobId: string; stepId: string; scopeHash: string; title: string } | null>(null);
  const [rejectionError, setRejectionError] = useState<string | null>(null);
  const rejectionPending = useRef(false);

  async function refreshMissionList() {
    const current = missionListGate.current.begin();
    try {
      const next = await listWorkMissions();
      if (current()) setMissions(next);
    } catch (cause) { if (current()) throw cause; }
  }

  const load = useCallback(async () => {
    const initialSelectionCurrent = selectionGate.current.capture();
    const jobsCurrent = jobListGate.current.begin();
    const missionsCurrent = missionListGate.current.begin();
    setLoading(true); setError(null);
    try {
      const [nextSessions, nextProjects, nextJobs, nextMissions] = await Promise.all([listWorkSessions(), listProjects(), listWorkJobs(), listWorkMissions()]);
      setSessions(nextSessions); setProjects(nextProjects);
      if (jobsCurrent()) setJobs(nextJobs);
      if (missionsCurrent()) setMissions(nextMissions);
      setActivityAvailable(true);
      if (!projectId && nextProjects[0]) setProjectId(nextProjects[0].id);
      if (!selectedJob && initialSelectionCurrent()) {
        const initialId = initialWorkRunId(window.location.href, nextJobs);
        if (initialId) {
          const initialJob = await loadWorkSnapshot(() => getWorkJob(initialId), initialSelectionCurrent);
          if (initialJob !== undefined && initialSelectionCurrent()) setSelectedJob(current => current ?? initialJob);
        }
      }
      if (!selected && nextSessions[0]) {
        const detail = await getWorkSession(nextSessions[0].id); setSelected(detail);
      }
    } catch (loadError) { setError(message(loadError)); }
    finally { setLoading(false); }
  }, [selected, selectedJob, projectId]);
  useEffect(() => { void load(); }, []);
  useEffect(() => {
    if (loading || !activityAvailable) return;
    // Routines and other clients can create Runs without changing this selection.
    // Refresh persisted activity; never select or execute a Run as a polling side effect.
    return startWorkPolling(async () => {
      const jobsCurrent = jobListGate.current.begin();
      const missionsCurrent = missionListGate.current.begin();
      // A failed list must not schedule another cycle while its sibling is pending.
      const [jobResult, missionResult] = await Promise.allSettled([
        loadWorkSnapshot(listWorkJobs, jobsCurrent),
        loadWorkSnapshot(listWorkMissions, missionsCurrent),
      ]);
      if (jobResult.status === "rejected" && jobsCurrent()) throw jobResult.reason;
      if (missionResult.status === "rejected" && missionsCurrent()) throw missionResult.reason;
      return {
        jobs: jobResult.status === "fulfilled" ? jobResult.value : undefined,
        missions: missionResult.status === "fulfilled" ? missionResult.value : undefined,
        jobsCurrent, missionsCurrent,
      };
    }, next => {
      if (next.jobs !== undefined && next.jobsCurrent()) setJobs(next.jobs);
      if (next.missions !== undefined && next.missionsCurrent()) setMissions(next.missions);
    }, pollError => setError(message(pollError)), {
      schedule: (callback, delay) => window.setTimeout(callback, delay),
      cancel: handle => window.clearTimeout(handle),
    }, 10000);
  }, [loading, activityAvailable]);
  useEffect(() => {
    if (busy || !selectedJob?.id || (!selectedJob.worker_active && !["queued", "pending", "created", "planning", "running", "repairing", "verifying"].includes(selectedJob.status))) return;
    const id = selectedJob.id;
    let current = () => false;
    return startWorkPolling(async () => {
      current = selectedRunGate.current.begin();
      return loadWorkSnapshot(() => getWorkJob(id), current);
    }, next => {
      if (next !== undefined && current()) {
        setSelectedJob(current => current?.id === next.id ? next : current);
        setJobs(current => current.map(item => item.id === next.id ? next : item));
      }
    }, pollError => { if (current()) setError(message(pollError)); }, {
      schedule: (callback, delay) => window.setTimeout(callback, delay),
      cancel: handle => window.clearTimeout(handle),
    });
  }, [selectedJob?.id, selectedJob?.status, selectedJob?.worker_active, busy]);
  useEffect(() => {
    if (!selectedJob?.id || !["completed", "failed", "cancelled", "needs_attention"].includes(selectedJob.status)) return;
    // A selected historical Run may be outside every recent Mission snapshot.
    const current = missionListGate.current.begin();
    return refreshWorkState(listWorkMissions, next => {
      if (current()) setMissions(next);
    }, refreshError => { if (current()) setError(message(refreshError)); });
  }, [selectedJob?.id, selectedJob?.status]);
  useEffect(() => {
    setJobProof(null);
    if (!selectedJob?.proof_available) return;
    const runId = selectedJob.id;
    return loadSelectedProof(() => getWorkJobProof(runId), value => setJobProof({runId, value}), proofError => setError(message(proofError)));
  }, [selectedJob?.id, selectedJob?.proof_available]);

  const actions = selected?.actions || [];
  const latestForms = useMemo(() => {
    if (page?.forms) return page.forms;
    for (let index = actions.length - 1; index >= 0; index -= 1) {
      const value = actions[index].result?.forms;
      if (Array.isArray(value)) return value as WorkForm[];
    }
    return [];
  }, [actions, page]);
  const form = latestForms[formIndex];

  async function updateScreenshot(session: WorkSession) {
    if (session.runtime_mode !== "interactive" || !session.screenshot_available) return;
    const blob = await getWorkScreenshot(session.id);
    const next = URL.createObjectURL(blob);
    setScreenshotUrl(current => { if (current) URL.revokeObjectURL(current); return next; });
  }

  async function startJob() {
    const requestedView = view;
    if (!projectId || !goal.trim()) return;
    if (!await allowEditorLeave()) return;
    const currentSelection = selectionGate.current.begin();
    setBusy(true); setError(null);
    try {
      const created = await createWorkJob(projectId, goal.trim(), jobKind, jobKind === "coding_v1" ? codingGrants : [], parseWorkBudget(jobBudgetDraft));
      let started = created;
      try {
        started = await runWorkJob(created.id);
      } catch (runError) {
        // Job is durable even if the worker queue rejects the start request.
        if (currentSelection()) setError(`${message(runError)} The Run was created and remains available under Runs.`);
      }
      setJobs(current => [started, ...current.filter(job => job.id !== started.id)]);
      if (currentSelection()) { setSelectedJob(started); setGoal(""); showRun(requestedView); }
    } catch (jobError) { if (currentSelection()) setError(message(jobError)); }
    finally { if (currentSelection()) setBusy(false); }
  }

  async function saveMission() {
    if (!projectId || !missionTitle.trim() || !missionObjective.trim()) return;
    if (!validRunOnceTime(missionOnce) || (missionOnce.trim() && missionSchedule.trim())) {
      setError("Choose cron or a future one-time timestamp with an explicit timezone, not both."); return;
    }
    if (!validRunOnceTime(missionDeadline)) {
      setError("Enter a future Mission deadline with an explicit timezone, or leave it blank."); return;
    }
    setBusy(true); setError(null);
    try {
      const criteria = buildMissionRequirements(missionCriteria, requireVerifiedRun, missionDeliverables);
      const mission = await createWorkMission(projectId, missionTitle.trim(), missionObjective.trim(), criteria,
        missionSchedule.trim() || undefined, missionSchedule.trim() ? missionRunCap : undefined,
        missionOnce.trim() || undefined, parseWorkBudget(missionBudgetDraft), missionDeadline.trim() || undefined);
      setMissions(current => [mission, ...current]);
      setMissionTitle(""); setMissionObjective(""); setMissionCriteria(""); setMissionSchedule("");
      setMissionOnce("");
      setMissionDeadline("");
      setMissionDeliverables([]);
      setMissionBudgetDraft({});
    } catch (missionError) { setError(message(missionError)); }
    finally { setBusy(false); }
  }

  async function changeMission(mission: WorkMission, status: "active" | "paused" | "cancelled", confirmed = false) {
    if (status === "cancelled" && !confirmed) {
      setMissionCancelTarget(mission); setMissionCancelError(null); return;
    }
    if (status === "cancelled" && (!missionCancelTarget || missionCancellationPending.current)) return;
    const target = status === "cancelled" ? missionCancelTarget! : mission;
    if (status === "cancelled") missionCancellationPending.current = true;
    setBusy(true); setError(null);
    try {
      const updated = await changeWorkMissionState(target.id, status);
      setMissions(current => current.map(item => item.id === updated.id ? updated : item));
      if (status === "cancelled") setMissionCancelTarget(null);
    } catch (missionError) {
      if (status === "cancelled") setMissionCancelError(message(missionError));
      else setError(message(missionError));
    }
    finally { missionCancellationPending.current = false; setBusy(false); }
  }

  async function startMissionRun(mission: WorkMission) {
    const requestedView = view;
    if (!await allowEditorLeave()) return;
    const currentSelection = selectionGate.current.begin();
    setBusy(true); setError(null);
    try {
      const storageKey = `falcon-mission-trigger:${mission.id}`;
      const triggerKey = window.sessionStorage.getItem(storageKey) || crypto.randomUUID();
      window.sessionStorage.setItem(storageKey, triggerKey);
      const job = await triggerWorkMission(mission.id, triggerKey);
      window.sessionStorage.removeItem(storageKey);
      setJobs(current => [job, ...current]);
      if (currentSelection()) { setSelectedJob(job); showRun(requestedView); }
      await refreshMissionList();
    } catch (missionError) { if (currentSelection()) setError(message(missionError)); }
    finally { if (currentSelection()) setBusy(false); }
  }

  async function configureMissionWebhook(mission: WorkMission) {
    if (mission.webhook_enabled && !window.confirm(`Rotate the webhook token for "${mission.title}"? The previous token will stop working immediately.`)) return;
    const cap = webhookCaps[mission.id] ?? mission.max_webhook_runs ?? 10;
    if (!Number.isInteger(cap) || cap < 1 || cap > 100) { setError("Webhook run cap must be between 1 and 100."); return; }
    setBusy(true); setError(null); setWebhookCredential(null);
    try {
      const credential = await configureWorkMissionWebhook(mission.id, cap);
      setWebhookCredential({ missionId: mission.id, token: credential.token, url: workMissionWebhookUrl(mission.id) });
      await refreshMissionList();
    } catch (webhookError) { setError(message(webhookError)); }
    finally { setBusy(false); }
  }

  async function saveRunEvent(mission: WorkMission, sourceId: string | null) {
    setBusy(true); setError(null);
    try {
      const updated = await configureWorkMissionRunEvent(mission.id, sourceId);
      setMissions(current => current.map(item => item.id === updated.id ? updated : item));
      setEventSources(current => ({ ...current, [mission.id]: updated.event_subscription?.source_job_id || "" }));
    } catch (eventError) { setError(message(eventError)); }
    finally { setBusy(false); }
  }

  async function revokeMissionWebhook(mission: WorkMission, confirmed = false) {
    if (!confirmed) { setWebhookRevokeTarget(mission); setWebhookRevokeError(null); return; }
    if (!webhookRevokeTarget || webhookRevocationPending.current) return;
    const target = webhookRevokeTarget;
    webhookRevocationPending.current = true;
    setBusy(true); setError(null);
    try {
      await revokeWorkMissionWebhook(target.id);
    } catch (webhookError) {
      setWebhookRevokeError(message(webhookError));
      webhookRevocationPending.current = false; setBusy(false); return;
    }
    setWebhookCredential(current => current?.missionId === target.id ? null : current);
    setWebhookRevokeTarget(null);
    try { await refreshMissionList(); }
    catch { setError("The webhook was revoked, but the updated Mission could not be loaded. Refresh Work activity to see its current state."); }
    finally { webhookRevocationPending.current = false; setBusy(false); }
  }

  async function selectJob(id: string) {
    const requestedView = view;
    if (id !== selectedJob?.id && !await allowEditorLeave()) return;
    const current = selectionGate.current.begin();
    setBusy(true);
    try {
      const next = await getWorkJob(id);
      if (current()) { setSelectedJob(next); setError(null); showRun(requestedView); }
    }
    catch (jobError) { if (current()) setError(message(jobError)); }
    finally { if (current()) setBusy(false); }
  }

  async function refreshJob() {
    if (!selectedJob) return;
    const id = selectedJob.id;
    setBusy(true); setError(null);
    try {
      const next = await getWorkJob(id);
      setSelectedJob(current => current?.id === id ? next : current);
      setJobs(current => current.map(item => item.id === id ? next : item));
    } catch (jobError) { setError(message(jobError)); }
    finally { setBusy(false); }
  }

  async function continueJob() {
    if (!selectedJob) return;
    setBusy(true); setError(null);
    try {
      const next = await resumeWorkJob(selectedJob.id); setSelectedJob(current => current?.id === next.id ? next : current);
      setJobs(current => current.map(item => item.id === next.id ? next : item));
    } catch (jobError) { setError(message(jobError)); }
    finally { setBusy(false); }
  }

  async function pauseSelectedJob() {
    if (!selectedJob) return;
    const id = selectedJob.id;
    setBusy(true); setError(null);
    try {
      const next = await pauseWorkJob(id);
      setSelectedJob(current => current?.id === id ? next : current);
      setJobs(current => current.map(item => item.id === id ? next : item));
    } catch (jobError) { setError(message(jobError)); }
    finally { setBusy(false); }
  }

  async function stopJob() {
    if (!cancelTarget || cancellationPending.current) return;
    const id = cancelTarget.id;
    cancellationPending.current = true;
    setCancelError(null);
    setBusy(true);
    try {
      const next = await cancelWorkJob(id); setSelectedJob(current => current?.id === next.id ? next : current);
      setJobs(current => current.map(item => item.id === next.id ? next : item)); setError(null);
      setCancelTarget(null);
    } catch { setCancelError("Falcon could not confirm cancellation. Check the run status before retrying."); }
    finally { cancellationPending.current = false; setBusy(false); }
  }

  async function approveJobStep(stepId: string, scopeHash: string, confirmationScopeHash?: string) {
    if (!selectedJob) return;
    setBusy(true); setError(null);
    try {
      await approveWorkJobStep(selectedJob.id, stepId, scopeHash, confirmationScopeHash);
      const next = await resumeWorkJob(selectedJob.id); setSelectedJob(current => current?.id === next.id ? next : current);
      setJobs(current => current.map(item => item.id === next.id ? next : item));
    } catch (jobError) { setError(message(jobError)); }
    finally { setBusy(false); }
  }

  async function rejectJobStep(stepId: string, scopeHash: string, confirmed = false) {
    if (!confirmed) {
      if (selectedJob) {
        setRejectionError(null);
        setRejectionTarget({ jobId: selectedJob.id, stepId, scopeHash, title: selectedJob.steps?.find(step => step.id === stepId)?.title || "Selected action" });
      }
      return;
    }
    if (!rejectionTarget || rejectionPending.current) return;
    const target = rejectionTarget;
    rejectionPending.current = true;
    setRejectionError(null);
    setBusy(true); setError(null);
    try {
      await rejectWorkJobStep(target.jobId, target.stepId, target.scopeHash);
    } catch {
      setRejectionError("Falcon could not confirm rejection. Check the action status before retrying.");
      rejectionPending.current = false; setBusy(false); return;
    }
    setRejectionTarget(null);
    try {
      const next = await getWorkJob(target.jobId); setSelectedJob(current => current?.id === next.id ? next : current);
      setJobs(current => current.map(item => item.id === next.id ? next : item));
    } catch { setError("The action was rejected, but the updated run could not be loaded. Refresh the run to see its latest status."); }
    finally { rejectionPending.current = false; setBusy(false); }
  }

  async function refreshJobDecision(stepId: string, scopeHash: string) {
    if (!selectedJob) return;
    setBusy(true); setError(null);
    try {
      const next = await refreshWorkDecision(selectedJob.id, stepId, scopeHash);
      setSelectedJob(current => current?.id === next.id ? next : current);
      setJobs(current => current.map(item => item.id === next.id ? next : item));
    } catch (jobError) { setError(message(jobError)); }
    finally { setBusy(false); }
  }

  async function open() {
    setBusy(true); setError(null);
    try {
      const session = await createWorkSession(url.trim(), projectId || undefined, runtimeMode);
      setSelected(session); setPage(session.page || null); setSessions(current => [session, ...current]); setFields({});
      await updateScreenshot(session);
    } catch (openError) { setError(message(openError)); }
    finally { setBusy(false); }
  }

  async function selectSession(id: string) {
    setBusy(true);
    try { const detail = await getWorkSession(id); setSelected(detail); setUrl(detail.current_url); setPage(detail.page || null); setError(null); await updateScreenshot(detail); }
    catch (selectError) { setError(message(selectError)); }
    finally { setBusy(false); }
  }

  async function removeSession(confirmed = false) {
    if (!confirmed) {
      if (selected) { setSessionDeleteError(null); setSessionDeleteTarget({ id: selected.id, url: selected.current_url }); }
      return;
    }
    if (!sessionDeleteTarget || sessionDeletionPending.current) return;
    const id = sessionDeleteTarget.id;
    sessionDeletionPending.current = true;
    setSessionDeleteError(null);
    setBusy(true);
    try {
      await deleteWorkSession(id);
      setSessions(current => current.filter(item => item.id !== id));
      if (selected?.id === id) { setSelected(null); setPage(null); setFields({}); }
      setSessionDeleteTarget(null); setError(null);
    } catch { setSessionDeleteError("Session could not be deleted. Check the session list before retrying."); }
    finally { sessionDeletionPending.current = false; setBusy(false); }
  }

  async function navigate() {
    if (!selected) return;
    setBusy(true);
    try {
      const result = await createWorkAction(selected.id, { action_type: "navigate", url: url.trim() });
      setPage(result.page || null); const detail = await getWorkSession(selected.id); setSelected(detail); setError(null); await updateScreenshot(detail);
    } catch (actionError) { setError(message(actionError)); setSelected(await getWorkSession(selected.id).catch(() => selected)); }
    finally { setBusy(false); }
  }

  async function interact(action_type: "observe" | "click" | "type" | "select" | "upload" | "scroll" | "press", ref?: string) {
    if (!selected) return;
    setBusy(true); setError(null);
    try {
      const result = await createWorkAction(selected.id, {
        action_type, ref, value: action_type === "scroll" ? "700" : interactiveValue,
        key: action_type === "press" ? "Enter" : undefined,
        project_file: action_type === "upload" ? interactiveValue : undefined,
      });
      if (result.page) setPage(result.page);
      const detail = await getWorkSession(selected.id); setSelected(detail); await updateScreenshot(detail);
    } catch (actionError) { setError(message(actionError)); setSelected(await getWorkSession(selected.id).catch(() => selected)); }
    finally { setBusy(false); }
  }

  async function prepareForm() {
    if (!selected || !form) return;
    setBusy(true);
    try {
      await createWorkAction(selected.id, { action_type: "submit_form", url: form.action, method: form.method, fields });
      setSelected(await getWorkSession(selected.id)); setError(null);
    } catch (actionError) { setError(message(actionError)); setSelected(await getWorkSession(selected.id).catch(() => selected)); }
    finally { setBusy(false); }
  }

  async function retry(action: WorkAction) {
    if (!selected) return;
    setBusy(true);
    try {
      const result = await retryWorkAction(selected.id, action.id);
      if (result.page) { setPage(result.page); setUrl(result.page.url); }
      setSelected(await getWorkSession(selected.id)); setError(null);
    } catch (retryError) { setError(message(retryError)); setSelected(await getWorkSession(selected.id).catch(() => selected)); }
    finally { setBusy(false); }
  }

  async function approve(action: WorkAction) {
    if (!selected) return;
    setBusy(true);
    try {
      const result = await approveWorkAction(selected.id, action.id);
      setPage(result.page || null); setSelected(await getWorkSession(selected.id)); setUrl(result.page?.url || selected.current_url); setError(null);
    } catch (actionError) { setError(message(actionError)); setSelected(await getWorkSession(selected.id).catch(() => selected)); }
    finally { setBusy(false); }
  }

  async function reject(action: WorkAction) {
    if (!selected) return;
    setBusy(true);
    try {
      await rejectWorkAction(selected.id, action.id);
      setSelected(await getWorkSession(selected.id)); setError(null);
    } catch (actionError) { setError(message(actionError)); setSelected(await getWorkSession(selected.id).catch(() => selected)); }
    finally { setBusy(false); }
  }

  async function downloadJobArtifact(artifact: WorkJob["artifacts"][number]) {
    setError(null);
    try {
      if (["document", "report", "memo", "website", "code"].includes(artifact.kind) && artifact.version) {
        await downloadEditableArtifact(artifact.id, "docx", artifact.title);
      } else {
        await downloadGeneratedArtifact(artifact.title);
      }
    } catch (artifactError) { setError(message(artifactError)); }
  }

  return <div className="work-console">
    {webhookRevokeTarget && <ConfirmDialog title={`Revoke webhook for ${webhookRevokeTarget.title}?`} description="External senders using this webhook will no longer be able to start Runs. Existing Runs and completed work are retained." confirmLabel="Revoke webhook" cancelLabel="Keep webhook" busy={busy} error={webhookRevokeError} onConfirm={() => { void revokeMissionWebhook(webhookRevokeTarget, true); }} onCancel={() => { if (!webhookRevocationPending.current) setWebhookRevokeTarget(null); }} />}
    {missionCancelTarget && <ConfirmDialog title={`Stop Mission ${missionCancelTarget.title}?`} description="Stop this Mission and its unfinished Runs. Completed work remains available. External actions already performed cannot be undone." confirmLabel="Stop Mission" cancelLabel="Keep Mission" busy={busy} error={missionCancelError} onConfirm={() => { void changeMission(missionCancelTarget, "cancelled", true); }} onCancel={() => { if (!missionCancellationPending.current) setMissionCancelTarget(null); }} />}
    {rejectionTarget && <ConfirmDialog title={`Reject ${rejectionTarget.title}?`} description="Reject this exact reviewed action and cancel the remaining run. Previously completed work is retained; external actions already performed cannot be undone." confirmLabel="Reject action" cancelLabel="Keep reviewing" busy={busy} error={rejectionError} onConfirm={() => { void rejectJobStep(rejectionTarget.stepId, rejectionTarget.scopeHash, true); }} onCancel={() => { if (!rejectionPending.current) setRejectionTarget(null); }} />}
    {sessionDeleteTarget && <ConfirmDialog title="Delete browser session?" description={`Permanently remove the session for ${sessionDeleteTarget.url} and its action history. External actions already performed will not be undone.`} confirmLabel="Delete session" busy={busy} error={sessionDeleteError} onConfirm={() => { void removeSession(true); }} onCancel={() => { if (!sessionDeletionPending.current) setSessionDeleteTarget(null); }} />}
    {cancelTarget && <ConfirmDialog title={`Cancel ${cancelTarget.title}?`} description="Stop the remaining work for this run. Completed evidence is retained. External actions already performed cannot be undone." confirmLabel="Cancel run" cancelLabel="Keep run" busy={busy} error={cancelError} onConfirm={() => { void stopJob(); }} onCancel={() => { if (!cancellationPending.current) setCancelTarget(null); }} />}
    <button type="button" className="soft-button" disabled={busy || loading} onClick={() => void load()}>Refresh Work activity</button>
    {error && <div className="finance-error" role="alert"><span>{error}</span><button type="button" className="soft-button" disabled={busy} onClick={() => { setError(null); void load(); }}>Retry</button></div>}
    {view === "work" && <WorkCommandCenter jobs={jobs} missions={missions} loading={loading} available={activityAvailable} busy={busy}
      onOpenRun={id => void selectJob(id)} onNavigate={surface => onNavigate?.(surface)} />}
    {view === "decisions" && <WorkDecisionInbox busy={busy} onOpenRun={id => void selectJob(id)} />}
    {view === "proof" && <WorkProofLibrary busy={busy} onOpenRun={id => void selectJob(id)} />}
    {view === "routines" && <WorkRoutineLibrary busy={busy}
      onRegisterLeaveCheck={registerEditorLeaveCheck}
      onConfigure={() => onNavigate?.("missions")} onOpenRun={id => void selectJob(id)} onState={async (mission, status) => { await changeMission(mission, status); }} />}
    {view !== "work" && loading && <p role="status">Loading persisted Work state…</p>}
    {view === "missions" && <section className="work-missions" aria-label="Mission management">
      <div className="work-section-label"><strong>Missions</strong><small>Keep an objective and its success criteria; each manual trigger creates a durable Work Run.</small></div>
      <fieldset className="work-mission-create" disabled={busy} aria-label="Create Mission">
        <select value={projectId} onChange={event => setProjectId(event.target.value)} aria-label="Mission Hub"><option value="">Select a Hub</option>{projects.map(project => <option value={project.id} key={project.id}>{project.name}</option>)}</select>
        <input value={missionTitle} onChange={event => setMissionTitle(event.target.value)} placeholder="Mission title" aria-label="Mission title" />
        <textarea value={missionObjective} onChange={event => setMissionObjective(event.target.value)} placeholder="What outcome should Falcon own?" aria-label="Mission objective" />
        <textarea value={missionCriteria} onChange={event => setMissionCriteria(event.target.value)} placeholder="Success criteria, one per line" aria-label="Mission success criteria" />
        <input value={missionSchedule} onChange={event => setMissionSchedule(event.target.value)} placeholder="Optional UTC schedule, e.g. 0 9 * * *" aria-label="Mission UTC schedule" aria-describedby="mission-once-help" />
        <input value={missionOnce} onChange={event => setMissionOnce(event.target.value)} placeholder="Or run once, e.g. 2030-01-01T09:00:00Z" aria-label="Mission run once time" maxLength={64} aria-describedby="mission-once-help" />
        <small id="mission-once-help">Choose cron or a future one-time ISO timestamp with Z (UTC) or an explicit timezone offset. Recurring schedules currently use UTC, Monday=0 through Sunday=6, and require both day-of-month and weekday to match; these are legacy Falcon rules, not standard cron. One-time scheduling pauses after dispatch; completion still requires Run verification.</small>
        <input value={missionDeadline} onChange={event => setMissionDeadline(event.target.value)} placeholder="Optional deadline, e.g. 2030-01-02T09:00:00Z" aria-label="Mission deadline" maxLength={64} aria-describedby="mission-deadline-help" />
        <small id="mission-deadline-help">An explicit-timezone deadline stops admission of new Runs, including scheduled and event-triggered work. It does not cancel existing Runs or guarantee completion by that time. Leave blank for no deadline.</small>
        {!validRunOnceTime(missionDeadline)&&<p role="alert">Enter a future deadline with an explicit timezone.</p>}
        {(!validRunOnceTime(missionOnce)||Boolean(missionOnce.trim()&&missionSchedule.trim()))&&<p role="alert">Enter a future timestamp with a timezone and clear cron, or clear the one-time timestamp to use cron.</p>}
        {missionSchedule.trim() && <label className="work-mission-cap">Maximum scheduled Runs <input type="number" min={1} max={100} value={missionRunCap} onChange={event => setMissionRunCap(Number(event.target.value))} /></label>}
        <label className="work-mission-rule"><input type="checkbox" checked={requireVerifiedRun} onChange={event => setRequireVerifiedRun(event.target.checked)} /> Require independently verified Run Proof</label>
        <MissionDeliverableControls selected={missionDeliverables} busy={busy} onChange={setMissionDeliverables} />
        <WorkBudgetControls scope="Mission budget" draft={missionBudgetDraft} busy={busy} onChange={setMissionBudgetDraft} />
        <button className="primary-button" disabled={busy || !projectId || !missionTitle.trim() || !missionObjective.trim() || Boolean(workBudgetError(missionBudgetDraft)) || (!missionCriteria.trim() && !requireVerifiedRun && !missionDeliverables.length)} onClick={() => void saveMission()}>Create Mission</button>
      </fieldset>
      <div className="work-mission-list">{missions.length ? missions.map(mission => <article key={mission.id}>
        <div><strong>{mission.title}</strong><small>{mission.status} · {mission.run_count ?? mission.runs.length} recorded Runs</small></div>
        {mission.runs_has_more&&<p>Only the latest 25 Runs are shown here. Browse Run history for older work.</p>}
        {mission.schedule_cron && <small>UTC schedule {mission.schedule_cron} · next {mission.next_run_at ? new Date(mission.next_run_at).toLocaleString() : "paused"} · cap {mission.max_scheduled_runs}</small>}
        {mission.run_once_at && <small>Run once: {mission.run_once_at} · next {mission.next_run_at || "Not scheduled while inactive"} · dispatch is not verified completion</small>}
        {mission.deadline_at && <p>New-Run admission deadline: {mission.deadline_at}. {mission.deadline_elapsed ? "Deadline elapsed; no new Runs may start. Existing Runs are not cancelled. Pause and review the deadline in Routines before explicitly resuming." : "Existing Runs may continue after this deadline; completion is not guaranteed."}</p>}
        {mission.schedule_error&&<p role="alert">Scheduled dispatch failed for {mission.schedule_error.due_at}. Review this Mission in Routines; pause stops further dispatch. This diagnostic does not establish Run completion.</p>}
        <div className="work-mission-webhook">
          <small>{mission.webhook_enabled ? `Webhook enabled · cap ${mission.max_webhook_runs ?? "unknown"} Runs` : "Webhook disabled"}. Incoming event bodies are not used as instructions.</small>
          {mission.status !== "cancelled" && <label>Maximum webhook Runs <input type="number" min={1} max={100} value={webhookCaps[mission.id] ?? mission.max_webhook_runs ?? 10} onChange={event => setWebhookCaps(current => ({ ...current, [mission.id]: Number(event.target.value) }))} /></label>}
          {mission.status !== "cancelled" && <button className="soft-button" disabled={busy} onClick={() => void configureMissionWebhook(mission)}>{mission.webhook_enabled ? "Rotate webhook token" : "Enable webhook"}</button>}
          {mission.webhook_enabled && <button className="danger-button" disabled={busy} onClick={() => void revokeMissionWebhook(mission)}>Revoke webhook</button>}
          {webhookCredential?.missionId === mission.id && <div className="work-mission-webhook-secret" role="status">
            <strong>Copy this token now. Falcon will not show it again.</strong>
            <label>Webhook URL <input readOnly value={webhookCredential.url} onFocus={event => event.currentTarget.select()} /></label>
            <label>Token <input readOnly value={webhookCredential.token} onFocus={event => event.currentTarget.select()} /></label>
            <small>Send headers X-Falcon-Webhook-Token and a stable X-Falcon-Event-ID over HTTPS. Store the token in the sender’s secret manager.</small>
            <button className="soft-button" onClick={() => setWebhookCredential(null)}>Hide token</button>
          </div>}
        </div>
        <p>{mission.objective}</p>
        <section aria-label="Mission success requirements">
          <strong>Success requirements</strong>
          <p>These define the expected outcome, not a completed result. Inspect each Run’s evaluation and Proof for verification.</p>
          {mission.success_criteria.length > 0
            ? <ul>{mission.success_criteria.map((criterion, index) => <li key={index}>{criterion.description}{criterion.type === "manual" ? " · requires review" : ""}</li>)}</ul>
            : <p>No success requirements recorded. Do not infer verified Mission completion.</p>}
        </section>
        <details><summary>Persisted per-Run budget</summary><ResearchBudget label="Mission per-Run limits" run={{work_job_id:mission.id,budget:mission.budget}} /></details>
        <MissionFinanceConditionControls mission={mission} onSaved={updated => setMissions(current => current.map(item => item.id === updated.id ? updated : item))} />
        <MissionRunEventControls mission={mission} jobs={jobs} busy={busy}
          sourceId={eventSources[mission.id] ?? mission.event_subscription?.source_job_id ?? ""}
          onSelect={id => setEventSources(current => ({ ...current, [mission.id]: id }))}
          onSave={id => void saveRunEvent(mission, id)} />
        {mission.runs.length > 0 && <div className="work-mission-runs">{mission.runs.map(run => <button key={run.job.id} onClick={() => void selectJob(run.job.id)}><span>{run.job.title || run.job.goal}</span><small>Run {run.job.status} · Mission criteria {run.evaluation?.status || "pending"}</small></button>)}</div>}
        <MissionRunHistory key={mission.id} missionId={mission.id} busy={busy} onOpenRun={id=>void selectJob(id)}/>
        <div className="work-mission-actions">
          <button className="primary-button" disabled={busy || mission.status !== "active" || mission.deadline_elapsed} onClick={() => void startMissionRun(mission)}>Start Run</button>
          {mission.status !== "cancelled" && <button className="soft-button" disabled={busy} onClick={() => void changeMission(mission, mission.status === "active" ? "paused" : "active")}>{mission.status === "active" ? "Pause" : "Resume"}</button>}
          {mission.status !== "cancelled" && <button className="danger-button" disabled={busy} onClick={() => void changeMission(mission, "cancelled")}>Cancel</button>}
        </div>
        <MissionCancellationRecovery mission={mission} busy={busy} onRetry={() => void changeMission(mission, "cancelled")} />
      </article>) : <p>No Missions yet. Set an outcome and explicit success criteria above.</p>}</div>
    </section>}
    {(view === "work" || view === "runs") && <section className="work-jobs" aria-label="Run execution">
      <div className="work-job-composer">
        <div><strong>What should Falcon handle?</strong><small>Set a clear outcome in a project. Follow each step and inspect the result.</small></div>
        <textarea value={goal} onChange={event => setGoal(event.target.value)} placeholder="Describe the task and what success looks like…" aria-label="Work job goal" />
        <WorkBudgetControls scope="New Run budget" draft={jobBudgetDraft} busy={busy} onChange={setJobBudgetDraft} />
        <div><select value={projectId} onChange={event => setProjectId(event.target.value)} aria-label="Work project"><option value="">Select a project</option>{projects.map(project => <option value={project.id} key={project.id}>{project.name}</option>)}</select><select value={jobKind} onChange={event => setJobKind(event.target.value as "general" | "coding_v1")} aria-label="Work job type"><option value="general">General Work</option><option value="coding_v1">Verified coding job</option></select><button className="primary-button" disabled={busy || !goal.trim() || !projectId || Boolean(workBudgetError(jobBudgetDraft))} onClick={() => void startJob()}>{busy ? "Working…" : "Start job"}</button></div>
        {jobKind === "coding_v1" && <div className="work-coding-grants"><small>Explicitly grant access to this selected project. No permission is granted by default.</small>{(["read_repo", "write_repo", "run_tests", "run_command"] as const).map(capability => <label key={capability}><input type="checkbox" checked={codingGrants.includes(capability)} onChange={event => setCodingGrants(current => event.target.checked ? [...current, capability] : current.filter(item => item !== capability))} />{capability.replace("_", " ")}</label>)}</div>}
      </div>
      {view === "work" && jobs.length > 0 && <div className="work-job-attention" aria-label="Recent Work runs">
        <strong>Recent runs</strong>
        <div className="work-mission-runs">{jobs.slice(0, 6).map(job => (
          <button type="button" key={job.id} disabled={busy} onClick={() => { void selectJob(job.id); onNavigate?.("runs"); }}>
            <span>{job.title || job.goal}</span>
            <small>{job.lifecycle || job.status}</small>
          </button>
        ))}</div>
      </div>}
      {view === "runs" && <div className="work-job-grid">
        <aside className="work-job-list"><strong>Jobs</strong>{jobs.length ? jobs.map(job => <button className={selectedJob?.id === job.id ? "active" : ""} key={job.id} onClick={() => void selectJob(job.id)}><span>{job.title || job.goal}</span><small>{job.status} · {job.tools_used?.length || 0} tools</small></button>) : <p>No jobs yet. Select a project and describe an outcome.</p>}</aside>
        <div className="work-job-detail">{selectedJob ? <>
          <header><div><strong>{selectedJob.title || selectedJob.goal}</strong><small>{selectedJob.lifecycle || selectedJob.status} · {workStepLabel(selectedJob)} · checkpoint {selectedJob.checkpoints || 0}</small></div><WorkRunControls job={selectedJob} busy={busy} onResume={() => void continueJob()} onPause={() => void pauseSelectedJob()} onCancel={() => { setCancelError(null); setCancelTarget({ id: selectedJob.id, title: selectedJob.title || selectedJob.goal }); }} /></header>
          <WorkRunStatus job={selectedJob} />
          <ResearchBudget label="Work Run budget" run={{work_job_id: selectedJob.id, budget: selectedJob.budget, consumed: selectedJob.consumed}} />
          {selectedJob.pause_requested && selectedJob.status === "running" && <p role="status">Pause requested. Falcon will record and verify the current step before stopping.</p>}
          {selectedJob.error && <div className="finance-error">{selectedJob.error}</div>}
          {Array.isArray(selectedJob.tools_used) && selectedJob.tools_used.length > 0 && <section className="work-job-result" aria-label="Tools used"><strong>Tools used</strong><p>{selectedJob.tools_used.join(" · ")}</p></section>}
          {selectedJob.kind === "coding_v1" && <section className="work-job-result"><strong>Coding execution evidence</strong><small>{selectedJob.status === "completed" && selectedJob.proof_available ? "Completion verified — inspect Proof for the independent verification evidence." : "Completion is not verified. Recorded test outcomes alone do not establish completion."}</small><small>Repair cycles: {selectedJob.repair_cycles || 0} · Model calls: {String(selectedJob.consumed?.model_calls || 0)} · Tool calls: {String(selectedJob.consumed?.tool_calls || 0)}</small><div>{selectedJob.criterion?.runs?.map(run => <div key={run.stdout_ref}><strong>{run.independent_final ? "Independent final verification" : "Test run"}: {run.status}</strong><small>{run.command.join(" ")} · exit {String(run.exit_code)} · {run.duration_seconds}s</small></div>)}</div>{selectedJob.events?.filter(event => event.type === "BUDGET_WARNING").map(event => <small key={event.id}>Budget warning: {event.message}</small>)}</section>}
          {selectedJob.events?.some(event => event.type === "STEP_RETURNED_AFTER_STOP") && <section className="work-job-result">
            <strong>Responses received after cancellation</strong>
            <p>These responses are unverified. The Run remains cancelled. Check the destination before repeating an external action.</p>
            {selectedJob.events.filter(event => event.type === "STEP_RETURNED_AFTER_STOP").map(event => <details key={event.id}>
              <summary>Inspect response from step {String(event.payload?.step_id || "unknown")}</summary>
              <pre>{JSON.stringify(event.payload, null, 2)}</pre>
            </details>)}
          </section>}
          <WorkTrail key={selectedJob.id} events={selectedJob.events} refreshing={busy} onRefresh={() => void refreshJob()} />
          <div className="work-job-steps" aria-label="Execution plan">{selectedJob.steps?.map(step => {
            const approval = step.status === "waiting_approval" ? [...(selectedJob.approvals || [])].reverse().find(item => item.step_id === step.id && ["pending", "expired"].includes(item.status)) : undefined;
            const changes = codeChanges(step);
            return <div className={`${changes.length ? "with-diff" : ""}${approval ? " with-decision" : ""}`} key={step.id}>
              <span className={`task-state ${step.status === "completed" ? "running" : step.status === "waiting_approval" ? "queued" : ""}`} />
              <div><strong>{step.title}</strong><small>{step.capability || step.kind}{step.error ? ` · ${step.error}` : ""}</small>
                {changes.length > 0 && <details className="work-code-diff"><summary>Review {changes.length} proposed file change{changes.length === 1 ? "" : "s"}</summary>{changes.map((change, index) => <section key={`${change.path}:${index}`}><strong>{change.operation} · {change.new_path || change.path}</strong><pre>{change.diff || "Diff unavailable"}</pre></section>)}</details>}
              </div><span>{step.status}</span>
              {approval && <div className="work-approval-actions"><WorkActionReview step={step} decision={approval} />
                <WorkDecisionControls decision={approval} busy={busy} onApprove={confirmationScope => void approveJobStep(step.id, approval.scope_hash, confirmationScope)} onReject={() => void rejectJobStep(step.id, approval.scope_hash)} onRefresh={() => void refreshJobDecision(step.id, approval.scope_hash)} />
              </div>}
            </div>;
          })}</div>
          {selectedJob.artifacts?.length > 0 && <section className="work-job-artifacts"><strong>Deliverables</strong><div>{selectedJob.artifacts.map(artifact => <div key={`${artifact.kind}:${artifact.id}`}>
            <button className="soft-button" onClick={() => void downloadJobArtifact(artifact)}><span>{artifact.title}</span><small>{artifact.kind}{artifact.size ? ` · ${Math.max(1, Math.round(artifact.size / 1024))} KB` : ""}</small></button>
            {artifact.version && ["document", "report", "memo", "website", "code"].includes(artifact.kind) && <button className="soft-button" disabled={busy} onClick={() => {
              void (async () => { if (editingDeliverable === artifact.id || await allowEditorLeave()) setEditingDeliverable(artifact.id); })();
            }}>Edit {artifact.kind}</button>}
          </div>)}</div>
          </section>}
          <WorkRunResult job={selectedJob} />
          {jobProof && jobProof.runId === selectedJob.id && selectedJob.proof_available && <WorkProof job={selectedJob} proof={jobProof.value} />}
        </> : <div className="work-job-empty">Choose a job to inspect its durable plan, approvals and verification evidence.</div>}</div>
      </div>}
    </section>}
    {view === "runs" && editingDeliverable && selectedJob?.artifacts.some(artifact => artifact.id === editingDeliverable) && <section aria-label="Run Deliverable editor">
      <ArtifactWorkspace key={editingDeliverable} initialArtifactId={editingDeliverable} onRegisterLeaveCheck={registerEditorLeaveCheck} />
    </section>}
    {view === "live-view" && <><div className="work-section-label"><strong>Browser Live View</strong><small>Inspect public pages and prepare reviewed form submissions.</small></div>
    <div className="work-open-bar"><input value={url} onChange={event => setUrl(event.target.value)} aria-label="Web URL" placeholder="https://example.org" inputMode="url" /><select value={runtimeMode} onChange={event => setRuntimeMode(event.target.value as "public_http" | "interactive")} aria-label="Browser mode" disabled={Boolean(selected)}><option value="interactive">Interactive browser</option><option value="public_http">Public HTTP reader</option></select><select value={projectId} onChange={event => setProjectId(event.target.value)} aria-label="Browser project"><option value="">No project</option>{projects.map(project => <option value={project.id} key={project.id}>{project.name}</option>)}</select><button className="primary-button" disabled={busy || !url.trim()} onClick={() => void (selected ? navigate() : open())}>{busy ? "Working…" : selected ? "Navigate" : "Open session"}</button><button className="soft-button" onClick={() => { setSelected(null); setPage(null); setFields({}); setScreenshotUrl(null); }}>New session</button></div>
    <div className="work-layout"><aside className="work-sessions"><strong>Sessions</strong>{sessions.map(session => <button className={selected?.id === session.id ? "active" : ""} key={session.id} onClick={() => void selectSession(session.id)}><span>{session.title || "Untitled page"}</span><small>{session.current_url}</small></button>)}</aside>
      <main className="work-page"><div className="work-page-head"><div><strong>{page?.title || selected?.title || "Web workspace"}</strong><small>{page?.url || selected?.current_url || "Start a browser session."}</small></div>{page?.status_code && <span>HTTP {page.status_code}{page.truncated ? " · truncated" : ""}</span>}</div>{screenshotUrl && selected?.runtime_mode === "interactive" && <img className="work-browser-screen" src={screenshotUrl} alt="Current Falcon browser observation" />}<pre>{page?.text || selected?.text_excerpt || "Open a page to observe its content and controls."}</pre></main>
      <aside className="work-actions"><strong>{selected?.runtime_mode === "interactive" ? "Observed controls" : "Forms & approvals"}</strong>{selected?.runtime_mode === "interactive" ? <><button className="soft-button" disabled={busy} onClick={() => void interact("observe")}>Observe again</button><button className="soft-button" disabled={busy} onClick={() => void interact("scroll")}>Scroll down</button><select value={selectedRef} onChange={event => setSelectedRef(event.target.value)}><option value="">Select observed element</option>{page?.elements?.filter(item => item.visible).map(item => <option value={item.ref} key={item.ref}>{item.ref} · {item.name || item.tag}</option>)}</select><input value={interactiveValue} onChange={event => setInteractiveValue(event.target.value)} placeholder="Text, option, or project file path" /><button className="soft-button" disabled={busy || !selectedRef} onClick={() => void interact("click", selectedRef)}>Click</button><button className="soft-button" disabled={busy || !selectedRef} onClick={() => void interact("type", selectedRef)}>Type</button><button className="soft-button" disabled={busy || !selectedRef} onClick={() => void interact("select", selectedRef)}>Select</button><button className="soft-button" disabled={busy || !selectedRef || !interactiveValue} onClick={() => void interact("upload", selectedRef)}>Upload project file</button><button className="soft-button" disabled={busy} onClick={() => void interact("press")}>Press Enter</button></> : latestForms.length ? <><select value={formIndex} onChange={event => { setFormIndex(Number(event.target.value)); setFields({}); }}>{latestForms.map(item => <option value={item.index} key={`${item.action}:${item.index}`}>Form {item.index + 1} · {item.method.toUpperCase()}</option>)}</select>{form?.fields.map(field => <label key={field.name}><span>{field.name}{field.required ? " *" : ""}</span><input type={field.type === "password" ? "password" : "text"} value={fields[field.name] || ""} onChange={event => setFields(current => ({ ...current, [field.name]: event.target.value }))} /></label>)}<button className="soft-button" disabled={busy} onClick={() => void prepareForm()}>Prepare submission</button></> : <p>No supported forms discovered on this page.</p>}</aside></div>
    {selected && <section className="work-timeline"><div className="work-timeline-head"><strong>Execution history</strong><button type="button" className="danger-button" disabled={busy} onClick={() => void removeSession()}>Delete session</button></div>{actions.map(action => <div key={action.id}><span className={`task-state ${action.status === "completed" ? "running" : action.status === "awaiting_approval" ? "queued" : ""}`} /><div><strong>{action.action_type.replace(/_/g, " ")}</strong><small>{action.error || action.target_url}</small>{action.status === "awaiting_approval" && <BrowserDecisionReview action={action} />}</div><span>{action.status === "outcome_unknown" ? "Needs review" : action.status}</span>{action.status === "awaiting_approval" && <><button className="primary-button" disabled={busy || !canApproveBrowserAction(action)} onClick={() => void approve(action)}>Approve reviewed action</button><button className="danger-button" disabled={busy} onClick={() => void reject(action)}>Reject</button></>}{canRetryBrowserAction(action, selected) && <button className="soft-button" disabled={busy} onClick={() => void retry(action)}>Retry step</button>}</div>)}</section>}
    <p className="work-boundary">Falcon's isolated interactive browser supports live JavaScript pages and encrypted session state. Private networks, raw credential/payment entry, file transfer and desktop control remain blocked until their dedicated secure workers are enabled.</p></>}
  </div>;
}
