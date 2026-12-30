// Saker Work API client. Every call goes through the shared authenticated
// request helper so sign-in, expiry and error messages behave the same way.
import { uploadWithProgress, workRequest } from "../lib/api";

/** The device's time zone, e.g. "Asia/Karachi", so Saker answers with the person's local date and time. */
function deviceTimeZone(): string | undefined {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || undefined; } catch { return undefined; }
}

export type UsageWindow = { used: number; limit: number; percent: number; resets_at: string | null };

export type WorkMode = "autonomous" | "together";

export interface Project { id: string; name: string; description: string; instructions?: string }
export interface Step {
  id: string; position: number; title: string; kind: string; capability?: string | null;
  risk_level: number; approval_required: boolean; status: string; depends_on: string[];
  success_criteria: string[]; input?: Record<string, unknown>; result?: unknown; verification?: Record<string, unknown> | null;
  error?: string | null; attempts: number; max_attempts: number;
}
export interface Approval {
  id: string; step_id: string; scope_hash: string; risk_level: number; status: string;
  requested_at?: string; expires_at?: string | null; requires_second_confirmation?: boolean;
}
export interface JobEvent { id: number; type: string; message: string; payload?: Record<string, unknown>; created_at?: string }
export interface Artifact { id: string; title: string; kind: string; url: string; version?: number; superseded?: boolean }
export interface Guidance { text: string; at: string; step_id?: string | null }
export interface Job {
  id: string; project_id: string; goal: string; title?: string; starred?: boolean; status: string; lifecycle?: string;
  mode: WorkMode; guidance: Guidance[]; current_step_id?: string | null; proof_available?: boolean;
  worker_active?: boolean; artifacts: Artifact[]; verification?: Record<string, unknown> | null;
  error?: string | null; version: number; created_at?: string; updated_at?: string;
  started_at?: string | null; completed_at?: string | null; budget?: Record<string, number>;
  consumed?: Record<string, unknown>; steps?: Step[]; approvals?: Approval[]; events?: JobEvent[];
  criterion?: { outcome_review?: OutcomeReview; user_review?: { verdict: "accepted" | "rejected"; note?: string | null; at: string } } | null;
  kind?: string; result?: { answer?: string } | null; agent?: AgentView;
}
export interface Source { title: string; url: string }
export type Product = { name: string; url: string; store: string; price?: string; image?: string; rating?: number; reviews?: number;
  pros: string[]; cons: string[]; best_for?: string; top_pick: boolean };
export type AgentEntry = { id: string; at: string } & (
  | { type: "user"; text: string; files?: string[] }
  | { type: "text"; text: string }
  | { type: "tool"; tool: string; label: string; status: "running" | "done" | "error"; summary?: string; detail?: string; sources?: Source[]; app?: string | null; url?: string; browser?: boolean; shot?: boolean; code?: string; output?: string;
      /** Apps find_app found, shown as cards with a Connect button. */ apps?: FoundApp[];
      /** Products show_products compared, shown as shopping cards. */ products?: Product[]; products_title?: string;
      /** Pictures a web search found (image row in the answer). */ images?: { url: string; alt: string }[];
      helpers?: { title: string; status: "done" | "error"; answer: string }[] }
  | { type: "approval"; tool: string; label: string; status: "waiting" | "approved" | "declined" | "failed" | "cancelled"; params: Record<string, unknown>; app?: string | null; browser?: boolean }
  | { type: "secure_input"; text: string; site: string; status: "waiting" | "done" | "skipped" | "failed"; fields: { ref: string; label: string; secret: boolean }[] }
  | { type: "question"; text: string; status: "waiting" | "answered" | "cancelled" }
  | { type: "limit"; text: string; resets_at?: string | null }
  | { type: "artifact"; title: string; kind: string }
  | { type: "file"; title: string; kind: string; url: string; size: number }
  | { type: "note"; text: string }
  | { type: "error"; text: string }
  | { type: "connect"; id: string; app: "google"; reason: string; name?: undefined }
  /** A connected app whose sign-in expired: one click to sign in again in Saker Code. */
  | { type: "connect"; id: string; app: string; name: string; reason: "reconnect" }
  | { type: "phone_action"; action: "alarm" | "timer" | "calendar_event" | "call" | "map"; title: string; summary: string; link: string;
      button: string; ics?: string; tel?: string; web?: string }
);
export interface FoundApp { source: "saker" | "directory"; id: string; name: string; about: string; url: string; transport: "http" | "sse" }
export interface AgentView { transcript: AgentEntry[]; draft: string; waiting: { kind: "approval" | "question" | "secure_input"; entry: string } | null;
  model_choice?: string; feedback?: Record<string, "up" | "down">; shared?: boolean; desktop?: string | null;
  /** Earlier answers to the last request, after an edit or retry. */ versions?: { entry: number; current: number; count: number } | null;
  /** This task waits because this many of your other tasks are running (your plan's limit). */ waiting_turn?: number | null;
  /** A private chat: nothing about it is kept on this device (not even an unsent draft). */ private?: boolean }
