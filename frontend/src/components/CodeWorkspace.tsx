import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  createCodeProposal,
  createProject,
  createWorkJob,
  runWorkJob,
  decideCodeProposal,
  executeCodeCommand,
  getCodeFile,
  getCodeProposal,
  getCodeTree,
  getCodeWorkspace,
  getWorkJob,
  importGitHubCode,
  listCodeProposals,
  listProjects,
  searchCode,
  type CodeCommandResult,
  type CodeProposal,
  type CodeTreeEntry,
  type Project,
  type WorkJob,
} from "../lib/api";
import ConfirmDialog from "./ConfirmDialog";
import WorkBudgetControls from "./WorkBudgetControls";
import { parseWorkBudget, workBudgetError, type WorkBudgetDraft } from "../lib/workBudget";
import { type CallbackLeaveGuard } from "../lib/leaveGuard";
import { protectDraftUnload } from "../lib/draftUnload";

function errorText(error: unknown, fallback: string) {
  if (error instanceof ApiError && error.status >= 500) return "Falcon Code is temporarily unavailable. Your edits are preserved; please try again shortly.";
  return error instanceof ApiError || error instanceof Error ? error.message : fallback;
}

// Parse argv, never shell syntax. Backslashes in ordinary paths stay literal.
export function parseCodeCommand(command: string): string[] {
  if (command.length > 32_768 || /[\x00-\x08\x0a-\x1f\x7f]/.test(command)) throw new Error("Enter a single-line command with printable arguments.");
  const argv: string[] = [];
  let argument = "", quote = "", started = false;
  function finish() {
    if (!started) return;
    if (!argument || argument.length > 1000) throw new Error("Command arguments must contain 1–1,000 characters.");
    argv.push(argument);
    if (argv.length > 32) throw new Error("A command may contain at most 32 arguments.");
    argument = ""; started = false;
  }
  for (let index = 0; index < command.length; index++) {
    const character = command[index];
    if (quote === "'") {
      if (character === "'") quote = "";
      else argument += character;
      continue;
    }
    if (character === "\\") {
      const next = command[index + 1];
      if (next === '"' || (!quote && (next === "'" || next === " " || next === "\t"))) { argument += next; index++; }
      else argument += character;
      started = true; continue;
    }
    if (quote === '"') {
      if (character === '"') quote = "";
      else argument += character;
      continue;
    }
    if (character === "'" || character === '"') { quote = character; started = true; continue; }
    if (/\s/.test(character)) { finish(); continue; }
    if (/[;&|<>`]/.test(character)) throw new Error("Shell operators are not supported. Run one command; quote literal arguments.");
    argument += character; started = true;
  }
  if (quote) throw new Error("Close the quoted command argument before running.");
  finish();
  return argv;
}

export default function CodeWorkspace({ onOpenChat, onRegisterLeaveGuard, onOpenRun }: { onOpenChat: () => void; onRegisterLeaveGuard?: (guard: CallbackLeaveGuard | null) => void; onOpenRun?: (id: string) => void }) {
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState("");
  const [workspace, setWorkspace] = useState<{ revision: number; file_count: number; capabilities: Record<string, boolean | string> } | null>(null);
  const [entries, setEntries] = useState<CodeTreeEntry[]>([]);
  const [selectedPath, setSelectedPath] = useState("");
  const [content, setContent] = useState("");
  const [loadedContent, setLoadedContent] = useState("");
  const [loadedRevision, setLoadedRevision] = useState<number | null>(null);
  const [proposals, setProposals] = useState<CodeProposal[]>([]);
  const [selectedProposal, setSelectedProposal] = useState<CodeProposal | null>(null);
  const [search, setSearch] = useState("");
  const [matches, setMatches] = useState<Array<{ path: string; line: number; text: string }>>([]);
  const [searchState, setSearchState] = useState<"idle" | "loading" | "ready" | "error">("idle");
  const [searchTruncated, setSearchTruncated] = useState(false);
  const [searchedQuery, setSearchedQuery] = useState("");
  const [searchSnapshotRevision, setSearchSnapshotRevision] = useState<number | null>(null);
  const [command, setCommand] = useState("");
  const [codingGoal, setCodingGoal] = useState("");
  const [codingGrants, setCodingGrants] = useState<string[]>([]);
  const [codingBudgetDraft, setCodingBudgetDraft] = useState<WorkBudgetDraft>({});
  const [createdCodingJob, setCreatedCodingJob] = useState<WorkJob | null>(null);
  const [codingJobRefreshError, setCodingJobRefreshError] = useState<string | null>(null);
  const [commandResult, setCommandResult] = useState<CodeCommandResult | null>(null);
  const [newProject, setNewProject] = useState("");
  const [newPath, setNewPath] = useState("");
  const [renamePath, setRenamePath] = useState("");
  const [stagedChanges, setStagedChanges] = useState<Parameters<typeof createCodeProposal>[3]>([]);
  const [stagedRevision, setStagedRevision] = useState<number | null>(null);
  const [githubRepository, setGithubRepository] = useState("");
  const [githubRef, setGithubRef] = useState("HEAD");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const activeProjectId = useRef("");
  const mounted = useRef(true);
  const catalogRevision = useRef(0);
  const workspaceRevision = useRef(0);
  const proposalRevision = useRef(0);
  const searchRevision = useRef(0);
  const operation = useRef<object | null>(null);
  const draftRevision = useRef(0);
  const projectNameRevision = useRef(0);
  const renamePathRevision = useRef(0);
  const codingGoalRevision = useRef(0);
  const codingJobRevision = useRef(0);
  const pendingDraftAction = useRef<null | (() => void)>(null);
  const pendingDraftCancel = useRef<null | (() => void)>(null);
  const pendingPreserveStaged = useRef(false);
  const draftDialogTrigger = useRef<HTMLElement | null>(null);
  const [discardDialogOpen, setDiscardDialogOpen] = useState(false);
  const hasEditorDraft = content !== loadedContent || (!selectedPath && Boolean(newPath.trim() || content)) || Boolean(renamePath.trim());
  const hasUnsavedDraft = hasEditorDraft || stagedChanges.length > 0 || Boolean(codingGoal.trim());
  const stagedStale = stagedChanges.length > 0 && workspace?.revision !== stagedRevision;
  const sourceStale = Boolean(selectedPath && (!workspace || loadedRevision !== workspace.revision));
  const proposalStale = Boolean(selectedProposal?.stale || (selectedProposal?.status === "pending" && workspace &&
    Number.isSafeInteger(selectedProposal.base_revision) && selectedProposal.base_revision !== workspace.revision));

  useEffect(() => {
    const id = createdCodingJob?.id;
    if (!id || ["completed", "failed", "cancelled", "needs_attention"].includes(createdCodingJob.status)) return;
    if (typeof window.setTimeout !== "function") return;
    const revision = ++codingJobRevision.current;
    let timer: number | undefined;
    const refreshJob = async () => {
      if (document.hidden || navigator.onLine === false) {
        timer = window.setTimeout(refreshJob, 2500);
        return;
      }
      try {
        const latest = await getWorkJob(id);
        if (!mounted.current || revision !== codingJobRevision.current) return;
        setCreatedCodingJob(latest);
        setCodingJobRefreshError(null);
        if (!["completed", "failed", "cancelled", "needs_attention"].includes(latest.status)) timer = window.setTimeout(refreshJob, 2500);
      } catch (refreshError) {
        if (!mounted.current || revision !== codingJobRevision.current) return;
        setCodingJobRefreshError(errorText(refreshError, "Coding progress could not be refreshed."));
        timer = window.setTimeout(refreshJob, 5000);
      }
    };
    timer = window.setTimeout(refreshJob, 1200);
    return () => { codingJobRevision.current++; if (timer !== undefined) window.clearTimeout(timer); };
  }, [createdCodingJob?.id, createdCodingJob?.status]);

  function withDraftGuard(action: () => void, cancel?: () => void, preserveStaged = false) {
    if (operation.current) { cancel?.(); return; }
    if (!(preserveStaged ? hasEditorDraft : hasUnsavedDraft)) { action(); return; }
    if (pendingDraftAction.current) { cancel?.(); return; }
    pendingDraftAction.current = action;
    pendingDraftCancel.current = cancel || null;
    pendingPreserveStaged.current = preserveStaged;
    draftDialogTrigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setDiscardDialogOpen(true);
  }

  const draftGuardRef = useRef(withDraftGuard);
  draftGuardRef.current = withDraftGuard;
  useEffect(() => {
    onRegisterLeaveGuard?.(hasUnsavedDraft ? (action,cancel) => draftGuardRef.current(action,cancel) : null);
    return () => onRegisterLeaveGuard?.(null);
  }, [onRegisterLeaveGuard,hasUnsavedDraft]);
  useEffect(() => {
    if (hasUnsavedDraft) return protectDraftUnload(window);
  }, [hasUnsavedDraft]);
  useEffect(() => () => { pendingDraftCancel.current?.(); pendingDraftCancel.current=null; pendingDraftAction.current=null; }, []);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; operation.current = null; catalogRevision.current++; workspaceRevision.current++; proposalRevision.current++; searchRevision.current++; };
  }, []);

  function beginOperation() {
    if (!mounted.current || operation.current || activeProjectId.current !== projectId) return null;
    const token = {};
    const id = activeProjectId.current;
    operation.current = token;
    proposalRevision.current++;
    setBusy(true);
    return {
      current: () => mounted.current && operation.current === token && activeProjectId.current === id,
      finish: () => {
        if (mounted.current && operation.current === token) { operation.current = null; setBusy(false); }
      },
    };
  }

  function resolveDraftDialog(discard: boolean) {
    const action = pendingDraftAction.current;
    const cancel = pendingDraftCancel.current;
    pendingDraftAction.current = null;
    pendingDraftCancel.current = null;
    setDiscardDialogOpen(false);
    if (discard) {
      if (!pendingPreserveStaged.current) { setStagedChanges([]); setStagedRevision(null); }
      action?.();
    }
    else { cancel?.(); requestAnimationFrame(() => draftDialogTrigger.current?.focus()); }
  }


  function selectProject(id: string) {
    draftRevision.current++;
    workspaceRevision.current++;
    proposalRevision.current++;
    searchRevision.current++;
    activeProjectId.current = id;
    setProjectId(id);
    setWorkspace(null);
    setEntries([]);
    setProposals([]);
    setSelectedProposal(null);
    setSelectedPath("");
    setContent("");
    setLoadedContent("");
    setNewPath("");
    setStagedChanges([]); setStagedRevision(null);
    setRenamePath(""); renamePathRevision.current++;
    setMatches([]);
    setSearch(""); setSearchState("idle"); setSearchTruncated(false); setSearchedQuery(""); setSearchSnapshotRevision(null);
    setCommandResult(null);
    setCodingGoal(""); codingGoalRevision.current++;
    setCodingBudgetDraft({});
    setCodingGrants([]); setCreatedCodingJob(null);
    setLoading(Boolean(id));
  }

  const refresh = useCallback(async (id = projectId) => {
    if (!id || !mounted.current || activeProjectId.current !== id) return;
    const revision = ++workspaceRevision.current;
    const current = () => mounted.current && activeProjectId.current === id && workspaceRevision.current === revision;
    setLoading(true);
    try {
      const [nextWorkspace, nextTree, nextProposals] = await Promise.all([
        getCodeWorkspace(id), getCodeTree(id), listCodeProposals(id),
      ]);
      if (!current()) return;
      setWorkspace(nextWorkspace);
      setEntries(nextTree.entries);
      setProposals(nextProposals);
      setSelectedProposal(selected => {
        if (!selected || selected.status !== "pending") return selected;
        const latest = nextProposals.find(proposal => proposal.id === selected.id);
        return latest ? {...selected, ...latest, changes: selected.changes} : selected;
      });
      setError(null);
    } catch (loadError) {
      if (current()) setError(errorText(loadError, "Could not load the Code workspace."));
    } finally {
      if (current()) setLoading(false);
    }
  }, [projectId]);

  const loadProjects = useCallback(async () => {
    const revision = ++catalogRevision.current;
    const current = () => mounted.current && revision === catalogRevision.current;
    setLoading(true);
      try {
        const next = await listProjects();
        if (!current()) return;
        setProjects(next);
        if (!activeProjectId.current) { activeProjectId.current = next[0]?.id || ""; setProjectId(activeProjectId.current); }
        setError(null);
      } catch (loadError) {
        if (current()) setError(errorText(loadError, "Could not load projects."));
      } finally {
        if (current()) setLoading(false);
      }
  }, []);
  useEffect(() => { void loadProjects(); }, [loadProjects]);
  useEffect(() => { if (projectId) void refresh(projectId); }, [projectId, refresh]);

  async function openFile(path: string, reload = false) {
    if (!projectId || (path === selectedPath && !reload)) return;
    const attempt = beginOperation();
    if (!attempt) return;
    const draft = draftRevision.current;
    try {
      const file = await getCodeFile(projectId, path);
      if (!attempt.current()) return;
      if (draftRevision.current !== draft) { setError("File loaded, but your newer editor draft was preserved. Open the file again when ready."); return; }
      if (!Number.isSafeInteger(file.revision) || file.revision < 0) { setError("Source response has no valid revision. Your editor was preserved; retry loading the file."); return; }
      setLoadedRevision(file.revision);
      setSelectedPath(file.path); setContent(file.content); setLoadedContent(file.content); setNewPath(""); setRenamePath(""); renamePathRevision.current++; setError(null);
    } catch (openError) { if (attempt.current()) setError(errorText(openError, "Could not open source file.")); }
    finally { attempt.finish(); }
  }

  async function createWorkspaceProject() {
    if (!newProject.trim()) return;
    const attempt = beginOperation();
    if (!attempt) return;
    const nameRevision = projectNameRevision.current;
    const draft = draftRevision.current;
    try {
      const project = await createProject(newProject.trim(), "Managed Falcon Code workspace");
      if (!attempt.current()) return;
      setProjects(current => [...current, project]);
      if (projectNameRevision.current === nameRevision) setNewProject("");
      if (draftRevision.current !== draft) { setError("Project created. Your newer source draft was preserved; select the new project when ready."); return; }
      selectProject(project.id);
      setError(null);
    } catch (createError) { if (attempt.current()) setError(errorText(createError, "Could not create Code project.")); }
    finally { attempt.finish(); }
  }

  async function proposeSave() {
    if (operation.current) return;
    if (sourceStale) { setError("Source changed since this file was opened. Reload current source before proposing edits; your draft is preserved."); return; }
    const path = selectedPath || newPath.trim();
    if (!projectId || !workspace || loading || !path) { setError("Choose a file or enter a new source path after the workspace loads."); return; }
    if (selectedPath && content === loadedContent) { setError("There are no source changes to propose."); return; }
    await proposeChanges(selectedPath ? `Edit ${path}` : `Create ${path}`,
      [{ operation: selectedPath ? "edit" : "create", path, content }]);
  }

  function stageSource() {
    if (operation.current || !projectId || !workspace || loading) return;
    if (sourceStale) { setError("Source changed since this file was opened. Reload current source before staging edits; your draft is preserved."); return; }
    if (stagedStale) { setError("Source changed since staging. Remove staged changes and review current source before staging again."); return; }
    const path = selectedPath || newPath.trim();
    const existing = stagedChanges.find(change => change.path === path);
    if (!path || (selectedPath && content === loadedContent && !existing)) { setError("Enter a new file path or edit source before staging."); return; }
    if (renamePath.trim()) { setError("Resolve the rename destination draft before staging source edits."); return; }
    if (existing && existing.operation !== "edit" && existing.operation !== "create") { setError("Remove the staged file operation before staging source edits for this path."); return; }
    if (!existing && stagedChanges.length >= 500) { setError("A proposal may contain at most 500 file changes."); return; }
    const change = {operation: selectedPath ? "edit" : "create", path, content};
    setStagedChanges(current => [...current.filter(item => item.path !== path), change]);
    setStagedRevision(workspace.revision);
    draftRevision.current++;
    setSelectedPath(""); setContent(""); setLoadedContent(""); setNewPath("");
    setError(null);
  }

  async function proposeStaged() {
    if (operation.current || !stagedChanges.length) return;
    if (stagedStale) { setError("Source changed since staging. Remove staged changes and review current source before proposing again."); return; }
    if (hasEditorDraft) { setError("Stage or explicitly discard the current editor draft before proposing the batch. Your newer edits have not been included."); return; }
    await proposeChanges(`Edit ${stagedChanges.length} source files`, stagedChanges,
      () => { setStagedChanges([]); setStagedRevision(null); });
  }

  function stageFileOperation(kind: "rename" | "delete") {
    if (operation.current || !projectId || !workspace || loading || !selectedPath) return;
    if (sourceStale) { setError("Source changed since this file was opened. Reload current source before staging file operations."); return; }
    if (stagedStale) { setError("Source changed since staging. Remove staged changes and review current source before staging again."); return; }
    if (content !== loadedContent) { setError("Stage or discard source edits before staging a saved-source file operation."); return; }
    const target = renamePath.trim();
    if (kind === "rename" && (!target || target === selectedPath)) { setError("Enter a different destination source path."); return; }
    if (kind === "delete" && target) { setError("Clear the rename destination before staging deletion."); return; }
    const touched = new Set(stagedChanges.flatMap(change => [change.path, ...(change.new_path ? [change.new_path] : [])]).map(path => path.toLowerCase()));
    if (touched.has(selectedPath.toLowerCase()) || (kind === "rename" && touched.has(target.toLowerCase()))) {
      setError("This file operation overlaps a staged change. Remove the conflicting staged change first."); return;
    }
    if (stagedChanges.length >= 500) { setError("A proposal may contain at most 500 file changes."); return; }
    setStagedChanges(current => [...current, {operation: kind, path: selectedPath, ...(kind === "rename" ? {new_path: target} : {})}]);
    setStagedRevision(workspace.revision);
    draftRevision.current++;
    setSelectedPath(""); setContent(""); setLoadedContent(""); setNewPath("");
    setRenamePath(""); renamePathRevision.current++; setError(null);
  }

  async function proposeFileOperation(kind: "rename" | "delete") {
    if (operation.current) return;
    if (sourceStale) { setError("Source changed since this file was opened. Reload current source before proposing file operations."); return; }
    if (!selectedPath) { setError("Open a saved source file first."); return; }
    const target = renamePath.trim();
    if (kind === "rename" && (!target || target === selectedPath)) { setError("Enter a different destination source path."); return; }
    const revision = renamePathRevision.current;
    await proposeChanges(kind === "rename" ? `Rename ${selectedPath} to ${target}` : `Delete ${selectedPath}`,
      [{ operation: kind, path: selectedPath, ...(kind === "rename" ? { new_path: target } : {}) }],
      () => { if (kind === "rename" && renamePathRevision.current === revision) setRenamePath(""); });
  }

  async function proposeChanges(title: string, changes: Parameters<typeof createCodeProposal>[3], onCreated?: () => void) {
    if (operation.current) return;
    if (!projectId || !workspace || loading) { setError("Wait for the source workspace to load before proposing changes."); return; }
    const attempt = beginOperation();
    if (!attempt) return;
    try {
      const proposal = await createCodeProposal(projectId, title, workspace.revision, changes);
      if (!attempt.current()) return;
      setProposals(current => [proposal, ...current]);
      onCreated?.();
      const detail = await getCodeProposal(projectId, proposal.id);
      if (attempt.current()) { setSelectedProposal(detail); setError(null); }
    } catch (proposalError) { if (attempt.current()) setError(errorText(proposalError, "Could not create the change proposal.")); }
    finally { attempt.finish(); }
  }

  async function inspectProposal(id: string) {
    if (!projectId || operation.current) return;
    const revision = ++proposalRevision.current;
    const current = () => mounted.current && activeProjectId.current === projectId && proposalRevision.current === revision;
    try {
      const proposal = await getCodeProposal(projectId, id);
      if (current()) { setSelectedProposal(proposal); setError(null); }
    } catch (proposalError) { if (current()) setError(errorText(proposalError, "Could not load proposal details.")); }
  }

  async function decide(accept: boolean) {
    if (!projectId || !workspace || !selectedProposal) return;
    if (accept && proposalStale) { setError("Workspace changed since review. Create a new proposal against current source."); return; }
    const attempt = beginOperation();
    if (!attempt) return;
    const draft = draftRevision.current;
    try {
      await decideCodeProposal(projectId, selectedProposal.id, accept, workspace.revision);
      if (!attempt.current()) return;
      setSelectedProposal(null);
      if (draftRevision.current === draft) { setSelectedPath(""); setContent(""); setLoadedContent(""); setNewPath(""); setRenamePath(""); renamePathRevision.current++; }
      await refresh(projectId);
    } catch (decisionError) { if (attempt.current()) setError(errorText(decisionError, "Could not apply this proposal.")); }
    finally { attempt.finish(); }
  }

  async function runSearch() {
    if (!mounted.current || activeProjectId.current !== projectId) return;
    const revision = ++searchRevision.current;
    if (!projectId || !search.trim()) { setMatches([]); setSearchState("idle"); setSearchTruncated(false); return; }
    const query = search.trim();
    setSearchState("loading"); setSearchedQuery(query);
    const current = () => mounted.current && activeProjectId.current === projectId && searchRevision.current === revision;
    try {
      const result = await searchCode(projectId, query);
      if (current()) { setMatches(result.matches); setSearchState("ready"); setSearchTruncated(result.truncated === true); setSearchSnapshotRevision(Number.isSafeInteger(result.revision) ? result.revision : null); setError(null); }
    } catch (searchError) { if (current()) { setSearchState("error"); setError(errorText(searchError, "Could not search source.")); } }
  }

  async function runCommand() {
    if (!projectId || operation.current || !mounted.current || activeProjectId.current !== projectId) return;
    if (loading || workspace?.capabilities.terminal !== true) {
      setError("Terminal execution is disabled or its configuration is unavailable. Refresh the workspace before retrying.");
      return;
    }
    let argv: string[];
    try { argv = parseCodeCommand(command); }
    catch (parseError) { setError(errorText(parseError, "Could not parse this command.")); return; }
    if (!argv.length) return;
    const attempt = beginOperation();
    if (!attempt) return;
    setCommandResult(null);
    try {
      const result = await executeCodeCommand(projectId, argv);
      if (attempt.current()) { setCommandResult(result); setError(null); }
    } catch (runError) { if (attempt.current()) setError(errorText(runError, "Could not run this command.")); }
    finally { attempt.finish(); }
  }

  async function createCodingJob() {
    if (!projectId || !workspace || loading || !codingGoal.trim()) return;
    const attempt = beginOperation();
    if (!attempt) return;
    const goalRevision = codingGoalRevision.current;
    try {
      const budget = parseWorkBudget(codingBudgetDraft);
      const created = await createWorkJob(projectId, codingGoal.trim(), "coding_v1", codingGrants, budget);
      if (!attempt.current()) return;
      let job = created;
      let queueError: string | null = null;
      try {
        job = await runWorkJob(created.id);
      } catch (runError) {
        queueError = `${errorText(runError, "Could not queue the coding job.")} The job was created and remains available in Runs.`;
      }
      if (!attempt.current()) return;
      setCreatedCodingJob(job);
      setCodingJobRefreshError(null);
      if (codingGoalRevision.current === goalRevision) setCodingGoal("");
      setError(queueError);
    } catch (jobError) { if (attempt.current()) setError(errorText(jobError, "Could not create the coding job. Your objective is preserved.")); }
    finally { attempt.finish(); }
  }

  async function importRepository() {
    if (!projectId || !githubRepository.trim()) return;
    const attempt = beginOperation();
    if (!attempt) return;
    try {
      const proposal = await importGitHubCode(projectId, githubRepository.trim(), githubRef.trim() || "HEAD");
      if (!attempt.current()) return;
      setProposals(current => [proposal, ...current]);
      const detail = await getCodeProposal(projectId, proposal.id);
      if (attempt.current()) { setSelectedProposal(detail); setError(null); }
    } catch (importError) { if (attempt.current()) setError(errorText(importError, "Could not import the GitHub repository.")); }
    finally { attempt.finish(); }
  }

  const files = entries.filter(entry => entry.type === "file");
  const activeProject = projects.find(project => project.id === projectId);
  return <div className="falcon-code-shell code-ide">
    <div className="code-toolbar">
      <select value={projectId} disabled={busy} onChange={event => { const id = event.target.value; if (id !== projectId) withDraftGuard(() => selectProject(id)); }} aria-label="Code project"><option value="">Select project</option>{projects.map(project => <option key={project.id} value={project.id}>{project.name}</option>)}</select>
      <input value={newProject} onChange={event => { projectNameRevision.current++; setNewProject(event.target.value); }} placeholder="New Code project" aria-label="New Code project name" />
      <button type="button" className="soft-button" disabled={busy || !newProject.trim()} onClick={() => withDraftGuard(() => void createWorkspaceProject())}>Create project</button>
      <span>{workspace ? `Revision ${workspace.revision} · ${workspace.file_count} files` : "No workspace selected"}</span>
    </div>
    {error && <div className="finance-error" role="alert"><span>{error}</span><button type="button" className="soft-button" disabled={loading || busy} onClick={() => { if (projectId) void refresh(); else void loadProjects(); }}>Retry</button></div>}
    {projectId && <div className="code-toolbar">
      <span>Import from connected GitHub</span>
      <input aria-label="GitHub repository" placeholder="owner/repository" value={githubRepository} onChange={event => setGithubRepository(event.target.value)} />
      <input aria-label="GitHub ref" placeholder="Branch, tag or commit" value={githubRef} onChange={event => setGithubRef(event.target.value)} />
      <button type="button" className="soft-button" disabled={busy || !githubRepository.trim()} onClick={() => void importRepository()}>Create import proposal</button>
      <span>Review the diff before accepting. Connect GitHub in Connectors first.</span>
    </div>}
    {!projectId && !loading && <div className="empty-state"><strong>Create a Code project to begin</strong><p>Falcon will store managed source, review changes before applying them, and run confirmed commands in a disposable workspace.</p></div>}
    {projectId && <div className="code-ide-frame">
      <nav className="code-activity-rail" aria-label="Code activity">
        <button type="button" aria-current="page" title="Explorer" aria-label="Code explorer">Ex</button>
        <button type="button" title="Search" aria-label="Focus code search" disabled>Srch</button>
        <button type="button" title="Agent" aria-label="Code agent" disabled>AI</button>
        <button type="button" title="Terminal" aria-label="Code terminal" disabled={busy || workspace?.capabilities.terminal !== true}>Term</button>
      </nav>
    <div className="code-workspace falcon-code-workspace">
      <aside className="repo-tree"><strong>Explorer</strong>
        <div className="code-search"><input aria-label="Search source" value={search} onChange={event => { searchRevision.current++; setSearch(event.target.value); setSearchState("idle"); setMatches([]); setSearchTruncated(false); }} onKeyDown={event => { if (event.key === "Enter") void runSearch(); }} placeholder="Search source" /><button type="button" onClick={() => void runSearch()}>Find</button></div>
        {searchState === "loading" && <p role="status">Searching source…</p>}
        {searchState === "error" && <p role="status">Search unavailable. Use Find to retry.</p>}
        {searchState === "ready" && <div aria-label="Source search results">
          <p role="status">{matches.length ? `${matches.length} match${matches.length === 1 ? "" : "es"} for “${searchedQuery}”.` : `No matches for “${searchedQuery}”.`}{searchSnapshotRevision !== null ? ` Snapshot revision ${searchSnapshotRevision}.` : ""}</p>
          {searchTruncated && <p role="status">Search results are truncated. Narrow the query to find omitted matches.</p>}
          {searchSnapshotRevision !== null && workspace && searchSnapshotRevision !== workspace.revision && <p role="status">Source changed since this search. Use Find to refresh results.</p>}
          {matches.map(match => <button key={`${match.path}:${match.line}`} disabled={busy} onClick={() => { if (match.path !== selectedPath) withDraftGuard(() => void openFile(match.path), undefined, true); }}>{match.path}:{match.line} · {match.text}</button>)}
        </div>}
        {searchState !== "ready" && files.map(file => <button className={selectedPath === file.path ? "active" : ""} key={file.path} disabled={busy} onClick={() => { if (file.path !== selectedPath) withDraftGuard(() => void openFile(file.path), undefined, true); }}>{file.path}</button>)}
      </aside>
      <div className="editor">
        <div className="editor-tabs"><span>{selectedPath || "New source file"}{hasEditorDraft ? " · Unsaved" : ""}</span><button type="button" disabled={busy} onClick={() => withDraftGuard(() => { draftRevision.current++; setSelectedPath(""); setContent(""); setLoadedContent(""); setNewPath(""); setRenamePath(""); renamePathRevision.current++; }, undefined, true)}>New file</button></div>
        {!selectedPath && <input aria-label="New source file path" className="code-new-path" value={newPath} onChange={event => { draftRevision.current++; setNewPath(event.target.value); }} placeholder="src/example.py" />}
        {selectedPath && <div className="code-toolbar code-file-actions">
          <span>Opened revision {loadedRevision ?? "unavailable"}</span>
          <button type="button" className="soft-button" disabled={busy || loading} onClick={() => withDraftGuard(() => void openFile(selectedPath, true), undefined, true)}>Reload source</button>
          {sourceStale && <p role="status">Source changed since this file was opened. Your draft is preserved. Reload current source before proposing or staging changes.</p>}
          <input aria-label="Rename source destination" value={renamePath} onChange={event => { renamePathRevision.current++; draftRevision.current++; setRenamePath(event.target.value); }} placeholder="New source path" />
          <button type="button" className="soft-button" disabled={busy || loading || !renamePath.trim()} onClick={() => void proposeFileOperation("rename")}>Propose rename</button>
          <button type="button" className="danger-button" disabled={busy || loading} onClick={() => void proposeFileOperation("delete")}>Propose deletion</button>
          <button type="button" className="soft-button" disabled={busy || loading || stagedStale || !renamePath.trim()} onClick={() => stageFileOperation("rename")}>Stage rename</button>
          <button type="button" className="soft-button" disabled={busy || loading || stagedStale} onClick={() => stageFileOperation("delete")}>Stage deletion</button>
          <p>Rename and delete use saved source, not an unsaved editor draft. Nothing changes until you review and accept the proposal.</p>
        </div>}
        <textarea aria-label="Source editor" className="code-editor-input" value={content} onChange={event => { draftRevision.current++; setContent(event.target.value); }} placeholder="Open a file or create a new source file." spellCheck={false} />
        <div className="terminal"><button type="button" className="primary-button" disabled={busy} onClick={() => void proposeSave()}>Propose change</button><button type="button" className="soft-button" disabled={busy || loading || stagedStale} onClick={stageSource}>Stage source</button><span>Changes are reviewed before Falcon applies them.</span></div>
      </div>
      <aside className="code-agent"><strong>Agent</strong><p>Describe the outcome. Falcon stages a durable coding job against saved managed source — review and approve before anything lands.</p>
        <label>Durable coding objective<textarea aria-label="Coding job objective" value={codingGoal} onChange={event => { codingGoalRevision.current++; draftRevision.current++; setCodingGoal(event.target.value); }} placeholder="Build a feature or fix a failing test" /></label>
        <fieldset disabled={busy}><legend>Project permissions</legend>{(["read_repo", "write_repo", "run_tests", "run_command"] as const).map(capability => <label key={capability}><input type="checkbox" aria-label={`Grant ${capability}`} checked={codingGrants.includes(capability)} onChange={event => setCodingGrants(current => event.target.checked ? [...current.filter(item => item !== capability), capability] : current.filter(item => item !== capability))} />{capability.replace(/_/g, " ")}</label>)}</fieldset>
        <p>Uses saved managed source, not editor or staged drafts. No permissions are granted by default. Creation saves a job; inspect budgets and approve execution in Runs. Cloud continuation requires an available worker.</p>
        <WorkBudgetControls scope="Coding job budget" draft={codingBudgetDraft} busy={busy} onChange={setCodingBudgetDraft} />
        <button type="button" className="primary-button" disabled={busy || loading || !codingGoal.trim() || Boolean(workBudgetError(codingBudgetDraft))} onClick={() => void createCodingJob()}>Create coding job</button>
        {createdCodingJob && <section aria-label="Saved coding job">
          <strong>{createdCodingJob.title || createdCodingJob.goal}</strong>
          <p role="status">Durable Run · {createdCodingJob.status}{createdCodingJob.worker_active ? " · worker active" : ""}.</p>
          <small>{createdCodingJob.steps?.filter(step => step.status === "completed").length || 0}/{createdCodingJob.steps?.length || 0} planned steps completed · {createdCodingJob.tools_used?.length || 0} tools recorded.</small>
          {createdCodingJob.status === "waiting_approval" && <p>Falcon is waiting for a reviewed permission or consequential-action decision. Open the Run to inspect it.</p>}
          {createdCodingJob.status === "completed" && <p>{createdCodingJob.proof_available ? "Verified completion proof is available." : "The Run ended without available completion proof; inspect it before relying on the result."}</p>}
          {createdCodingJob.error && <p role="alert">{createdCodingJob.error}</p>}
          {codingJobRefreshError && <p role="alert">{codingJobRefreshError} The last persisted state remains visible.</p>}
          {onOpenRun && <button type="button" className="soft-button" disabled={busy} onClick={() => onOpenRun(createdCodingJob.id)}>Open plan, changes &amp; evidence</button>}
        </section>}
        <p>Production sandbox: Python scripts and pytest only, with network access disabled. JavaScript builds, dependency installation and Git execution are not currently supported by this sandbox.</p>
        <input value={command} onChange={event => setCommand(event.target.value)} aria-label="Command" placeholder="e.g. pytest -q" />
        <p>Quote arguments containing spaces. One command only; no shell pipelines or variable expansion. Server permissions still apply.</p>
        {workspace?.capabilities.terminal !== true && <p role="status">Terminal execution is disabled or configuration is unavailable.</p>}
        {workspace?.capabilities.terminal === true && <p>Execution is configured, not health-verified. The server validates each confirmed command.</p>}
        <button type="button" className="soft-button" disabled={busy || loading || workspace?.capabilities.terminal !== true || !command.trim()} onClick={() => void runCommand()}>Confirm & run</button>
        <button type="button" className="primary-button" onClick={onOpenChat}>Open coding chat <span>→</span></button>
      </aside>
    </div>
    </div>}
    <footer className="code-status-bar" aria-label="Code status">
      <span>{activeProject ? activeProject.name : "No project"}</span>
      <span>{workspace ? `rev ${workspace.revision}` : "—"}</span>
      <span>{selectedPath || "No file open"}{hasEditorDraft ? " · unsaved" : ""}</span>
      <span style={{ marginLeft: "auto" }}>{workspace?.capabilities.terminal === true ? "Terminal ready" : "Terminal gated"}</span>
    </footer>
    {stagedChanges.length > 0 && <section className="code-proposals" aria-label="Staged source changes">
      <strong>{stagedChanges.length} staged source changes · revision {stagedRevision}</strong>
      <p>Local drafts only, not saved yet. Opening another file preserves this batch. One proposal reviews and applies all staged changes together.</p>
      {stagedStale && <p role="status">Source changed since staging. Remove these changes and review current source before proposing again.</p>}
      {stagedChanges.map(change => <div key={change.path}><span>{change.operation} {change.path}{change.new_path ? ` → ${change.new_path}` : ""}</span>{(change.operation === "edit" || change.operation === "create") && <button type="button" className="soft-button" disabled={busy || loading || stagedStale} aria-label={`Edit staged ${change.path}`} onClick={() => withDraftGuard(() => {
        draftRevision.current++;
        setSelectedPath(change.operation === "edit" ? change.path : "");
        setLoadedRevision(stagedRevision);
        setNewPath(change.operation === "create" ? change.path : "");
        setContent(change.content || ""); setLoadedContent(change.content || "");
        setRenamePath(""); renamePathRevision.current++;
      }, undefined, true)}>Edit draft</button>}<button type="button" className="soft-button" disabled={busy} aria-label={`Remove staged ${change.path}`} onClick={() => {
        if (operation.current) return;
        draftRevision.current++;
        setStagedChanges(current => current.filter(item => item.path !== change.path));
      }}>Remove</button></div>)}
      <button type="button" className="primary-button" disabled={busy || loading || stagedStale} onClick={() => void proposeStaged()}>Propose staged changes</button>
    </section>}
    {commandResult && <div className="result-shell" aria-label="Code command result"><div className="result-head"><span>{commandResult.status === "timeout" ? "Timed out" : "Process exited"} · exit {commandResult.exit_code ?? "—"}</span><span>{commandResult.executable}</span></div>
      {commandResult.stdout && <section aria-label="Standard output"><strong>Standard output</strong><pre>{commandResult.stdout}</pre></section>}
      {commandResult.stderr && <section aria-label="Standard error"><strong>Standard error</strong><pre>{commandResult.stderr}</pre></section>}
      {!commandResult.stdout && !commandResult.stderr && <p>No command output.</p>}
      {(commandResult.stdout_truncated || commandResult.stderr_truncated) && <p role="status">{commandResult.stdout_truncated ? "Standard output was truncated. " : ""}{commandResult.stderr_truncated ? "Standard error was truncated. " : ""}Only bounded output is available.</p>}
      <p>Process exit is not independent verification that the requested feature works.</p>
    </div>}
    {projectId && <section className="code-proposals"><div><strong>Change review</strong><button type="button" className="soft-button" onClick={() => void refresh()}>Refresh</button></div>
      {!proposals.length && <p>No pending or historical proposals yet.</p>}
      {proposals.map(proposal => <button type="button" key={proposal.id} className={selectedProposal?.id === proposal.id ? "active" : ""} onClick={() => void inspectProposal(proposal.id)}><strong>{proposal.title}</strong><span>{proposal.status} · {proposal.change_count} change{proposal.change_count === 1 ? "" : "s"}{proposal.stale ? " · stale" : ""}</span></button>)}
      {selectedProposal && <div className="code-proposal-detail">
        <strong>{selectedProposal.title}</strong>
        <p role="status">Proposal {selectedProposal.status} · reviewed revision {selectedProposal.base_revision}
          {selectedProposal.applied_revision != null ? ` · applied revision ${selectedProposal.applied_revision}` : ""}
          {proposalStale ? " · workspace changed since review" : ""}
        </p>
        <p>Accepting applies reviewed source changes. It does not establish that tests or builds passed.</p>
        {selectedProposal.changes?.map(change => <section key={`${change.operation}:${change.path}`} aria-label={`Review ${change.operation} ${change.path}`}>
          <h4>{change.operation} {change.path}{change.new_path ? ` → ${change.new_path}` : ""}</h4>
          {Number.isSafeInteger(change.added_lines) && Number.isSafeInteger(change.removed_lines) &&
            <p>{change.added_lines} added · {change.removed_lines} removed</p>}
          <pre>{change.diff || "No content diff; review the file operation above."}</pre>
        </section>)}
        {selectedProposal.status === "pending" && <div><button type="button" className="primary-button" disabled={busy || loading || proposalStale} onClick={() => withDraftGuard(() => void decide(true))}>Accept reviewed changes</button><button type="button" className="danger-button" disabled={busy} onClick={() => withDraftGuard(() => void decide(false))}>Reject</button></div>}
      </div>}
    </section>}
    {discardDialogOpen && <ConfirmDialog
      title="Discard unsaved source?"
      description={pendingPreserveStaged.current ? "Current source or file-operation drafts are not saved. Staged changes and the coding objective will be kept." : "Current source, file-operation, staged and coding-objective drafts are not saved. Discarding them cannot be undone."}
      cancelLabel="Keep editing"
      confirmLabel="Discard draft"
      onCancel={() => resolveDraftDialog(false)}
      onConfirm={() => resolveDraftDialog(true)}
    />}
  </div>;
}