export interface SharedTask { title: string; created_at: string | null;
  transcript: ({ type: "user" | "text"; text: string } | { type: "tool"; label: string; sources: Source[] } | { type: "artifact"; title: string })[] }
export interface OutcomeReview { status: "passed" | "gaps" | "unavailable"; missing: string[]; summary: string; reviewed_at: string;
  requirements?: { text: string; met: boolean }[] }
export interface Brief { understanding: string; requirements: string[]; assumptions: string[]; approach: string; risks: string[] }
export interface Decision {
  job_id: string; project_id: string; job_title: string; step_title: string; capability?: string | null;
  decision: { id: string; step_id: string; scope_hash: string; status: string; risk_level: number;
    requested_at?: string; expires_at?: string | null; requires_second_confirmation: boolean };
}
export interface Proof {
  job_id: string; project_id: string; status: string; verified_at: string;
  verification?: Record<string, unknown> | null;
  steps: { step_id: string; status: string; observation_ids: string[] }[];
  deliverables: { id: string; kind: string; version?: number | null; sha256?: string | null }[];
}
export interface PublicReceipt {
  receipt_id: string; title: string; verified_at: string | null; steps: { title: string; evidence: number }[];
  evidence_records: number; deliverables: number; checks_passed: boolean; digest: string; issuer: string;
  outcome_review?: "passed" | "gaps" | "unavailable" | null; accepted_by_owner?: boolean;
}
export const receiptUrl = (token: string) => `${window.location.origin}${window.location.pathname}#/receipt/${token}`;
export interface ProofReceiptRow { job_id: string; project_id: string; title: string; kind: string; completed_at?: string }
export interface Usage {
  plan: string; plan_name?: string | null; connected: boolean;
  session: UsageWindow | null; weekly: UsageWindow | null; extra_credits: number;
  blocked: "session" | "weekly" | null; message: string | null; in_progress: number;
  task_cap: { max_total_cost_usd: number; max_runtime_seconds: number; max_model_calls: number };
}
export interface Metrics {
  window: number; finished: number; completed_with_proof: number; completed_without_proof: number;
  failed_or_blocked: number; cancelled: number; proven_success_rate: number | null; definition: string;
}
export interface Routine {
  id: string; project_id: string; title: string; objective: string; status: "active" | "paused" | "cancelled";
  schedule_cron?: string | null; next_run_at?: string | null; last_run_at?: string | null; run_count?: number;
}
export interface PlanInfo { monthly_price: number; monthly_requests: number; members: number; monthly_tasks?: number }
export interface BillingStatus { organization_id: string; plan: string; status: string; managed_by?: "saker" | "work" }

export interface GoogleStatus {
  connector: string; name: string; configured: boolean; connected: boolean;
  account: string | null; capabilities: string[]; connected_at: string | null;
  /** What connecting (again) allows on this server. */ available?: string[];
}

export interface Account { username: string; display_name?: string | null; email: string | null; email_verified: boolean; mfa_enabled: boolean; plan: string }
export interface AuthSessionRow {
  id: string; user_agent: string | null; ip_address: string | null; created_at: string; expires_at: string;
  revoked: boolean; active: boolean; current: boolean; last_seen_at: string | null; new_environment: boolean;
}
export interface Identity { id: string; provider: string; email: string | null; created_at: string }
export interface Notice { id: string; title: string; message: string; created_at: string; read_at: string | null; work_job_id?: string | null }

export interface ModelChoice { usage?: number | null; id: string; label: string; description: string; available: boolean; provider: string; provider_name: string; reason: string | null; plan_locked?: boolean; plan_needed?: string }
export interface EffortChoice { id: string; label: string; description: string }
export interface ModelCatalog { models: ModelChoice[]; efforts: EffortChoice[]; default_model: string; default_effort: string }
export interface Skill { id: string; name: string; description: string; category: string; enabled: boolean }
export interface Plugin { id: string; name: string; description: string; category: string; publisher: string; enabled: boolean; permissions: string[] }
export interface ToolServer { name: string; tools: number }
export interface EditableArtifact { id: string; project_id: string; title: string; kind: string; content: string; current_version: number; updated_at: string;
  shared?: boolean; share_path?: string | null }
export interface ArtifactVersion { version: number; content: string; created_at: string }
export interface ArtifactComment { id: string; parent_id: string | null; author: "person" | "saker"; quote: string; body: string;
  version: number | null; resolved: boolean; job_id: string | null; working: boolean; created_at: string | null }
export interface UploadedDoc { id: string; filename: string; status: string; error: string | null; extension: string }
export interface CarePlan { project_id: string; enabled: boolean; about: string; goals: string; cadence: "daily" | "weekly" | "monthly"; auto_apply: boolean; next_run_at: string | null; last_run_at: string | null; last_job_id: string | null; exists: boolean }
export interface SiteCheck { url: string; final_url?: string; at: string; up: boolean; status?: number; ms?: number; https?: boolean;
  title?: string; description?: string; issues: string[]; broken_links?: string[]; images_without_alt?: number; links_checked?: number;
  lighthouse?: { performance?: number; accessibility?: number; best_practices?: number; seo?: number; lcp_ms?: number; cls?: number; at?: string; top_fixes?: string[] } }
export interface RivalCheck { url: string; label?: string; at: string; up: boolean; title?: string; prices?: string[]; changes?: string[]; missed?: string }
export interface GuardianCheck { at: string; sites: SiteCheck[]; competitors?: RivalCheck[] }
/** How the latest look for ideas broke off: being tried again, paused by the usage limit, or given up until its next day. */
export interface CareRun { state: "retrying" | "limited" | "gave_up"; job_id: string; ended_at: string | null; next_at: string | null }
export interface Guardian extends CarePlan { id: string; name: string; kind: "website" | "growth" | "social" | "general";
  assets: { url: string; label: string; role?: "mine" | "competitor" }[]; last_check: GuardianCheck | null; last_check_at: string | null;
  checks: { at: string; down: number; issues: number; broken_links: number; ms: number }[]; ideas_waiting: number;
  last_run?: CareRun | null;
  /** What watched competitors changed recently, oldest first. */ competitor_moves?: { at: string; who: string; text: string }[] }
export interface ResultChange { what: string; before: number | string; after: number | string; better: boolean }
/** How an idea did. verdict/changes: the site checks. app: the person's own numbers in a connected app, a week or more after. */
/** How an approved idea's task ended: done as approved, done with a difference (and what), or not finished. */
/** How an approved idea's task went. "working": a one-tap follow-up (make it match, or try again) is running. */
export interface IdeaDone { state: "matches" | "differs" | "done" | "failed" | "working"; differs?: string; at: string;
  kind?: "match" | "retry"; kept?: boolean; stopped?: boolean }
export type FollowUp = "match" | "retry" | "keep";
export interface IdeaResult { done?: IdeaDone; verdict?: string; checked_at?: string; undo_job_id?: string; undone_at?: string; changes?: ResultChange[];
  app?: { app: string; app_name: string; outcome: "better" | "same" | "worse"; verdict: string; changes: ResultChange[]; note?: string; checked_at: string } }
/** Why an idea works: a page Saker read, or the person's own numbers read from a connected app (Shopify, Stripe…). */
export type CareEvidence = { title: string; url: string; app?: undefined } | { title: string; app: string; app_name: string; excerpt?: string; url?: undefined };
export interface CareIdea { plan_id?: string; result?: IdeaResult | null; measured_at?: string | null; id: string; project_id: string; title: string; why: string; example: string; evidence: CareEvidence[]; action: string; impact: "high" | "medium" | "low"; effort: string; safe: boolean; status: "new" | "approved" | "dismissed" | "later" | "auto" | "undone" | "rolled_back"; note: string | null; job_id: string | null; created_at: string | null }
/** Why an idea isn't for now, in one tap: "later" lets it come back in a month. */
export type NotNowWhy = "later" | "not_for_us" | "done_already" | "too_much";
export interface FileEntry { path: string; type: "file" | "directory"; size_bytes: number }

const json = async <T>(path: string, init?: RequestInit) => (await workRequest(path, init)).json() as Promise<T>;
export type SlackWorkspace = { id: string; team: string; project_id: string | null; people: number };

const post = <T>(path: string, body?: unknown) =>
  json<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });
const id = encodeURIComponent;

/** Tasks we already have: opening one shows it at once while the latest is fetched. */
export const jobCache = new Map<string, Job>();
const remember = (job: Job) => { jobCache.set(job.id, job); return job; };

export const workApi = {
  projects: () => json<Project[]>("/projects"),
  project: (projectId: string) => json<Project>(`/projects/${id(projectId)}`),
  createProject: (name: string) => post<Project>("/projects", { name, description: "" }),
  updateProject: (projectId: string, changes: { name?: string; description?: string; instructions?: string }) =>
    json<Project>(`/projects/${id(projectId)}`, { method: "PATCH", body: JSON.stringify(changes) }),
  carePlan: (projectId: string) => json<CarePlan>(`/work/care/projects/${id(projectId)}`),
  saveCarePlan: (projectId: string, plan: Pick<CarePlan, "enabled" | "about" | "goals" | "cadence" | "auto_apply">) =>
    json<CarePlan>(`/work/care/projects/${id(projectId)}`, { method: "PUT", body: JSON.stringify(plan) }),
  runCare: (projectId: string) => post<{ job_id: string }>(`/work/care/projects/${id(projectId)}/run`),
  guardians: (projectId: string) => json<{ guardians: Guardian[] }>(`/work/care/projects/${id(projectId)}/guardians`),
  createGuardian: (projectId: string, body: { kind: Guardian["kind"]; name?: string; about: string; goals: string;
    assets: { url: string; label?: string; role?: "mine" | "competitor" }[]; cadence: Guardian["cadence"]; auto_apply: boolean }) =>
    post<Guardian>(`/work/care/projects/${id(projectId)}/guardians`, body),
  updateGuardian: (guardianId: string, body: Partial<Pick<Guardian, "name" | "about" | "goals" | "cadence" | "auto_apply" | "enabled">> & { assets?: { url: string; label?: string; role?: "mine" | "competitor" }[] }) =>
    json<Guardian>(`/work/care/guardians/${id(guardianId)}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteGuardian: (guardianId: string) => workRequest(`/work/care/guardians/${id(guardianId)}`, { method: "DELETE" }).then(() => undefined),
  runGuardian: (guardianId: string) => post<{ job_id: string }>(`/work/care/guardians/${id(guardianId)}/run`),
  checkGuardian: (guardianId: string) => post<Guardian>(`/work/care/guardians/${id(guardianId)}/check`),
  /** A site is down: start a task that finds the cause and fixes it with the person (or return the one running). */
  fixSite: (guardianId: string, url: string) => post<{ job_id: string; started: boolean }>(`/work/care/guardians/${id(guardianId)}/fix`, { url }),
  careOverview: () => json<unknown>("/work/care/overview"),
  careIdeas: (projectId: string) => json<CareIdea[]>(`/work/care/ideas?project_id=${id(projectId)}`),
  approveIdea: (ideaId: string, note?: string, example?: string) =>
    post<CareIdea>(`/work/care/ideas/${id(ideaId)}/approve`, { note: note || null, ...(example ? { example } : {}) }),
  undoIdea: (ideaId: string) => post<CareIdea & { job_id: string }>(`/work/care/ideas/${id(ideaId)}/undo`),
  /** After an idea's task ended: make a different result match what was approved, try a stopped one again, or keep it. */
  followUpIdea: (ideaId: string, kind: FollowUp) => post<CareIdea & { job_id?: string }>(`/work/care/ideas/${id(ideaId)}/follow-up`, { kind }),
  dismissIdea: (ideaId: string, note?: string, why?: NotNowWhy) =>
    post<CareIdea>(`/work/care/ideas/${id(ideaId)}/dismiss`, { note: note || null, ...(why ? { why } : {}) }),
  jobs: () => json<{ jobs: Job[] }>("/work/jobs").then(r => r.jobs),
  memory: () => json<{ enabled: boolean; items: { id: number; text: string; updated_at: string | null }[] }>("/work/memory"),
  addMemory: (text: string) => post<{ id: number; text: string }>("/work/memory", { text }),
  editMemory: (memoryId: number, text: string) => workRequest(`/work/memory/${memoryId}`, { method: "PATCH", body: JSON.stringify({ text }), headers: { "Content-Type": "application/json" } }),
  deleteMemory: (memoryId: number) => workRequest(`/work/memory/${memoryId}`, { method: "DELETE" }),
  clearMemory: () => workRequest("/work/memory", { method: "DELETE" }),
  setMemoryEnabled: (enabled: boolean) => workRequest("/work/memory/settings", { method: "PUT", body: JSON.stringify({ enabled }), headers: { "Content-Type": "application/json" } }),
  renameJob: (jobId: string, title: string) => workRequest(`/work/jobs/${id(jobId)}`, { method: "PATCH", body: JSON.stringify({ title }), headers: { "Content-Type": "application/json" } }),
  starJob: (jobId: string, starred: boolean) => json<{ id: string; starred: boolean }>(`/work/jobs/${id(jobId)}/star`, { method: "PUT", body: JSON.stringify({ starred }) }),
  moveJob: (jobId: string, projectId: string) => json<{ id: string; project_id: string }>(`/work/jobs/${id(jobId)}/project`, { method: "PUT", body: JSON.stringify({ project_id: projectId }) }),
  deleteJob: (jobId: string) => workRequest(`/work/jobs/${id(jobId)}`, { method: "DELETE" }),
  job: (jobId: string) => json<Job>(`/work/jobs/${id(jobId)}`).then(remember),
  create: (projectId: string, goal: string, mode: WorkMode, documentIds: string[] = [], model = "auto", engine: "agent" | "pipeline" = "agent",
           extras: { style?: string; research?: boolean; incognito?: boolean } = {}) =>
    post<Job>("/work/jobs", { project_id: projectId, goal, mode, engine, time_zone: deviceTimeZone(), ...(documentIds.length ? { document_ids: documentIds } : {}), ...(model !== "auto" ? { model } : {}),
      ...(extras.style && extras.style !== "normal" ? { style: extras.style } : {}), ...(extras.research ? { research: true } : {}), ...(extras.incognito ? { incognito: true } : {}) }).then(remember),
  agentSecureInput: (jobId: string, values: Record<string, string> | null, note?: string) =>
    post<Job>(`/work/jobs/${id(jobId)}/agent/secure-input`, { values, ...(note ? { note } : {}) }),
  driveBrowser: (jobId: string, cmd: object) => post<{ url: string; title: string; image: string }>(`/work/jobs/${id(jobId)}/browser/drive`, cmd),
  driveProjectBrowser: (projectId: string, cmd: object) => post<{ url: string; title: string; image: string }>(`/work/projects/${id(projectId)}/browser/drive`, cmd),
  browserStepShot: async (jobId: string, entryId: string) => URL.createObjectURL(await (await workRequest(`/work/jobs/${id(jobId)}/agent/browser/${id(entryId)}.jpg`)).blob()),
  browserShot: async (jobId: string) => URL.createObjectURL(await (await workRequest(`/work/jobs/${id(jobId)}/agent/browser.jpg`)).blob()),
  signIns: (projectId: string) => json<{ sites: string[] }>(`/work/care/projects/${id(projectId)}/sign-ins`),
  signOutEverywhere: (projectId: string) => json<{ sites: string[] }>(`/work/care/projects/${id(projectId)}/sign-ins`, { method: "DELETE" }),
  agentDecide: (jobId: string, approve: boolean, note?: string) =>
    post<Job>(`/work/jobs/${id(jobId)}/agent/decision`, { approve, ...(note ? { note } : {}) }),
  agentReply: (jobId: string, text: string, opts: { model?: string; documentIds?: string[]; mode?: WorkMode; style?: string; research?: boolean } = {}) =>
    post<Job>(`/work/jobs/${id(jobId)}/agent/reply`, {
      text, time_zone: deviceTimeZone(), ...(opts.model && opts.model !== "auto" ? { model: opts.model } : {}),
      ...(opts.documentIds?.length ? { document_ids: opts.documentIds } : {}), ...(opts.mode ? { mode: opts.mode } : {}),
      ...(opts.style ? { style: opts.style } : {}), ...(opts.research ? { research: true } : {}) }),
  agentFeedback: (jobId: string, entry: string, rating: "up" | "down" | null, details?: { reason: FeedbackReason; comment?: string }) =>
    post<{ feedback: Record<string, "up" | "down"> }>(`/work/jobs/${id(jobId)}/agent/feedback`, { entry, rating, ...details }),
  agentVersion: (jobId: string, index: number) => post<Job>(`/work/jobs/${id(jobId)}/agent/version`, { index }),
  agentRetry: (jobId: string, text?: string) => post<Job>(`/work/jobs/${id(jobId)}/agent/retry`, text ? { text } : {}),
  agentShare: (jobId: string) => post<{ token: string }>(`/work/jobs/${id(jobId)}/agent/share`),
  agentUnshare: (jobId: string) => workRequest(`/work/jobs/${id(jobId)}/agent/share`, { method: "DELETE" }),
  models: () => json<ModelCatalog>("/work/models"),
  skills: () => json<{ skills: Skill[] }>("/skills").then(r => r.skills),
  setSkill: (skillId: string, enabled: boolean) =>
    json<unknown>(`/skills/${id(skillId)}/installation`, { method: "PUT", body: JSON.stringify({ enabled }) }),
  plugins: () => json<{ plugins: Plugin[] }>("/plugins").then(r => r.plugins),
  installPlugin: (pluginId: string) => json<unknown>(`/plugins/${id(pluginId)}/installation`, { method: "PUT" }),
  removePlugin: (pluginId: string) => workRequest(`/plugins/${id(pluginId)}/installation`, { method: "DELETE" }),
  toolServers: () => json<{ available: boolean; servers: ToolServer[] }>("/work/tool-servers"),
  editableArtifacts: () => json<{ artifacts: EditableArtifact[] }>("/artifacts/editable").then(r => r.artifacts),
  editableArtifact: (artifactId: string) => json<EditableArtifact>(`/artifacts/editable/${id(artifactId)}`),
  artifactPreview: (artifactId: string) => post<{ path: string }>(`/artifacts/editable/${id(artifactId)}/preview`),
  copySharedArtifact: (token: string) => post<EditableArtifact>(`/artifacts/shared/${id(token)}/copy`),
  shareArtifact: (artifactId: string, on: boolean) => post<{ shared: boolean; share_path: string | null }>(`/artifacts/editable/${id(artifactId)}/share`, { on }),
  // Saves a file Saker made (a spreadsheet, chart, PDF...) from its download link.
  downloadFile: async (url: string, name: string) => {
    const response = await workRequest(url.replace(/^\/api\/v1/, ""));
    const href = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    link.href = href;
    link.download = name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(href), 1000);
  },
  // A look inside a file Saker made, for the side panel: a small page, or how the browser shows it itself.
  filePreview: async (url: string): Promise<{ kind: "page"; html: string } | { kind: "pdf" | "image" | "video" | "audio" | "none" }> => {
    const response = await workRequest(`${url.replace(/^\/api\/v1/, "")}/preview`);
    if ((response.headers.get("content-type") ?? "").includes("text/html")) return { kind: "page", html: await response.text() };
    return response.json();
  },
  // Saves a document Saker wrote as a Word, Markdown or web page file.
  chromeCode: (kind: "chrome" | "pc" = "chrome") => post<{ code: string; minutes: number }>("/chrome/code", { kind }),
  chromeDevices: () => json<{ devices: { id: string; name: string; kind?: "chrome" | "pc"; online: boolean; last_seen_at: string | null }[] }>("/chrome/devices"),
  slack: () => json<{ available: boolean; workspaces: SlackWorkspace[] }>("/slack"),
  slackInstall: () => post<{ url: string }>("/slack/install"),
  slackProject: (installId: string, projectId: string | null) =>
    json<{ ok: boolean }>(`/slack/${id(installId)}/project`, { method: "PUT", body: JSON.stringify({ project_id: projectId }) }),
  slackRemove: (installId: string) => workRequest(`/slack/${id(installId)}`, { method: "DELETE" }).then(() => undefined),
  slackLink: (token: string) => post<{ team: string }>("/slack/link", { token }),
  chromeUnlink: (deviceId: string) => workRequest(`/chrome/devices/${id(deviceId)}`, { method: "DELETE" }).then(() => undefined),
  artifactVersions: (artifactId: string) => json<{ versions: ArtifactVersion[] }>(`/artifacts/editable/${id(artifactId)}/versions`).then(r => r.versions),
  restoreArtifact: (artifactId: string, version: number, expected_version: number) =>
    post<EditableArtifact>(`/artifacts/editable/${id(artifactId)}/restore`, { version, expected_version }),
  artifactComments: (artifactId: string) => json<{ comments: ArtifactComment[] }>(`/artifacts/editable/${id(artifactId)}/comments`).then(r => r.comments),
  addArtifactComment: (artifactId: string, body: { body: string; quote?: string; parent_id?: string | null; ask_saker?: boolean }) =>
    post<ArtifactComment>(`/artifacts/editable/${id(artifactId)}/comments`, body),
  resolveArtifactComment: (artifactId: string, commentId: string, resolved: boolean) =>
    json<ArtifactComment>(`/artifacts/editable/${id(artifactId)}/comments/${id(commentId)}`, { method: "PATCH", body: JSON.stringify({ resolved }) }),
  deleteArtifactComment: (artifactId: string, commentId: string) =>
    workRequest(`/artifacts/editable/${id(artifactId)}/comments/${id(commentId)}`, { method: "DELETE" }).then(() => undefined),
  saveArtifact: (artifactId: string, body: { title: string; content: string; expected_version: number; project_id?: string | null }) =>
    json<EditableArtifact>(`/artifacts/editable/${id(artifactId)}`, { method: "PUT", body: JSON.stringify(body) }),
  renameArtifact: (artifactId: string, title: string) =>
    json<EditableArtifact>(`/artifacts/editable/${id(artifactId)}`, { method: "PATCH", body: JSON.stringify({ title }) }),
  deleteArtifact: (artifactId: string) => workRequest(`/artifacts/editable/${id(artifactId)}`, { method: "DELETE" }).then(() => undefined),
  createArtifact: (body: { title: string; kind: string; content?: string; project_id?: string | null }) =>
    post<EditableArtifact>("/artifacts/editable", body),
  downloadArtifact: async (artifactId: string, format: "docx" | "md" | "html" | "xlsx" | "csv" | "pptx" | "svg" | "mp4", title: string) => {
    const response = await workRequest(`/artifacts/editable/${id(artifactId)}/export/${format}`);
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = `${title.replace(/[^\p{L}\p{N} ._-]+/gu, "").trim().slice(0, 80) || "Saker document"}.${format}`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
  /** Upload a file or photo for a task. Photos are described by a vision model so tasks can search them. */
  upload: (projectId: string, file: File, onProgress?: (fraction: number) => void) => {
    const form = new FormData();
    form.append("file", file);
    return uploadWithProgress<UploadedDoc>(`/files?project_id=${id(projectId)}&folder=attachments`, form, onProgress);
  },
  fileBlobUrl: async (url: string) => URL.createObjectURL(await (await workRequest(url.replace(/^\/api\/v1/, ""))).blob()),
  run: (jobId: string) => post<Job>(`/work/jobs/${id(jobId)}/run`),
  resume: (jobId: string) => post<Job>(`/work/jobs/${id(jobId)}/resume`),
  pause: (jobId: string) => post<Job>(`/work/jobs/${id(jobId)}/pause`),
  cancel: (jobId: string) => post<Job>(`/work/jobs/${id(jobId)}/cancel`),
  setMode: (jobId: string, mode: WorkMode) =>
    post<{ change: { previous: WorkMode; mode: WorkMode; resume: boolean }; job: Job }>(`/work/jobs/${id(jobId)}/mode`, { mode }),
  steer: (jobId: string, text: string) =>
    post<{ guidance: Guidance[]; job: Job }>(`/work/jobs/${id(jobId)}/guidance`, { text }),
  approve: (jobId: string, stepId: string, scopeHash: string, confirmation?: string) =>
    post<unknown>(`/work/jobs/${id(jobId)}/steps/${id(stepId)}/approve`,
      { scope_hash: scopeHash, ...(confirmation ? { confirmation_scope_hash: confirmation } : {}) }),
  reject: (jobId: string, stepId: string, scopeHash: string) =>
    post<unknown>(`/work/jobs/${id(jobId)}/steps/${id(stepId)}/reject`, { scope_hash: scopeHash }),
  respondToOutcome: (jobId: string, accepted: boolean, note?: string) =>
    post<Job>(`/work/jobs/${id(jobId)}/outcome`, { accepted, note }),
  proof: (jobId: string) => json<Proof>(`/work/jobs/${id(jobId)}/proof`),
  shareState: (jobId: string) => json<{ token: string | null }>(`/work/jobs/${id(jobId)}/proof/share`),
  share: (jobId: string) => post<{ token: string }>(`/work/jobs/${id(jobId)}/proof/share`),
  unshare: (jobId: string) => json<{ token: null }>(`/work/jobs/${id(jobId)}/proof/share`, { method: "DELETE" }),
  sharedTask: (token: string) => json<SharedTask>(`/work/shared/${encodeURIComponent(token)}`),
  publicReceipt: (token: string) => json<PublicReceipt>(`/work/receipts/${encodeURIComponent(token)}`),
  proofLibrary: () => json<{ proof: ProofReceiptRow[] }>("/work/proof?limit=50").then(r => r.proof),
  decisions: () => json<{ decisions: Decision[] }>("/work/decisions").then(r => r.decisions ?? []),
  metrics: () => json<Metrics>("/work/metrics"),
  usage: () => json<Usage>("/work/usage"),
  routines: () => json<{ missions: Routine[] }>("/work/missions").then(r => r.missions),
  createRoutine: (projectId: string, title: string, objective: string, cron: string | null) =>
    post<Routine>("/work/missions", {
      project_id: projectId, title, objective, success_criteria: ["Saker finishes the task"], engine: "agent",
      ...(cron ? { schedule_cron: cron, max_scheduled_runs: 100, time_zone: deviceTimeZone() } : {}),
    }),
  setRoutineState: (routineId: string, state: "active" | "paused" | "cancelled") =>
    post<Routine>(`/work/missions/${id(routineId)}/state`, { status: state }),
  runRoutine: (routineId: string) =>
    post<unknown>(`/work/missions/${id(routineId)}/runs`, { trigger_key: `manual:${Date.now()}` }),
  google: () => json<GoogleStatus>("/connectors/google"),
  connectGoogle: () => post<{ authorize_url: string }>("/connectors/google/connect"),
  disconnectGoogle: () => workRequest("/connectors/google", { method: "DELETE" }),
  me: () => json<Account>("/account/me"),
  retention: () => json<{ days: number | null; choices: number[] }>("/preferences/retention"),
  setRetention: (days: number | null) => json<{ days: number | null }>("/preferences/retention", { method: "PUT", body: JSON.stringify({ days }) }),
  preferences: () => json<{ custom_instructions: string; reply_language: string }>("/preferences"),
  savePreferences: (custom_instructions: string, reply_language?: string) =>
    json<{ custom_instructions: string; reply_language: string }>("/preferences", { method: "PUT", body: JSON.stringify({ custom_instructions, reply_language }) }),
  notifications: () => json<{ notifications: Notice[]; work_enabled: boolean; unread_count: number }>("/notifications?limit=20"),
  markRead: (noticeId: string) => post<unknown>(`/notifications/${id(noticeId)}/read`),
  setNotifications: (work_enabled: boolean) =>
    json<{ work_enabled: boolean }>("/notifications/preferences", { method: "PUT", body: JSON.stringify({ work_enabled }) }),
  changePassword: (current_password: string, new_password: string) =>
    post<{ message: string }>("/account/change-password", { current_password, new_password }),
  mfaStatus: () => json<{ enabled: boolean; recovery_codes_remaining: number }>("/account/mfa/status"),
  mfaSetup: () => post<{ secret: string; otpauth: string }>("/account/mfa/setup"),
  mfaEnable: (code: string) => post<{ enabled: boolean; recovery_codes: string[] }>("/account/mfa/enable", { code }),
  mfaDisable: (code: string) => post<{ enabled: boolean }>("/account/mfa/disable", { code }),
  sessions: () => json<AuthSessionRow[]>("/account/sessions"),
  revokeSession: (sessionId: string) => workRequest(`/account/sessions/${id(sessionId)}`, { method: "DELETE" }),
  revokeOtherSessions: () => post<{ revoked_count: number }>("/account/sessions/revoke-others"),
  identities: () => json<Identity[]>("/account/oauth/identities"),
  exportData: () => workRequest("/account/data-export").then(r => r.blob()),
  deleteAccount: (current_password: string, confirmation: string) =>
    json<{ message: string }>("/account", { method: "DELETE", body: JSON.stringify({ current_password, confirmation }) }),
  billing: () => json<BillingStatus>("/billing/status"),
  plans: () => json<{ plans: Record<string, PlanInfo> }>("/commercial/plans").then(r => r.plans),
  checkout: (plan: string, interval: "month" | "year" = "month") =>
    json<{ checkout_url: string } | { switched: true; plan: string }>(`/billing/checkout?plan=${id(plan)}&interval=${interval}`, { method: "POST" }),
  portal: () => post<{ portal_url: string }>("/billing/portal"),
  buyExtraUsage: (usd: number) => post<{ checkout_url: string }>(`/billing/extra-usage?usd=${usd}`),
  files: (projectId: string) =>
    json<{ entries: FileEntry[] }>(`/work/projects/${id(projectId)}/files`).then(r => r.entries),
  writeFile: (projectId: string, path: string, content: string) =>
    json<{ path: string; revision: number }>(`/work/projects/${id(projectId)}/files`,
      { method: "PUT", body: JSON.stringify({ path, content }) }),
};

export const TERMINAL = new Set(["completed", "cancelled", "failed", "needs_attention"]);
export const WAITING_ON_YOU = new Set(["waiting_approval", "waiting_input"]);

export function statusLabel(status: string): string {
  return ({
    pending: "Starting", queued: "Queued", running: "Working", waiting_approval: "Needs your OK", waiting_input: "Needs your answer",
    paused: "Paused", blocked: "Blocked", failed: "Could not finish", cancelled: "Stopped",
    completed: "Done", needs_attention: "Done, not proven",
  } as Record<string, string>)[status] ?? status.replace(/_/g, " ");
}

export function tone(status: string): "live" | "needs" | "proven" | "stopped" | "idle" {
  if (status === "completed") return "proven";
  if (status === "waiting_approval" || status === "waiting_input" || status === "blocked" || status === "needs_attention") return "needs";
  if (status === "running" || status === "queued" || status === "pending") return "live";
  if (status === "failed" || status === "cancelled") return "stopped";
  return "idle";
}

export function parseTime(value: string): Date {
  // The API sends UTC; older rows may omit the zone designator.
  return new Date(/(Z|[+-]\d\d:?\d\d)$/.test(value) ? value : value + "Z");
}

export function when(value?: string | null): string {
  if (!value) return "";
  const date = parseTime(value);
  const minutes = Math.round((Date.now() - date.getTime()) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 60 * 24) return `${Math.round(minutes / 60)} h ago`;
  return date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export const shareUrl = (token: string) => `${window.location.origin}${window.location.pathname}#/shared/${token}`;

export type FeedbackReason = "harmful" | "untrue" | "instructions" | "other";
