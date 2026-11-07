// Falcon AI API client.
// Centralizes authentication, chat, workspace, document, memory,
// multimodal, and plugin requests.
//
// In development Vite normally proxies /api to FastAPI.
// In production VITE_API_URL should point to the deployed API.

import { createChatProtocol, isWorkflowRun, parseChatSources, type WorkflowRun, type ChatSource } from "./chatProtocol";
import { financeMarketPath, type FinanceMarketKind } from "./financeMarket";
import { expireCurrentSession } from "./authExpiration";
import type { WorkBudgetOverrides } from "./workBudget";
export type { WorkflowRun } from "./chatProtocol";

const BASE = (import.meta as any).env?.VITE_API_URL || "/api/v1";
const TOKEN_KEY = "falcon_token";

// -----------------------------------------------------------------------------
// Types
// -----------------------------------------------------------------------------

export interface RouteInfo {
  provider: string;
  model: string;
}

export interface ChatSummary {
  id: number;
  title: string;
  project_id?: string | null;
  created_at?: string;
  updated_at?: string;
}

export interface Message {
  id?: number;
  role: "user" | "assistant" | "system";
  message: string;
  routing?: RouteInfo | null;
  workflow_run?: WorkflowRun | null;
  /** Local streaming recovery state; absent on normal historical responses. */
  response_state?: "stopped" | "interrupted";
  created_at?: string;
  sources?: ChatSource[] | null;
}

export interface AgentResult {
  goal: string;
  context?: Record<string, unknown>;
  trace?: unknown;
  plan?: unknown;
  model?: unknown;
  response?: string;
  verification?: unknown;
}

export interface IntelligenceResult {
  task_id: string;
  plan: unknown;
  execution: unknown;
  reflection: unknown;
  verification: unknown;
  response: string;
}

export interface ResearchPlan {
  query: string;
  strategy: string[];
  mode: ResearchMode;
  search_queries: string[];
}

export type ResearchMode = "deep" | "quick" | "market" | "academic";

export interface ResearchSource {
  url: string;
  title: string;
  snippet: string;
  credibility: number;
}

export interface ResearchRun {
  pause_requested?: boolean;
  worker_active?: boolean;
  execution_service?: WorkJob["execution_service"];
  budget?: Record<string, number>;
  consumed?: Record<string, number>;
  steps?: Array<{id: string; title: string; kind: string; status: string; attempts: number; max_attempts: number;
    started_at?: string | null; completed_at?: string | null; verified: boolean; error?: string | null}>;
  plan_revision_allowed?: boolean;
  id?: string;
  work_job_id?: string | null;
  proof_available?: boolean;
  version?: number;
  deliverables?: Array<{ id: string; title: string; kind: string; version: number; source_run_id?: string }>;
  project_id?: string | null;
  query: string;
  mode?: ResearchMode;
  status?: "queued" | "running" | "paused" | "waiting_for_decision" | "blocked" | "cancelled" | "completed" | "needs_attention" | "failed";
  progress?: number;
  search_queries?: string[];
  sources: ResearchSource[];
  evidence?: Array<{ source_id:number; title:string; url:string; excerpt:string; quality_score:number; quality_reasons:string[] }>;
  citations: string[];
  contradictions: unknown[];
  report_markdown?: string;
  warnings?: string[];
  error?: string;
  created_at?: string;
}

export interface BusinessAnalysis {
  problem: string;
  analysis: unknown;
}

export interface Memory {
  id?: number;
  username?: string;
  key: string;
  value: string;
  created_at?: string;
  updated_at?: string;
}

export interface MultimodalRequirements {
  [key: string]: unknown;
}

export interface PluginInfo {
  id: string;
  name: string;
  version: string;
  publisher: string;
  description: string;
  category: string;
  permissions: string[];
  risk: string;
  tool_id: string;
  requires_connection: boolean;
  enabled: boolean;
  installed_version: string | null;
}

export interface UploadResult {
  message: string;
  filename: string;
  characters: number;
}

export interface ChatResponse {
  response: string;
  routing?: RouteInfo | null;
  workflow_run?: WorkflowRun | null;
}

// -----------------------------------------------------------------------------
// Errors
// -----------------------------------------------------------------------------

export class ApiError extends Error {
  status: number;
  retryAfterSeconds: number | null;

  constructor(message: string, status: number, retryAfterSeconds: number | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

// -----------------------------------------------------------------------------
// Authentication
// -----------------------------------------------------------------------------

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

export function logout(): void {
  setToken(null);
}

export function getUsernameFromToken(): string | null {
  const token = getToken();

  if (!token) {
    return null;
  }

  try {
    const parts = token.split(".");

    if (parts.length < 2) {
      return null;
    }

    const base64 = parts[1]
      .replace(/-/g, "+")
      .replace(/_/g, "/");

    const payload = JSON.parse(atob(base64));

    return typeof payload.sub === "string" ? payload.sub : null;
  } catch {
    return null;
  }
}

// -----------------------------------------------------------------------------
// Generic request helper
// -----------------------------------------------------------------------------

async function request(
  path: string,
  init: RequestInit = {}
): Promise<Response> {
  const token = getToken();

  const headers = new Headers(init.headers || {});

  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  if (
    init.body &&
    !(init.body instanceof FormData) &&
    !(init.body instanceof URLSearchParams) &&
    !headers.has("Content-Type")
  ) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers,
  });

  if (res.status === 401) {
    expireCurrentSession(token, getToken(), () => {
      setToken(null);
      window.dispatchEvent(new Event("falcon:auth-expired"));
    });
  }

  if (!res.ok) {
    let detail =
      res.statusText ||
      `Request failed with status ${res.status}`;

    try {
      const data = await res.json();

      if (typeof data?.detail === "string") {
        detail = data.detail;
      } else if (typeof data?.detail?.message === "string") {
        detail = data.detail.message;
      } else if (typeof data?.error === "string") {
        detail = data.error;
      } else if (typeof data?.message === "string") {
        detail = data.message;
      }
    } catch {
      // Ignore non-JSON error responses.
    }

    const retryAfterRaw = res.status === 429 ? res.headers.get("Retry-After") : null;
    const retryAfterNumber = retryAfterRaw && /^\d+$/.test(retryAfterRaw) ? Number(retryAfterRaw) : null;
    const retryAfterSeconds = retryAfterNumber !== null && Number.isSafeInteger(retryAfterNumber)
      ? Math.min(Math.max(retryAfterNumber, 1), 86_400) : null;
    throw new ApiError(detail, res.status, retryAfterSeconds);
  }

  return res;
}

// -----------------------------------------------------------------------------
// Auth
// -----------------------------------------------------------------------------

export async function register(
  username: string,
  email: string,
  password: string
): Promise<any> {
  const res = await request("/register", {
    method: "POST",
    body: JSON.stringify({
      username,
      email,
      password,
    }),
  });

  const data = await res.json();

  if (data?.error) {
    throw new ApiError(data.error, 400);
  }

  return data;
}

export async function login(
  username: string,
  password: string
): Promise<{access_token?:string;token_type?:string;mfa_required?:boolean;mfa_challenge?:string}> {
  const form = new URLSearchParams();

  form.set("username", username);
  form.set("password", password);

  const res = await request("/login", {
    method: "POST",
    body: form,
  });

  const data = await res.json();

  if (data?.error) {
    throw new ApiError(data.error, 401);
  }

  if (data?.mfa_required && data?.mfa_challenge) {
    return data;
  }

  if (!data?.access_token) {
    throw new ApiError(
      "Login succeeded but no access token was returned.",
      500
    );
  }

  setToken(data.access_token);

  return data;
}

export async function completeMfaLogin(
  challengeToken: string,
  code: string,
): Promise<{access_token:string;token_type:string}> {
  const response = await request("/account/mfa/login", {
    method: "POST",
    body: JSON.stringify({ challenge_token: challengeToken, code }),
  });
  const data = await response.json();
  if (!data?.access_token) {
    throw new ApiError("MFA verification did not return an access token.", 500);
  }
  setToken(data.access_token);
  return data;
}

export async function getSocialProviders(): Promise<Record<"google" | "github", boolean>> {
  return (await request("/account/oauth/providers")).json();
}

export async function getSocialAuthorizationUrl(provider: "google" | "github"): Promise<string> {
  const data = await (await request(`/account/oauth/${provider}/start?return_to=%2F`, {credentials:"include"})).json();
  return data.authorization_url;
}

export interface SocialIdentity { id:string; provider:"google"|"github"; email:string; created_at:string }
export async function listSocialIdentities():Promise<SocialIdentity[]> {
  return (await request("/account/oauth/identities")).json();
}
export async function getSocialLinkAuthorizationUrl(provider:"google"|"github"):Promise<string> {
  const data = await (await request(`/account/oauth/${provider}/link-start`, {credentials:"include"})).json();
  return data.authorization_url;
}
export async function unlinkSocialIdentity(id:string,currentPassword:string):Promise<void> {
  await request(`/account/oauth/identities/${encodeURIComponent(id)}/unlink`, {method:"POST",body:JSON.stringify({current_password:currentPassword})});
}

export async function exchangeSocialTicket(ticket: string): Promise<{access_token?:string;mfa_required?:boolean;mfa_challenge?:string}> {
  const data = await (await request("/account/oauth/exchange", {method:"POST", body:JSON.stringify({ticket})})).json();
  if (data.access_token) setToken(data.access_token);
  return data;
}

export async function verifyEmail(token:string):Promise<{message:string}> {
  return (await request("/account/verify-email", {
    method: "POST",
    body: JSON.stringify({ token }),
  })).json();
}

export async function resendVerification(username:string):Promise<{message:string;verification_token?:string}> {
  return (await request("/account/resend-verification", {
    method: "POST",
    body: JSON.stringify({ username }),
  })).json();
}

// -----------------------------------------------------------------------------
// Chats
// -----------------------------------------------------------------------------

export async function listChats(): Promise<ChatSummary[]> {
  const res = await request("/chats");
  const data = await res.json();

  return Array.isArray(data) ? data : [];
}

export async function searchChats(
  q: string
): Promise<ChatSummary[]> {
  const res = await request(
    `/search-chats?q=${encodeURIComponent(q)}`
  );

  const data = await res.json();

  return Array.isArray(data) ? data : [];
}

export async function createChat(
  title: string
): Promise<{ chat_id: number; title: string }> {
  const res = await request("/create_chat", {
    method: "POST",
    body: JSON.stringify({
      title,
    }),
  });

  return res.json();
}

export async function renameChat(
  chat_id: number,
  title: string
): Promise<any> {
  const res = await request("/rename-chat", {
    method: "PUT",
    body: JSON.stringify({
      chat_id,
      title,
    }),
  });

  return res.json();
}

export async function deleteChat(
  chat_id: number
): Promise<any> {
  const res = await request(`/chat/${chat_id}`, {
    method: "DELETE",
  });

  return res.json();
}

export async function getChatMessages(
  chat_id: number
): Promise<Message[]> {
  const res = await request(`/chat/${chat_id}`);

  const rows = await res.json();

  if (!Array.isArray(rows)) {
    return [];
  }

  return rows.map((row: any) => ({
    id: row.id,
    role: row.role,
    message: row.message,
    routing: row.routing ?? null,
    workflow_run: isWorkflowRun(row.workflow_run) ? row.workflow_run : null,
    sources: parseChatSources(row.sources),
    created_at: row.created_at,
  }));
}

// -----------------------------------------------------------------------------
// Streaming chat
// -----------------------------------------------------------------------------

export async function streamChat(
  chat_id: number,
  message: string,
  onChunk: (delta: string) => void,
  onRoute?: (route: RouteInfo) => void,
  incognito = false,
  options: {
    provider?: string;
    model?: string;
    signal?: AbortSignal;
    mode?: "chat" | "work";
    web_enabled?: boolean;
    finance_symbol?: string;
    news_story_id?: string;
    actions?: string[];
    onWorkflow?: (run: WorkflowRun) => void;
    onSources?: (sources: ChatSource[]) => void;
  } = {}
): Promise<string> {
  const token = getToken();

  const headers: HeadersInit = {
    "Content-Type": "application/json",
  };

  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const res = await fetch(`${BASE}/chat-stream`, {
    method: "POST",
    headers,
    body: JSON.stringify({
      chat_id,
      message,
      incognito,
      provider: options.provider,
      model: options.model,
      mode: options.mode ?? "chat",
      web_enabled: options.web_enabled ?? false,
      finance_symbol: options.finance_symbol,
      news_story_id: options.news_story_id,
      actions: options.actions ?? [],
    }),
    signal: options.signal,
  });

  if (!res.ok) {
    let detail =
      res.statusText ||
      `Request failed with status ${res.status}`;

    try {
      const data = await res.json();

      if (typeof data?.detail === "string") {
        detail = data.detail;
      } else if (typeof data?.error === "string") {
        detail = data.error;
      }
    } catch {
      // Ignore invalid JSON.
    }

    throw new ApiError(detail, res.status);
  }

  if (!res.body) {
    throw new ApiError(
      "The server did not return a response stream.",
      500
    );
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();

  let full = "";
  const consume = createChatProtocol({
    text: (delta) => { full += delta; onChunk(delta); },
    route: onRoute,
    workflow: options.onWorkflow,
    sources: options.onSources,
  });

  let complete = false;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) { complete = true; break; }
      consume(decoder.decode(value, { stream: true }));
    }
    consume(decoder.decode(), true);
    return full;
  } finally {
    if (!complete) {
      try { await reader.cancel(); } catch { /* Preserve the original stream error. */ }
    }
    reader.releaseLock();
  }
}

export async function sendChat(
  chat_id: number,
  message: string
): Promise<ChatResponse> {
  const res = await request("/chat", {
    method: "POST",
    body: JSON.stringify({
      chat_id,
      message,
    }),
  });

  return res.json();
}

// -----------------------------------------------------------------------------
// Agents
// -----------------------------------------------------------------------------

export async function prepareAgent(
  goal: string,
  context: Record<string, unknown> = {}
): Promise<AgentResult> {
  const res = await request("/agents/prepare", {
    method: "POST",
    body: JSON.stringify({
      goal,
      context,
    }),
  });

  return res.json();
}

export async function runAgent(
  goal: string,
  context: Record<string, unknown> = {}
): Promise<AgentResult> {
  const res = await request("/agents/run", {
    method: "POST",
    body: JSON.stringify({
      goal,
      context,
    }),
  });

  return res.json();
}

export interface AgentDefinition {
  id:string; name:string; description:string; instructions:string; model_mode:"auto"|"fast"|"reasoning";
  tools:string[]; knowledge_document_ids:string[]; project_id?:string|null; approval_required:boolean; enabled:boolean;
  created_at?:string; updated_at?:string;
}
export async function listAgentDefinitions():Promise<AgentDefinition[]> { return ((await (await request("/agents/definitions")).json()) as {agents:AgentDefinition[]}).agents; }
export async function createAgentDefinition(body:Omit<AgentDefinition,"id"|"created_at"|"updated_at">):Promise<AgentDefinition> { return (await request("/agents/definitions",{method:"POST",body:JSON.stringify(body)})).json(); }
export async function updateAgentDefinition(id:string,body:Partial<AgentDefinition>):Promise<AgentDefinition> { return (await request(`/agents/definitions/${encodeURIComponent(id)}`,{method:"PATCH",body:JSON.stringify(body)})).json(); }
export async function deleteAgentDefinition(id:string):Promise<void> { await request(`/agents/definitions/${encodeURIComponent(id)}`,{method:"DELETE"}); }
export async function runAgentDefinition(id:string,goal:string,context:Record<string,unknown>={}):Promise<AgentTask> { return (await request(`/agents/definitions/${encodeURIComponent(id)}/runs`,{method:"POST",body:JSON.stringify({goal,context})})).json(); }
export async function listAgentDefinitionRuns(id:string, options:{limit?:number;offset?:number}={}):Promise<AgentTask[]> {
  const query = new URLSearchParams();
  if (options.limit !== undefined) query.set("limit", String(options.limit));
  if (options.offset !== undefined) query.set("offset", String(options.offset));
  const suffix = query.size ? `?${query}` : "";
  return ((await (await request(`/agents/definitions/${encodeURIComponent(id)}/runs${suffix}`)).json()) as {runs:AgentTask[]}).runs;
}

// -----------------------------------------------------------------------------
// Intelligence
// -----------------------------------------------------------------------------

export async function runIntelligence(
  goal: string,
  context: Record<string, unknown> = {}
): Promise<IntelligenceResult> {
  const res = await request("/intelligence/run", {
    method: "POST",
    body: JSON.stringify({
      goal,
      context,
    }),
  });

  return res.json();
}

// -----------------------------------------------------------------------------
// Research
// -----------------------------------------------------------------------------

export async function planResearch(
  query: string,
  mode: ResearchMode = "deep"
): Promise<ResearchPlan> {
  const res = await request("/research/plan", {
    method: "POST",
    body: JSON.stringify({
        query,
        mode,
    }),
  });

  return res.json();
}

export async function runResearch(
  query: string,
  mode: ResearchMode = "deep",
  projectId?: string,
  searchQueries?: string[]
): Promise<ResearchRun> {
  const res = await request("/research/runs", {
    method: "POST",
    body: JSON.stringify({ query, mode, project_id: projectId, search_queries: searchQueries }),
  });

  return res.json();
}

export async function listResearchRuns(): Promise<ResearchRun[]> {
  return ((await (await request("/research/runs")).json()) as { runs: ResearchRun[] }).runs;
}

export async function getResearchRun(id: string): Promise<ResearchRun> {
  return (await request(`/research/runs/${encodeURIComponent(id)}`)).json();
}

export async function reviseResearchPlan(id: string, searchQueries: string[], expectedVersion: number): Promise<ResearchRun> {
  return (await request(`/research/runs/${encodeURIComponent(id)}/plan`, {
    method: "PUT", body: JSON.stringify({search_queries: searchQueries, expected_version: expectedVersion}),
  })).json();
}

export async function deleteResearchRun(id: string): Promise<void> {
  await request(`/research/runs/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export async function downloadResearchReport(id: string): Promise<void> {
  const response = await request(`/research/runs/${encodeURIComponent(id)}/report.md`);
  const url = URL.createObjectURL(await response.blob());
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `falcon-research-${id}.md`;
  anchor.click();
  URL.revokeObjectURL(url);
}

// -----------------------------------------------------------------------------
// Business
// -----------------------------------------------------------------------------

export async function analyzeBusiness(
  problem: string
): Promise<BusinessAnalysis> {
  const res = await request("/analyze", {
    method: "POST",
    body: JSON.stringify({
      problem,
    }),
  });

  return res.json();
}

// -----------------------------------------------------------------------------
// Memory
// -----------------------------------------------------------------------------

export async function saveMemory(
  key: string,
  value: string
): Promise<{ message: string }> {
  const res = await request("/memory", {
    method: "POST",
    body: JSON.stringify({
      key,
      value,
    }),
  });

  return res.json();
}

export async function getMemories(): Promise<Memory[]> {
  const res = await request("/memories");

  const data = await res.json();

  return Array.isArray(data) ? data : [];
}

// -----------------------------------------------------------------------------
// Multimodal
// -----------------------------------------------------------------------------

export async function transcribeAudio(file: File): Promise<{ text: string }> {
  const form = new FormData();
  form.append("file", file);
  const res = await request("/multimodal/transcribe", { method: "POST", body: form });
  return res.json();
}

export async function synthesizeSpeech(text: string, voice = "alloy"): Promise<Blob> {
  const res = await request("/multimodal/speak", { method: "POST", body: JSON.stringify({ text, voice }) });
  return res.blob();
}

// -----------------------------------------------------------------------------
// Plugins
// -----------------------------------------------------------------------------

export async function getPlugins(): Promise<{
  plugins: PluginInfo[];
}> {
  const res = await request("/plugins");

  const data = await res.json();

  if (Array.isArray(data)) {
    return {
      plugins: data,
    };
  }

  return {
    plugins: Array.isArray(data?.plugins)
      ? data.plugins
      : [],
  };
}

export async function installPlugin(id: string): Promise<PluginInfo> {
  const response = await request(`/plugins/${encodeURIComponent(id)}/installation`, { method: "PUT" });
  return ((await response.json()) as { plugin: PluginInfo }).plugin;
}

export async function uninstallPlugin(id: string): Promise<void> {
  await request(`/plugins/${encodeURIComponent(id)}/installation`, { method: "DELETE" });
}

export async function invokePlugin(id: string, text: string): Promise<{ output: { links: string[]; count: number } }> {
  const response = await request(`/plugins/${encodeURIComponent(id)}/invoke`, {
    method: "POST", body: JSON.stringify({ text }),
  });
  return response.json();
}

// -----------------------------------------------------------------------------
// Documents
// -----------------------------------------------------------------------------

export async function uploadDocument(
  file: File
): Promise<UploadResult> {
  const token = getToken();

  const form = new FormData();
  form.append("file", file);

  const headers: HeadersInit = {};

  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const res = await fetch(`${BASE}/upload`, {
    method: "POST",
    headers,
    body: form,
  });

  if (!res.ok) {
    let detail =
      res.statusText ||
      `Upload failed with status ${res.status}`;

    try {
      const data = await res.json();

      if (typeof data?.detail === "string") {
        detail = data.detail;
      } else if (typeof data?.error === "string") {
        detail = data.error;
      }
    } catch {
      // Ignore invalid JSON.
    }

    throw new ApiError(detail, res.status);
  }

  return res.json();
}

// -----------------------------------------------------------------------------
// Profile / system / commercial / document management
// -----------------------------------------------------------------------------

export interface Profile {
  message: string;
}

export interface DocumentFile {
  id: string;
  project_id?: string | null;
  folder: string;
  filename: string;
  content_type?: string | null;
  extension: string;
  size_bytes: number;
  status: string;
  error?: string | null;
  extracted_characters: number;
  page_count?: number | null;
  metadata: Record<string, unknown>;
  index_revision: number;
  indexed_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface Organization {
  id: string;
  name: string;
  owner_username: string;
  plan: string;
  members: Array<{ username: string; role: string }>;
}

export interface UsageInfo {
  organization_id: string;
  plan: string;
  used: number;
  limit: number;
  remaining: number;
}

export interface SubscriptionInfo {
  organization_id: string;
  plan: string;
  status: string;
  provider_customer_id?: string | null;
}

export interface ApiKeyInfo {
  id: string;
  name: string;
  prefix: string;
  revoked: boolean;
  created_at?: string;
}

export interface CreatedApiKey extends ApiKeyInfo {
  api_key: string;
  warning: string;
}

export interface PlanInfo {
  [key: string]: unknown;
}

export interface SystemHealth {
  status: string;
  service?: string;
  environment?: string;
}

export interface Readiness {
  status: string;
  database: string;
  providers: unknown;
  provider_configured: boolean;
}

export interface SecurityPolicy {
  approval_required_for: string[];
  max_file_bytes: number;
}

export async function getProfile(): Promise<Profile> {
  const res = await request("/profile");
  return res.json();
}

export async function getSystemHealth(): Promise<SystemHealth> {
  const res = await request("/system/health");
  return res.json();
}

export async function getAdminOverview(): Promise<Record<string, number>> {
  const res = await request("/admin/overview");
  return res.json();
}

export async function getSystemReadiness(): Promise<Readiness> {
  const res = await request("/system/ready");
  return res.json();
}

export async function getProviders(): Promise<unknown> {
  const res = await request("/system/providers");
  return res.json();
}

export async function getCapabilityProviders(): Promise<unknown> {
  const res = await request("/capabilities/providers");
  return res.json();
}

export async function getSecurityPolicy(): Promise<SecurityPolicy> {
  const res = await request("/security/policy");
  return res.json();
}

export async function getEvaluationMetrics(): Promise<unknown> {
  const res = await request("/evaluation/metrics");
  return res.json();
}

export async function listPlans(): Promise<{
  plans: Record<string, PlanInfo>;
}> {
  const res = await request("/commercial/plans");
  return res.json();
}

export async function getOrganization(): Promise<Organization> {
  const res = await request("/commercial/organization");
  return res.json();
}

export async function createOrganization(
  name: string
): Promise<Organization> {
  const res = await request("/commercial/organization", {
    method: "POST",
    body: JSON.stringify({
      name,
    }),
  });

  return res.json();
}

export async function addOrganizationMember(
  organization_id: string,
  username: string,
  role: "admin" | "developer" | "analyst" | "user"
): Promise<{
  organization_id: string;
  username: string;
  role: string;
}> {
  const res = await request(
    `/commercial/organization/${organization_id}/members`,
    {
      method: "POST",
      body: JSON.stringify({
        username,
        role,
      }),
    }
  );

  return res.json();
}

export async function getUsage(): Promise<UsageInfo> {
  const res = await request("/commercial/usage");
  return res.json();
}

export async function getSubscription(): Promise<SubscriptionInfo> {
  const res = await request("/commercial/subscription");
  return res.json();
}

export async function getBillingStatus(): Promise<{ provider_configured: boolean; customer_configured: boolean }> {
  const res = await request("/billing/status");
  return res.json();
}

export async function createBillingCheckout(plan: string): Promise<{ checkout_url: string }> {
  const res = await request(`/billing/checkout?plan=${encodeURIComponent(plan)}`, { method: "POST" });
  return res.json();
}

export async function createBillingPortal(): Promise<{ portal_url: string }> {
  const res = await request("/billing/portal", { method: "POST" });
  return res.json();
}

export async function createApiKey(
  name: string
): Promise<CreatedApiKey> {
  const res = await request("/commercial/api-keys", {
    method: "POST",
    body: JSON.stringify({
      name,
    }),
  });

  return res.json();
}

export async function listApiKeys(): Promise<ApiKeyInfo[]> {
  const res = await request("/commercial/api-keys");

  const data = await res.json();

  return Array.isArray(data) ? data : [];
}

export async function revokeApiKey(
  id: string
): Promise<{ message: string }> {
  const res = await request(
    `/commercial/api-keys/${encodeURIComponent(id)}`,
    {
      method: "DELETE",
    }
  );

  return res.json();
}

export async function listDocuments(): Promise<DocumentFile[]> {
  const res = await request("/files");

  const data = await res.json();

  return Array.isArray(data) ? data : [];
}

export async function getDocument(
  id: string
): Promise<DocumentFile> {
  const res = await request(
    `/files/${encodeURIComponent(id)}`
  );

  return res.json();
}

export async function deleteDocument(
  id: string
): Promise<{ message: string }> {
  const res = await request(
    `/files/${encodeURIComponent(id)}`,
    {
      method: "DELETE",
    }
  );

  return res.json();
}

export async function updateDocumentScope(
  id: string,
  scope: { project_id: string | null; folder: string }
): Promise<DocumentFile> {
  return (await request(`/files/${encodeURIComponent(id)}/scope`, {
    method: "PATCH",
    body: JSON.stringify(scope),
  })).json();
}

export async function reindexDocument(id: string): Promise<DocumentFile> {
  return (await request(`/files/${encodeURIComponent(id)}/reindex`, { method: "POST" })).json();
}

export interface KnowledgeSearchResult {
  query: string;
  scope_count: number;
  results: Array<{
    text: string;
    score: number;
    citation: { document_id:string; filename:string; page?:number|null; section?:string|null; chunk?:number|null; index_revision:number };
  }>;
}

export async function searchKnowledge(
  query: string,
  scope: { project_id?: string | null; folder?: string; document_ids?: string[] } = {}
): Promise<KnowledgeSearchResult> {
  return (await request("/knowledge/search", {
    method: "POST",
    body: JSON.stringify({ query, ...scope }),
  })).json();
}

export async function attachDocumentToChat(
  chatId: number,
  documentId: string
): Promise<{
  chat_id: number;
  document_id: string;
  attached: boolean;
}> {
  const res = await request(
    `/chats/${chatId}/files`,
    {
      method: "POST",
      body: JSON.stringify({
        document_id: documentId,
      }),
    }
  );

  return res.json();
}

export async function getChatDocuments(
  chatId: number
): Promise<DocumentFile[]> {
  const res = await request(
    `/chats/${chatId}/files`
  );

  const data = await res.json();

  return Array.isArray(data) ? data : [];
}

export async function uploadDocumentFile(
  file: File
): Promise<DocumentFile> {
  const token = getToken();

  const form = new FormData();
  form.append("file", file);

  const headers: HeadersInit = {};

  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const res = await fetch(`${BASE}/files`, {
    method: "POST",
    headers,
    body: form,
  });

  if (!res.ok) {
    let detail =
      res.statusText ||
      `Upload failed with status ${res.status}`;

    try {
      const data = await res.json();

      if (typeof data?.detail === "string") {
        detail = data.detail;
      }
    } catch {
      // Ignore invalid JSON.
    }

    throw new ApiError(detail, res.status);
  }

  return res.json();
}
// -----------------------------------------------------------------------------
// Projects, durable tasks, account security and admin
// -----------------------------------------------------------------------------
export interface Project { id:string; name:string; description:string; instructions:string; context:Record<string,unknown>; created_at?:string; updated_at?:string }
export interface CodeWorkspaceInfo { project_id:string; revision:number; storage:string; file_count:number; size_bytes:number; capabilities:Record<string, boolean | string>; limits:Record<string, number> }
export interface CodeTreeEntry { path:string; type:"file"|"directory"; size_bytes:number; sha256:string|null }
export interface CodeFile { project_id:string; revision:number; path:string; content:string; sha256:string; size_bytes:number }
export interface CodeSearchMatch { path:string; line:number; text:string }
export interface CodeProposalChange { operation:"create"|"edit"|"delete"|"rename"; path:string; new_path?:string|null; diff?:string; added_lines?:number; removed_lines?:number }
export interface CodeProposal { id:string; project_id:string; title:string; status:"pending"|"accepted"|"rejected"; base_revision:number; revision:number; applied_revision?:number|null; stale:boolean; change_count:number; created_at:string; decided_at?:string|null; changes?:CodeProposalChange[] }
export interface CodeCommandResult { status:"completed"|"timeout"; exit_code:number|null; stdout:string; stderr:string; stdout_truncated:boolean; stderr_truncated:boolean; executable:string; command_sha256:string }
export async function getCodeWorkspace(projectId:string):Promise<CodeWorkspaceInfo> { return (await (await request(`/code/projects/${encodeURIComponent(projectId)}/workspace`)).json()) as CodeWorkspaceInfo; }
export async function getCodeTree(projectId:string):Promise<{project_id:string;revision:number;entries:CodeTreeEntry[];truncated:boolean}> { return (await (await request(`/code/projects/${encodeURIComponent(projectId)}/tree`)).json()); }
export async function getCodeFile(projectId:string,path:string):Promise<CodeFile> { return (await (await request(`/code/projects/${encodeURIComponent(projectId)}/file?path=${encodeURIComponent(path)}`)).json()) as CodeFile; }
export async function searchCode(projectId:string,q:string):Promise<{project_id:string;revision:number;matches:CodeSearchMatch[];truncated:boolean}> { return (await (await request(`/code/projects/${encodeURIComponent(projectId)}/search?q=${encodeURIComponent(q)}`)).json()); }
export async function listCodeProposals(projectId:string):Promise<CodeProposal[]> { return (await (await request(`/code/projects/${encodeURIComponent(projectId)}/proposals`)).json()) as CodeProposal[]; }
export async function getCodeProposal(projectId:string,proposalId:string):Promise<CodeProposal> { return (await (await request(`/code/projects/${encodeURIComponent(projectId)}/proposals/${encodeURIComponent(proposalId)}`)).json()) as CodeProposal; }
export async function createCodeProposal(projectId:string,title:string,baseRevision:number,changes:Array<{operation:string;path:string;content?:string;new_path?:string}>):Promise<CodeProposal> { const r=await request(`/code/projects/${encodeURIComponent(projectId)}/proposals`,{method:"POST",body:JSON.stringify({title,base_revision:baseRevision,changes})}); return r.json(); }
export async function decideCodeProposal(projectId:string,proposalId:string,accept:boolean,expectedRevision?:number):Promise<CodeProposal> { const suffix=accept?"accept":"reject"; const r=await request(`/code/projects/${encodeURIComponent(projectId)}/proposals/${encodeURIComponent(proposalId)}/${suffix}`,{method:"POST",body:JSON.stringify(accept?{expected_revision:expectedRevision}: {})}); return r.json(); }
export async function executeCodeCommand(projectId:string,argv:string[],timeoutSeconds=30):Promise<CodeCommandResult> { const r=await request(`/code/projects/${encodeURIComponent(projectId)}/execute`,{method:"POST",body:JSON.stringify({argv,timeout_seconds:timeoutSeconds,confirmed:true})}); return r.json(); }
export async function importGitHubCode(projectId:string,repository:string,ref:string):Promise<CodeProposal> { const r=await request(`/code/projects/${encodeURIComponent(projectId)}/import/github`,{method:"POST",body:JSON.stringify({repository,ref})}); return r.json() as Promise<CodeProposal>; }
export interface WorkForm { index:number; method:"get"|"post"; action:string; fields:Array<{name:string;type:string;required:boolean}> }
export interface WorkElement { ref:string; tag:string; role:string; name:string; type:string; disabled:boolean; visible:boolean }
export interface WorkPage { url:string; title:string; text:string; forms?:WorkForm[]; status_code?:number; truncated?:boolean; accessibility?:string; elements?:WorkElement[]; screenshot_available?:boolean }
export interface WorkAction { id:string; action_type:string; status:string; target_url:string; payload:Record<string,unknown>; payload_error?:string|null; approval_expires_at?:string|null; result?:Record<string,unknown>|null; error?:string|null; created_at?:string; completed_at?:string|null }
export interface WorkSession { id:string; project_id?:string|null; current_url:string; title:string; text_excerpt:string; runtime_mode?:"public_http"|"interactive"; screenshot_available?:boolean; created_at?:string; updated_at?:string; actions?:WorkAction[]; page?:WorkPage }
export interface WorkJobStep { id:string; position:number; title:string; kind:string; capability?:string|null; risk_level:number; approval_required:boolean; status:string; depends_on:string[]; success_criteria:string[]; input?:Record<string,unknown>; result?:unknown; verification?:Record<string,unknown>|null; error?:string|null; attempts:number; max_attempts:number }
export interface WorkApproval { id:string; step_id:string; scope_hash:string; risk_level:number; status:string; requested_at?:string; decided_at?:string|null; expires_at?:string|null; requires_second_confirmation?:boolean }
export interface WorkJobEvent { id:number; type:string; message:string; payload?:Record<string,unknown>; created_at?:string }
export interface WorkArtifact { id:string; title:string; kind:string; url:string; size?:number; version?:number }
export interface WorkCriterionRun { criterion_id:string; status:"passed"|"failed"; command:string[]; exit_code:number|null; stdout_ref:string; stderr_ref:string; duration_seconds:number; evidence:Record<string,unknown>; timestamp:string; independent_final:boolean }
export interface WorkCriterion { id:string; type:"test_suite"; command:string[]; expected:string; status:string; runs:WorkCriterionRun[] }
export interface WorkJob { id:string; project_id:string; goal:string; title?:string; kind?:"general"|"coding_v1"; status:string; lifecycle?:string; lifecycle_states?:string[]; pause_requested?:boolean; worker_active?:boolean; execution_service?:{status:"available"|"missing"|"stale"|"error"|"unknown";observed_at?:string|null}; current_step_id?:string|null; plan:Record<string,unknown>; permissions?:Record<string,unknown>; budget?:Record<string,number>; consumed?:Record<string,unknown>; criterion?:WorkCriterion|null; repair_cycles?:number; proof_available?:boolean; tools_used:string[]; artifacts:WorkArtifact[]; result?:unknown; verification?:Record<string,unknown>|null; error?:string|null; version:number; created_at?:string; updated_at?:string; started_at?:string|null; completed_at?:string|null; steps?:WorkJobStep[]; approvals?:WorkApproval[]; events?:WorkJobEvent[]; checkpoints?:number }
export interface WorkMissionCriterion { type:"manual"|"run_verified"|"deliverable_kind"; description:string; kind?:string; status?:"pending"|"met"|"unmet"|"needs_review"; evidence?:Record<string,unknown>|null }
export interface WorkMission { id:string; project_id:string; title:string; objective:string; success_criteria:WorkMissionCriterion[]; status:"active"|"paused"|"cancelled"; schedule_cron?:string|null; next_run_at?:string|null; last_run_at?:string|null; max_scheduled_runs?:number|null; event_subscription?:{type:"run_verified";source_job_id:string;max_runs:1}|null; webhook_enabled:boolean; max_webhook_runs?:number|null; created_at:string; updated_at:string; runs:{trigger_key:string;job:WorkJob;evaluation:{status:string;criteria:WorkMissionCriterion[];job_id:string}}[] }
export interface WorkJob { retry_after?: string | null }
export interface WorkMission { run_once_at?: string | null; schedule_error?: {code:"dispatch_failed"; trigger_key:string; due_at:string; observed_at:string; attempts?:number; attempt_limit?:number; exhausted?:boolean; retry_after?:string|null} | null; finance_condition?: { alert_id: string; after_event_id: number; max_runs: number } | null }
export interface WorkMission { budget?: Record<string, number>; deadline_at?:string|null; deadline_elapsed?:boolean }
export async function configureWorkMissionFinanceCondition(id:string,alertId:string|null,maxRuns:number):Promise<WorkMission> { return (await request(`/work/missions/${encodeURIComponent(id)}/finance-condition`,{method:"PUT",body:JSON.stringify({alert_id:alertId,max_runs:maxRuns})})).json(); }
export async function configureWorkMissionRunEvent(id:string,sourceJobId:string|null):Promise<WorkMission> { return (await request(`/work/missions/${encodeURIComponent(id)}/run-event`,{method:"PUT",body:JSON.stringify({source_job_id:sourceJobId})})).json(); }
export async function listWorkMissions(projectId?:string):Promise<WorkMission[]> { const suffix=projectId?`?project_id=${encodeURIComponent(projectId)}`:""; return ((await (await request(`/work/missions${suffix}`)).json()) as {missions:WorkMission[]}).missions; }
export interface WorkMissionPage { missions: WorkMission[]; offset: number; limit: number; has_more: boolean }
export interface WorkMissionRunPage { runs: WorkMission["runs"]; offset: number; limit: number; has_more: boolean }
export interface WorkMission { run_count?:number; outstanding_run_count?:number; runs_has_more?:boolean }
export interface WorkJob { mission_id?:string|null }
export interface FalconNotification { id:string; kind:"mission_deadline"|"mission_dispatch_exhausted"|"work_completed"|"decision_requested"; mission_id:string|null; work_job_id?:string|null; title:string; message:string; created_at:string; read_at:string|null }
export interface FalconNotificationPage { notifications:FalconNotification[]; offset:number; limit:number; has_more:boolean; unread_count:number; work_enabled:boolean }
export async function listNotifications(offset=0,limit=25):Promise<FalconNotificationPage> { return (await request(`/notifications?offset=${offset}&limit=${limit}`)).json(); }
export async function setWorkNotifications(enabled:boolean):Promise<{work_enabled:boolean}> { return (await request("/notifications/preferences",{method:"PUT",body:JSON.stringify({work_enabled:enabled})})).json(); }

export interface UserPreferences {
  custom_instructions: string;
  updated_at?: string | null;
}

export async function getPreferences(): Promise<UserPreferences> {
  return (await request("/preferences")).json();
}

export async function setPreferences(custom_instructions: string): Promise<UserPreferences> {
  return (await request("/preferences", {
    method: "PUT",
    body: JSON.stringify({ custom_instructions }),
  })).json();
}
export async function markNotificationRead(id:string):Promise<FalconNotification> { return (await request(`/notifications/${encodeURIComponent(id)}/read`,{method:"POST"})).json(); }

export interface WorkOverviewPreview<T> {items:T[]; total:number; has_more:boolean}
export interface WorkOverviewRun {id:string; project_id:string; title:string; status:string; updated_at:string; completed_at?:string|null}
export interface WorkOverviewMission {id:string; project_id:string; title:string; status:string; next_run_at:string|null; schedule_cron:string|null; run_once_at:string|null; deadline_at:string|null}
export interface WorkOverview {
  as_of:string; project_id:string|null; run_status_counts:Record<string,number>; mission_status_counts:Record<string,number>;
  attention_runs:WorkOverviewPreview<WorkOverviewRun>&{offset:number;limit:number}; active_missions:WorkOverviewPreview<WorkOverviewMission>; upcoming_missions:WorkOverviewPreview<WorkOverviewMission>;
  recent_proof:{items:WorkOverviewRun[]; inspected:number; withheld:number; has_more:boolean};
  recent_deliverables:WorkOverviewPreview<{id:string; project_id:string|null; title:string; kind:string; version:number; updated_at:string}>;
  connections:WorkOverviewPreview<{connector_id:string; status:string; updated_at:string}>;
}
export async function getWorkOverview(projectId?:string,attentionOffset=0):Promise<WorkOverview> { return (await request(`/work/overview?attention_offset=${attentionOffset}${projectId?`&project_id=${encodeURIComponent(projectId)}`:""}`)).json(); }
export async function listWorkMissionRunPage(id:string,offset=0,limit=25):Promise<WorkMissionRunPage> { return (await request(`/work/missions/${encodeURIComponent(id)}/runs?offset=${offset}&limit=${limit}`)).json(); }
export async function listWorkMissionPage(offset=0,limit=25):Promise<WorkMissionPage> { return (await request(`/work/missions?offset=${offset}&limit=${limit}`)).json(); }
export async function configureWorkMissionSchedule(mission:WorkMission,schedule:string|null,maxRuns:number|null,runOnceAt?:string|null,deadlineAt?:string|null):Promise<WorkMission> { return (await request(`/work/missions/${encodeURIComponent(mission.id)}/schedule`,{method:"PUT",body:JSON.stringify({schedule_cron:schedule,max_scheduled_runs:maxRuns,expected_updated_at:mission.updated_at,...(runOnceAt!==undefined?{run_once_at:runOnceAt}:{}),...(deadlineAt!==undefined?{deadline_at:deadlineAt}:{})})})).json(); }
export type WorkMissionDeliverableKind = "document"|"report"|"memo"|"spreadsheet"|"presentation"|"pdf"|"website"|"code";
export type WorkMissionCriterionInput = string|{type:"run_verified"}|{type:"deliverable_kind";kind:WorkMissionDeliverableKind};
export async function createWorkMission(projectId:string,title:string,objective:string,successCriteria:WorkMissionCriterionInput[],scheduleCron?:string,maxScheduledRuns?:number,runOnceAt?:string,budget?:WorkBudgetOverrides,deadlineAt?:string):Promise<WorkMission> { return (await request("/work/missions",{method:"POST",body:JSON.stringify({project_id:projectId,title,objective,success_criteria:successCriteria,schedule_cron:scheduleCron||null,max_scheduled_runs:scheduleCron?maxScheduledRuns:null,...(runOnceAt?{run_once_at:runOnceAt}:{}),...(budget?{budget}:{}),...(deadlineAt?{deadline_at:deadlineAt}:{})})})).json(); }
export async function changeWorkMissionState(id:string,status:"active"|"paused"|"cancelled"):Promise<WorkMission> { return (await request(`/work/missions/${encodeURIComponent(id)}/state`,{method:"POST",body:JSON.stringify({status})})).json(); }
export async function triggerWorkMission(id:string,triggerKey:string):Promise<WorkJob> { return (await request(`/work/missions/${encodeURIComponent(id)}/runs`,{method:"POST",body:JSON.stringify({trigger_key:triggerKey})})).json(); }
export async function configureWorkMissionWebhook(id:string,maxRuns:number):Promise<{token:string;warning:string}> { return (await request(`/work/missions/${encodeURIComponent(id)}/webhook`,{method:"POST",body:JSON.stringify({max_runs:maxRuns})})).json(); }
export async function revokeWorkMissionWebhook(id:string):Promise<void> { await request(`/work/missions/${encodeURIComponent(id)}/webhook`,{method:"DELETE"}); }
export function workMissionWebhookUrl(id:string):string { return new URL(`${BASE}/work/mission-hooks/${encodeURIComponent(id)}`, window.location.origin).toString(); }
export async function listWorkJobs(projectId?:string):Promise<WorkJob[]> { const suffix=projectId?`?project_id=${encodeURIComponent(projectId)}`:""; return ((await (await request(`/work/jobs${suffix}`)).json()) as {jobs:WorkJob[]}).jobs; }
export interface WorkDecisionEntry { job_id:string; project_id:string; job_title:string; step_title:string; capability:string; decision:WorkApproval }
export interface WorkDecisionPage { decisions:WorkDecisionEntry[]; offset:number; limit:number; has_more:boolean }
export async function listWorkDecisions(offset=0,limit=25):Promise<WorkDecisionPage> { return (await request(`/work/decisions?offset=${offset}&limit=${limit}`)).json(); }
export interface WorkProofEntry { job_id:string; project_id:string; title:string; kind:string; completed_at:string|null }
export interface WorkProofPage { proof:WorkProofEntry[]; offset:number; limit:number; inspected:number; withheld:number; has_more:boolean }
export async function listWorkProof(offset=0,limit=25):Promise<WorkProofPage> { return (await request(`/work/proof?offset=${offset}&limit=${limit}`)).json(); }
export async function createWorkJob(projectId:string,goal:string,kind:"general"|"coding_v1"="general",permissions:string[]=[],budget?:WorkBudgetOverrides):Promise<WorkJob> { return (await request("/work/jobs",{method:"POST",body:JSON.stringify({project_id:projectId,goal,kind,permissions,...(budget?{budget}:{})})})).json(); }
export async function createConversationWork(chatId:number,projectId:string,goal:string,context:{finance_symbol:string|null;news_story_id:string|null}):Promise<WorkJob> {
  return (await request(`/chat/${chatId}/work`,{method:"POST",body:JSON.stringify({project_id:projectId,goal,...context})})).json();
}
export interface AutomaticWorkDecision { route:"chat"|"work"; reason:string; missing:string[]; requires_approval?:boolean; job:WorkJob|null }
export async function automaticallyRouteConversationWork(chatId:number,goal:string,context:{finance_symbol:string|null;news_story_id:string|null},projectId?:string):Promise<AutomaticWorkDecision> {
  return (await request(`/chat/${chatId}/work/auto`,{method:"POST",body:JSON.stringify({goal,...context,...(projectId?{project_id:projectId}:{})})})).json();
}
export interface ConversationWorkPage { jobs:WorkJob[]; has_more:boolean; next_offset:number|null }
export async function listConversationWork(chatId:number,offset=0):Promise<ConversationWorkPage> {
  return (await request(`/chat/${chatId}/work?limit=5&offset=${offset}`)).json();
}
export async function getWorkJob(id:string):Promise<WorkJob> { return (await request(`/work/jobs/${encodeURIComponent(id)}`)).json(); }
export async function getWorkJobProof(id:string):Promise<Record<string,unknown>> { return (await request(`/work/jobs/${encodeURIComponent(id)}/proof`)).json(); }
export async function runWorkJob(id:string):Promise<WorkJob> { return (await request(`/work/jobs/${encodeURIComponent(id)}/run`,{method:"POST"})).json(); }
export async function resumeWorkJob(id:string):Promise<WorkJob> { return (await request(`/work/jobs/${encodeURIComponent(id)}/resume`,{method:"POST"})).json(); }
export async function pauseWorkJob(id:string):Promise<WorkJob> { return (await request(`/work/jobs/${encodeURIComponent(id)}/pause`,{method:"POST"})).json(); }
export async function cancelWorkJob(id:string):Promise<WorkJob> { return (await request(`/work/jobs/${encodeURIComponent(id)}/cancel`,{method:"POST"})).json(); }
export async function approveWorkJobStep(jobId:string,stepId:string,scopeHash:string,confirmationScopeHash?:string):Promise<WorkApproval> { return (await request(`/work/jobs/${encodeURIComponent(jobId)}/steps/${encodeURIComponent(stepId)}/approve`,{method:"POST",body:JSON.stringify({scope_hash:scopeHash,...(confirmationScopeHash ? {confirmation_scope_hash:confirmationScopeHash} : {})})})).json(); }
export async function refreshWorkDecision(jobId:string,stepId:string,scopeHash:string):Promise<WorkJob> { return (await request(`/work/jobs/${encodeURIComponent(jobId)}/steps/${encodeURIComponent(stepId)}/refresh-decision`,{method:"POST",body:JSON.stringify({scope_hash:scopeHash})})).json(); }
export async function rejectWorkJobStep(jobId:string,stepId:string,scopeHash:string):Promise<WorkApproval> { return (await request(`/work/jobs/${encodeURIComponent(jobId)}/steps/${encodeURIComponent(stepId)}/reject`,{method:"POST",body:JSON.stringify({scope_hash:scopeHash})})).json(); }
export async function listWorkSessions():Promise<WorkSession[]> { return ((await (await request("/work/sessions")).json()) as {sessions:WorkSession[]}).sessions; }
export async function createWorkSession(url:string,projectId?:string,runtimeMode:"public_http"|"interactive"="public_http"):Promise<WorkSession> { return (await request("/work/sessions",{method:"POST",body:JSON.stringify({url,project_id:projectId||null,runtime_mode:runtimeMode})})).json(); }
export async function getWorkSession(id:string):Promise<WorkSession> { return (await request(`/work/sessions/${encodeURIComponent(id)}`)).json(); }
export async function getWorkScreenshot(id:string):Promise<Blob> { return (await request(`/work/sessions/${encodeURIComponent(id)}/screenshot`)).blob(); }
export async function deleteWorkSession(id:string):Promise<void> { await request(`/work/sessions/${encodeURIComponent(id)}`,{method:"DELETE"}); }
export async function createWorkAction(sessionId:string,body:{action_type:"navigate"|"read"|"submit_form"|"observe"|"click"|"type"|"select"|"upload"|"scroll"|"press";url?:string;method?:"get"|"post";fields?:Record<string,string>;ref?:string;value?:string;key?:string;project_file?:string}):Promise<WorkAction & {page?:WorkPage;approval?:Record<string,unknown>}> { return (await request(`/work/sessions/${encodeURIComponent(sessionId)}/actions`,{method:"POST",body:JSON.stringify(body)})).json(); }
export async function approveWorkAction(sessionId:string,actionId:string):Promise<WorkAction & {page?:WorkPage}> { return (await request(`/work/sessions/${encodeURIComponent(sessionId)}/actions/${encodeURIComponent(actionId)}/approve`,{method:"POST"})).json(); }
export async function rejectWorkAction(sessionId:string,actionId:string):Promise<WorkAction> { return (await request(`/work/sessions/${encodeURIComponent(sessionId)}/actions/${encodeURIComponent(actionId)}/reject`,{method:"POST"})).json(); }
export async function retryWorkAction(sessionId:string,actionId:string):Promise<WorkAction & {page?:WorkPage;approval?:Record<string,unknown>}> { return (await request(`/work/sessions/${encodeURIComponent(sessionId)}/actions/${encodeURIComponent(actionId)}/retry`,{method:"POST"})).json(); }
export interface AgentTask { id:string; goal:string; status:string; project_id?:string|null; approval_required:boolean; approved:boolean; work_job_id?:string; proof_available?:boolean; output?:unknown; error?:string|null; created_at?:string; started_at?:string|null; finished_at?:string|null; events?:Array<{type:string;message:string;payload:unknown;created_at?:string}> }
export async function listProjects():Promise<Project[]> { return (await (await request("/projects")).json()) as Project[]; }
export interface CompanyMention { symbol:string; name:string; match_reason:"name"|"cashtag"; identity_provider:string }
export interface NewsStory { id:string; title:string; summary:string; url:string; source:string; feed_url:string; category:string; cluster_key:string; published_at:string|null; first_seen_at:string; last_seen_at:string; saved:boolean; stale:boolean; linked_companies:CompanyMention[] }
export interface NewsSource { name:string; url:string; category:string; last_checked_at:string|null; last_success_at:string|null; last_error_type:string|null }
export interface NewsAlert { id:string; keyword:string; category:string|null; enabled:boolean; last_triggered_at:string|null; created_at:string }
export interface NewsAlertEvent { id:string; alert_id:string; keyword:string; story:NewsStory; created_at:string }
export interface NewsCluster { cluster_key:string; anchor_id:string; sources:string[]; stories:NewsStory[]; timeline:Array<{story_id:string;source:string;published_at:string|null;observed_at:string;title:string;summary:string;url:string}>; note:string }
export interface NewsStoriesPage { stories:NewsStory[]; has_more:boolean; next_offset:number|null }
export interface PlatformSearchItem { id:string; title:string; surface:string; status?:string }
export interface ConversationContext { finance_symbol:string|null; news_story_id:string|null }
export async function getConversationContext(id:number):Promise<ConversationContext> {
  return (await request(`/chat/${id}/context`)).json();
}
export async function setConversationCompany(id:number,symbol:string|null):Promise<{finance_symbol:string|null}> {
  return (await request(`/chat/${id}/context`,{method:"PUT",body:JSON.stringify({finance_symbol:symbol})})).json();
}
export async function setConversationNewsStory(id:number,storyId:string|null):Promise<ConversationContext> {
  return (await request(`/chat/${id}/context`,{method:"PUT",body:JSON.stringify({news_story_id:storyId})})).json();
}
export interface PlatformSearchGroup { type:string; has_more:boolean; items:PlatformSearchItem[] }
export async function searchPlatform(query:string, options:{group?:string;offset?:number}={}):Promise<{groups:PlatformSearchGroup[]}> {
  const params=new URLSearchParams({q:query,limit:"5"});
  if(options.group)params.set("group",options.group);
  if(options.offset!==undefined)params.set("offset",String(options.offset));
  return (await request(`/search?${params}`)).json();
}
export interface NewsStoryBrief { brief:string; artifact_id:string; scope:"publisher_headline_and_excerpt"; limitation:string; citation:{title:string;url:string;publisher:string;published_at:string|null}; provider:string; model:string }
export async function listNewsStories(options:{category?:string;query?:string;savedOnly?:boolean;offset?:number;limit?:number}={}):Promise<NewsStoriesPage> { const params=new URLSearchParams(); if(options.category)params.set("category",options.category); if(options.query)params.set("query",options.query); if(options.savedOnly)params.set("saved_only","true"); if(options.offset)params.set("offset",String(options.offset)); if(options.limit)params.set("limit",String(options.limit)); const suffix=params.size?`?${params}`:""; return (await (await request(`/news/stories${suffix}`)).json()) as NewsStoriesPage; }
export async function briefNewsStory(id:string):Promise<NewsStoryBrief> { return (await request(`/news/stories/${encodeURIComponent(id)}/brief`,{method:"POST"})).json(); }
export async function getFinanceCompanyOverview(symbol:string):Promise<{symbol:string;name:string;citations:Array<{provider:string;title?:string}>}> { return (await request(`/finance/companies/${encodeURIComponent(symbol)}`)).json(); }
export async function getFinanceCompanyNewsStories(symbol:string):Promise<{company:{symbol:string;name:string;identity_provider:string};stories:NewsStory[]}> { return (await request(`/finance/companies/${encodeURIComponent(symbol)}/news-stories`)).json(); }
export async function getNewsSources():Promise<{configured:boolean;sources:NewsSource[]}> { return (await (await request("/news/sources")).json()) as {configured:boolean;sources:NewsSource[]}; }
export async function saveNewsStory(id:string):Promise<NewsStory> { return (await request(`/news/stories/${encodeURIComponent(id)}/save`,{method:"POST"})).json(); }
export async function unsaveNewsStory(id:string):Promise<void> { await request(`/news/stories/${encodeURIComponent(id)}/save`,{method:"DELETE"}); }
export async function investigateNewsStory(id:string,projectId:string):Promise<WorkJob> { return (await request(`/news/stories/${encodeURIComponent(id)}/investigate`,{method:"POST",body:JSON.stringify({project_id:projectId})})).json(); }
export async function listNewsAlerts():Promise<NewsAlert[]> { return ((await (await request("/news/alerts")).json()) as {alerts:NewsAlert[]}).alerts; }
export async function createNewsAlert(keyword:string,category:string|null):Promise<NewsAlert> { return (await request("/news/alerts",{method:"POST",body:JSON.stringify({keyword,category})})).json(); }
export async function setNewsAlertEnabled(id:string,enabled:boolean):Promise<NewsAlert> { return (await request(`/news/alerts/${encodeURIComponent(id)}`,{method:"PATCH",body:JSON.stringify({enabled})})).json(); }
export async function deleteNewsAlert(id:string):Promise<void> { await request(`/news/alerts/${encodeURIComponent(id)}`,{method:"DELETE"}); }
export async function listNewsAlertEvents():Promise<NewsAlertEvent[]> { return ((await (await request("/news/alert-events")).json()) as {events:NewsAlertEvent[]}).events; }
export async function getNewsCluster(storyId:string):Promise<NewsCluster> { return (await request(`/news/clusters/${encodeURIComponent(storyId)}`)).json(); }
export interface MapPlace { id:string; name:string; address:string; longitude:number; latitude:number; feature_type:string; provider:string; temporary:boolean }
export interface MapRoute { distance_m:number; duration_s:number; geometry:{type:"LineString";coordinates:number[][]} }
export async function getMapsStatus():Promise<{provider:string|null;configured:boolean;capabilities:string[]}> { return (await request("/maps/status")).json(); }
export async function searchMapPlaces(query:string):Promise<{query:string;places:MapPlace[];provider:string;retrieved_at:string;temporary:boolean}> { return (await request(`/maps/places?q=${encodeURIComponent(query)}`)).json(); }
export async function planMapRoute(points:Array<{longitude:number;latitude:number}>,mode:"driving"|"walking"|"cycling"):Promise<{routes:MapRoute[];mode:string;provider:string;retrieved_at:string}> { return (await request("/maps/routes",{method:"POST",body:JSON.stringify({points,mode})})).json(); }
export interface MapOptimization { order:number[]; route:MapRoute; mode:string; provider:string; retrieved_at:string; constraint_note:string }
export async function optimizeMapRoute(points:Array<{longitude:number;latitude:number}>,mode:"driving"|"walking"|"cycling"):Promise<MapOptimization> { return (await request("/maps/optimize",{method:"POST",body:JSON.stringify({points,mode})})).json(); }
export interface MapMatrix { durations_s:Array<Array<number|null>>; distances_m:Array<Array<number|null>>; mode:string; provider:string; retrieved_at:string; element_count:number; note:string }
export async function getMapMatrix(points:Array<{longitude:number;latitude:number}>,mode:"driving"|"walking"|"cycling"):Promise<MapMatrix> { return (await request("/maps/matrix",{method:"POST",body:JSON.stringify({points,mode})})).json(); }
export interface MapManualStop { label:string; longitude:number; latitude:number; window_start?:string; window_end?:string; dwell_minutes?:number }
export interface MapTrip { id:string; project_id:string; name:string; mode:"driving"|"walking"|"cycling"; origin:"user_entered"; stops:MapManualStop[]; created_at:string; updated_at:string }
export interface MapScheduleEvaluation {feasible_for_user_windows:boolean;finished_at:string;note:string;stops:Array<{stop_index:number;label:string;arrival_at:string;service_start_at:string;departure_at:string;wait_s:number;window_start:string|null;window_end:string|null;dwell_minutes:number;window_met:boolean;late_s:number;leg_from_previous:{distance_m:number;duration_s:number}|null}>}
export interface MapTripSchedule extends MapScheduleEvaluation {trip_id:string;trip_name:string;mode:string;provider:string;retrieved_at:string;route_distance_m:number;route_duration_s:number}
export interface MapOptimizedTripSchedule {trip_id:string;trip_name:string;mode:string;provider:string;retrieved_at:string;matrix_element_count:number;order:number[];schedule:MapScheduleEvaluation;travel_duration_s:number;travel_distance_m:number;reachable_candidates:number;feasible_candidates:number;selection_rule:string;note:string}
export async function listMapTrips():Promise<MapTrip[]> { return ((await (await request("/maps/trips")).json()) as {trips:MapTrip[]}).trips; }
export async function createMapTrip(body:{project_id:string;name:string;mode:"driving"|"walking"|"cycling";origin:"user_entered";stops:MapManualStop[]}):Promise<MapTrip> { return (await request("/maps/trips",{method:"POST",body:JSON.stringify(body)})).json(); }
export async function deleteMapTrip(id:string):Promise<void> { await request(`/maps/trips/${encodeURIComponent(id)}`,{method:"DELETE"}); }
export async function investigateMapTrip(id:string):Promise<WorkJob> { return (await request(`/maps/trips/${encodeURIComponent(id)}/investigate`,{method:"POST"})).json(); }
export async function scheduleMapTrip(id:string,departureAt:string):Promise<MapTripSchedule> { return (await request(`/maps/trips/${encodeURIComponent(id)}/schedule`,{method:"POST",body:JSON.stringify({departure_at:departureAt})})).json(); }
export async function optimizeMapTripSchedule(id:string,departureAt:string):Promise<MapOptimizedTripSchedule> { return (await request(`/maps/trips/${encodeURIComponent(id)}/optimize-schedule`,{method:"POST",body:JSON.stringify({departure_at:departureAt})})).json(); }
export type MapGeometry = {type:"Point";coordinates:number[]} | {type:"LineString";coordinates:number[][]} | {type:"Polygon";coordinates:number[][][]};
export interface MapFeature {type:"Feature";geometry:MapGeometry;properties:Record<string,string|number|boolean|null>}
export interface MapFeatureCollection {type:"FeatureCollection";features:MapFeature[]}
export interface MapLayer {id:string;project_id:string;name:string;feature_count:number;bbox:number[];created_at:string}
export interface MapLayerDetail extends MapLayer {geojson:MapFeatureCollection}
export async function listMapLayers():Promise<MapLayer[]> { return ((await (await request("/maps/layers")).json()) as {layers:MapLayer[]}).layers; }
export async function createMapLayer(body:{project_id:string;name:string;geojson:unknown}):Promise<MapLayer> { return (await request("/maps/layers",{method:"POST",body:JSON.stringify(body)})).json(); }
export async function getMapLayer(id:string):Promise<MapLayerDetail> { return (await request(`/maps/layers/${encodeURIComponent(id)}`)).json(); }
export async function deleteMapLayer(id:string):Promise<void> { await request(`/maps/layers/${encodeURIComponent(id)}`,{method:"DELETE"}); }
export async function investigateMapLayer(id:string,body:{question:string;longitude?:number;latitude?:number;radius_m?:number}):Promise<WorkJob> { return (await request(`/maps/layers/${encodeURIComponent(id)}/investigate`,{method:"POST",body:JSON.stringify(body)})).json(); }
export interface MapSpatialMatch {feature_index:number;geometry_type:"Point"|"Polygon";match:"within_radius"|"inside_polygon";distance_m:number|null;properties:Record<string,string|number|boolean|null>}
export interface MapSpatialQuery {layer_id:string;layer_name:string;query:{longitude:number;latitude:number;radius_m:number};evaluated_features:number;unsupported_line_features:number;matches:MapSpatialMatch[];source:"user_upload";method:string}
export async function queryMapLayer(id:string,longitude:number,latitude:number,radiusM:number):Promise<MapSpatialQuery> { const params=new URLSearchParams({longitude:String(longitude),latitude:String(latitude),radius_m:String(radiusM)}); return (await request(`/maps/layers/${encodeURIComponent(id)}/query?${params}`)).json(); }
export async function createProject(name:string,description="",instructions="",context:Record<string,unknown>={}):Promise<Project> { const r=await request("/projects",{method:"POST",body:JSON.stringify({name,description,instructions,context})}); return r.json(); }
export async function updateProject(id:string,body:Partial<Project>):Promise<Project> { const r=await request(`/projects/${id}`,{method:"PATCH",body:JSON.stringify({name:body.name,description:body.description,instructions:body.instructions,context:body.context})}); return r.json(); }
export async function deleteProject(id:string):Promise<void> { await request(`/projects/${id}`,{method:"DELETE"}); }
export async function listTasks():Promise<AgentTask[]> { return (await (await request("/tasks")).json()) as AgentTask[]; }
export async function createTask(goal:string,project_id?:string,approval_required=false,input:Record<string,unknown>={}):Promise<AgentTask> { const r=await request("/tasks",{method:"POST",body:JSON.stringify({goal,project_id,approval_required,input})}); return r.json(); }
export async function getTask(id:string):Promise<AgentTask> { const r=await request(`/tasks/${id}`); return r.json(); }
export async function approveTask(id:string):Promise<AgentTask> { const r=await request(`/tasks/${id}/approve`,{method:"POST"}); return r.json(); }
export async function cancelTask(id:string):Promise<AgentTask> { const r=await request(`/tasks/${id}/cancel`,{method:"POST"}); return r.json(); }
export async function getSessions():Promise<any[]> { return (await (await request("/account/sessions")).json()) as any[]; }
export async function revokeSession(id:string):Promise<void> { await request(`/account/sessions/${id}`,{method:"DELETE"}); }
export async function revokeOtherSessions():Promise<{revoked_count:number}> { return (await request("/account/sessions/revoke-others",{method:"POST"})).json(); }
export async function changePassword(current_password:string,new_password:string):Promise<any> { const r=await request("/account/change-password",{method:"POST",body:JSON.stringify({current_password,new_password})}); return r.json(); }
export async function setupMfa():Promise<any> { const r=await request("/account/mfa/setup",{method:"POST"}); return r.json(); }
export async function enableMfa(code:string):Promise<any> { const r=await request("/account/mfa/enable",{method:"POST",body:JSON.stringify({code})}); return r.json(); }
export async function disableMfa(code:string):Promise<any> { const r=await request("/account/mfa/disable",{method:"POST",body:JSON.stringify({code})}); return r.json(); }
export async function getMfaStatus():Promise<{enabled:boolean;recovery_codes_remaining:number}> { return (await request("/account/mfa/status")).json(); }
export async function rotateMfaRecoveryCodes(code:string):Promise<{recovery_codes:string[]}> { return (await request("/account/mfa/recovery-codes",{method:"POST",body:JSON.stringify({code})})).json(); }
export async function downloadAccountData():Promise<void> { const response=await request("/account/data-export"); const url=URL.createObjectURL(await response.blob()); const link=document.createElement("a"); link.href=url; link.download="falcon-account-export.json"; link.click(); URL.revokeObjectURL(url); }
export async function deleteAccount(current_password:string,confirmation:string):Promise<{message:string;deletion_id:string}> { const response=await request("/account",{method:"DELETE",body:JSON.stringify({current_password,confirmation})}); return response.json(); }

export interface FalconConnector { id:string; name:string; description:string; category:string; status:string; auth:string; implementation_status:string; installed?:boolean; connection_status?:string; metadata?:Record<string,unknown>; }
export interface ConnectorAction { id:string; connector_id:string; operation:string; status:string; approval_required:boolean; parameters:Record<string,unknown>; result?:unknown; error?:string|null; approved_at?:string|null; created_at?:string; completed_at?:string|null; }
export interface FalconSkill { id:string; name:string; description:string; category:string; tools:string[]; status:string; version:string; enabled:boolean; installed_version:string|null; }
export async function setSkillEnabled(id:string,enabled:boolean):Promise<FalconSkill> { return (await (await request(`/skills/${encodeURIComponent(id)}/installation`,{method:"PUT",body:JSON.stringify({enabled})})).json()).skill; }
export async function createSkillWork(id:string,project_id:string,instruction:string):Promise<WorkJob> { return (await request(`/skills/${encodeURIComponent(id)}/work`,{method:"POST",body:JSON.stringify({project_id,instruction})})).json(); }
export async function getConnectors():Promise<FalconConnector[]> { return ((await (await request("/connectors")).json()) as {connectors:FalconConnector[]}).connectors; }
export async function getSkills():Promise<FalconSkill[]> { return ((await (await request("/skills")).json()) as {skills:FalconSkill[]}).skills; }
export async function installConnector(id:string,config:Record<string,unknown>={}):Promise<any> { return (await request(`/connectors/${id}/install`,{method:"POST",body:JSON.stringify({config})})).json(); }
export async function disconnectConnector(id:string):Promise<any> { return (await request(`/connectors/${id}`,{method:"DELETE"})).json(); }
export async function connectGitHub(access_token:string,repository?:string):Promise<any> { return (await request("/connectors/github/connect",{method:"POST",body:JSON.stringify({access_token,repository:repository?.trim()||null})})).json(); }
export async function verifySavedGitHub():Promise<void> { await request("/connectors/github/verify",{method:"POST"}); }
export async function listGitHubActions():Promise<ConnectorAction[]> { return ((await (await request("/connectors/github/actions")).json()) as {actions:ConnectorAction[]}).actions; }
export async function runGitHubAction(operation:string,parameters:Record<string,unknown>):Promise<ConnectorAction> { return (await request("/connectors/github/actions",{method:"POST",body:JSON.stringify({operation,parameters})})).json(); }
export async function approveGitHubAction(id:string):Promise<ConnectorAction> { return (await request(`/connectors/github/actions/${encodeURIComponent(id)}/approve`,{method:"POST"})).json(); }
export async function runSkill(id:string,instruction:string,context:Record<string,unknown>={}):Promise<any> { return (await request(`/skills/${id}/run`,{method:"POST",body:JSON.stringify({instruction,context})})).json(); }
export async function validateAutomation(payload:{name:string;instruction:string;schedule?:string|null;enabled?:boolean}):Promise<any> { return (await request("/automations/validate",{method:"POST",body:JSON.stringify(payload)})).json(); }

// Automations, artifacts and multimodal runtime
export interface Automation { id:string; name:string; instruction:string; schedule?:string|null; enabled:boolean; project_id?:string|null; approval_required:boolean; approved:boolean; last_run_at?:string|null; next_run_at?:string|null; created_at?:string; updated_at?:string }
export async function listAutomations():Promise<Automation[]> { return ((await (await request("/automations")).json()) as {automations:Automation[]}).automations; }
export async function createAutomation(body:Omit<Automation,"id"|"created_at"|"updated_at"|"last_run_at"|"next_run_at">):Promise<Automation> { return (await request("/automations",{method:"POST",body:JSON.stringify(body)})).json(); }
export async function updateAutomation(id:string,body:Partial<Automation>):Promise<Automation> { return (await request(`/automations/${id}`,{method:"PATCH",body:JSON.stringify(body)})).json(); }
export async function deleteAutomation(id:string):Promise<void> { await request(`/automations/${id}`,{method:"DELETE"}); }
export async function approveAutomation(id:string):Promise<Automation> { return (await request(`/automations/${id}/approve`,{method:"POST"})).json(); }
export async function revokeAutomationApproval(id:string):Promise<Automation> { return (await request(`/automations/${id}/revoke-approval`,{method:"POST"})).json(); }
export async function getArtifacts():Promise<any[]> { return ((await (await request("/artifacts")).json()) as {artifacts:any[]}).artifacts; }
export async function generateImageArtifact(prompt:string,size:"1024x1024"|"1536x1024"|"1024x1536"="1024x1024",quality:"auto"|"low"|"medium"|"high"="auto"):Promise<any> { return (await request("/artifacts/image",{method:"POST",body:JSON.stringify({prompt,size,quality})})).json(); }
export async function downloadGeneratedArtifact(filename:string):Promise<void> { const response=await request(`/artifacts/${encodeURIComponent(filename)}`); const url=URL.createObjectURL(await response.blob()); const link=document.createElement("a"); link.href=url; link.download=filename; link.click(); URL.revokeObjectURL(url); }
export interface EditableArtifact { id:string; project_id?:string|null; title:string; kind:"document"|"report"|"memo"|"code"|"website"; content:string; current_version:number; created_at?:string; updated_at?:string; }
export interface EditableArtifactVersion { version:number; content:string; created_at?:string; }
export async function listEditableArtifacts():Promise<EditableArtifact[]> { return ((await (await request("/artifacts/editable")).json()) as {artifacts:EditableArtifact[]}).artifacts; }
export async function getEditableArtifact(id:string):Promise<EditableArtifact> { return (await request(`/artifacts/editable/${encodeURIComponent(id)}`)).json(); }
export async function createEditableArtifact(body:{title:string;kind:EditableArtifact["kind"];content:string;project_id?:string|null}):Promise<EditableArtifact> { return (await request("/artifacts/editable",{method:"POST",body:JSON.stringify(body)})).json(); }
export async function saveEditableArtifact(id:string,body:{title:string;content:string;project_id?:string|null;expected_version:number}):Promise<EditableArtifact> { return (await request(`/artifacts/editable/${encodeURIComponent(id)}`,{method:"PUT",body:JSON.stringify(body)})).json(); }
export async function listEditableArtifactVersions(id:string):Promise<EditableArtifactVersion[]> { return ((await (await request(`/artifacts/editable/${encodeURIComponent(id)}/versions`)).json()) as {versions:EditableArtifactVersion[]}).versions; }
export async function restoreEditableArtifact(id:string,version:number,expected_version:number):Promise<EditableArtifact> { return (await request(`/artifacts/editable/${encodeURIComponent(id)}/restore`,{method:"POST",body:JSON.stringify({version,expected_version})})).json(); }
export async function deleteEditableArtifact(id:string):Promise<void> { await request(`/artifacts/editable/${encodeURIComponent(id)}`,{method:"DELETE"}); }
export async function downloadEditableArtifact(id:string,format:"md"|"html"|"docx",title:string):Promise<void> { const response=await request(`/artifacts/editable/${encodeURIComponent(id)}/export/${format}`); const url=URL.createObjectURL(await response.blob()); const link=document.createElement("a"); link.href=url; link.download=`${title}.${format}`; link.click(); URL.revokeObjectURL(url); }
export async function getMultimodalRequirements(media_type:string):Promise<MultimodalRequirements> { return (await request("/multimodal/requirements",{method:"POST",body:JSON.stringify({media_type})})).json(); }

export interface FalconModelInfo {
  id: string;
  name: string;
  family: string;
  variant: string;
  description: string;
  backend: string;
  context_window: number;
  local: boolean;
  available: boolean;
}

export interface FalconModelStatus {
  provider: string;
  default_model: string;
  backend: string;
  models: FalconModelInfo[];
  local_weights: boolean;
  huggingface: boolean;
  core: boolean;
}

export interface HelpArticle {
  id: string;
  title: string;
  body: string;
}

export async function getModels(): Promise<FalconModelStatus> {
  const res = await request("/models");
  return res.json();
}

export async function getHelp(): Promise<{ articles: HelpArticle[] }> {
  const res = await request("/help");
  return res.json();
}

// -----------------------------------------------------------------------------
// Falcon Finance
// -----------------------------------------------------------------------------

export interface FinanceAssumptions {
  discount_rate: number;
  terminal_growth_rate: number;
  forecast_growth_rates: number[];
  base_free_cash_flow?: number;
  fcff_components?: {
    ebit: number;
    tax_rate: number;
    depreciation_and_amortization: number;
    capital_expenditures: number;
    change_in_net_working_capital: number;
    currency: string;
    period_end: string;
    source_reference: string;
  };
  net_debt?: number;
  shares_outstanding?: number;
  [key: string]: unknown;
}

export interface FinanceArtifactRequest {
  spreadsheet: boolean;
  memo: boolean;
}

export interface CreateFinanceRunInput {
  primary_symbol: string;
  comparison_symbols: string[];
  goal: string;
  assumptions: FinanceAssumptions;
  artifacts: FinanceArtifactRequest;
  project_id?: string;
  revision_of?: string;
}

export interface FinanceRunEvent {
  type: string;
  message: string;
  payload: unknown;
  created_at?: string;
}

export interface FinanceSource {
  citation_id?: string;
  title?: string;
  publisher?: string;
  provider?: string;
  url?: string;
  dataset?: string;
  retrieved_at?: string;
  as_of?: string;
  [key: string]: unknown;
}

export interface FinanceArtifact {
  artifact_id: string;
  name: string;
  type: string;
  download: string;
  size_bytes?: number;
}

export interface FinanceMemoSection {
  heading: string;
  content: string | string[];
}

export interface FinanceMemo {
  title: string;
  summary: string;
  sections: FinanceMemoSection[];
}

export interface FinanceCompanyAnalysis {
  workflow: "finance.company_analysis" | string;
  contract_version: string;
  as_of?: string;
  primary_symbol: string;
  comparison_symbols: string[];
  goal: string;
  coverage?: {
    status: "complete" | "limited";
    checks: Record<string, boolean>;
    missing: string[];
    note: string;
  };
  company: {
    overview?: unknown;
    quote?: unknown;
    financials_summary?: unknown;
    [key: string]: unknown;
  };
  comparison: Array<Record<string, unknown>>;
  analysis: {
    financial_performance?: unknown;
    statement_cross_checks?: unknown;
    peer_comparison?: unknown;
    dcf?: unknown;
    comparables?: unknown;
    valuation_summary?: unknown;
    earnings?: unknown;
    risks?: unknown;
    news_events?: unknown;
    [key: string]: unknown;
  };
  memo?: FinanceMemo | null;
  artifacts: FinanceArtifact[];
  sources: FinanceSource[];
  warnings: string[];
  assumptions: FinanceAssumptions;
}

export interface FinanceRun {
  id: string;
  stalled?: boolean;
  retry_of?: string | null;
  retry_after?: string | null;
  retry_count?: number;
  revision_of?: string | null;
  goal: string;
  status: string;
  project_id?: string | null;
  output?: FinanceCompanyAnalysis | null;
  error?: string | null;
  created_at?: string;
  updated_at?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  events: FinanceRunEvent[];
}

export async function createFinanceRun(
  input: CreateFinanceRunInput,
): Promise<FinanceRun> {
  const res = await request("/finance/runs", {
    method: "POST",
    body: JSON.stringify(input),
  });

  return res.json();
}

export async function listFinanceRuns(offset = 0): Promise<FinanceRun[]> {
  const res = await request(`/finance/runs?offset=${offset}`);
  const data = (await res.json()) as FinanceRun[] | { runs?: FinanceRun[] };

  return Array.isArray(data) ? data : data.runs ?? [];
}

export async function getFinanceRun(id: string): Promise<FinanceRun> {
  const res = await request(`/finance/runs/${encodeURIComponent(id)}`);
  return res.json();
}

export async function retryFinanceRun(id: string): Promise<FinanceRun> {
  const res = await request(`/finance/runs/${encodeURIComponent(id)}/retry`, { method: "POST" });
  return res.json();
}

export interface SecFilingsResult {
  cik: string;
  name: string | null;
  tickers: string[];
  filings: Array<{
    accessionNumber: string;
    filingDate: string;
    reportDate: string | null;
    form: string;
    primaryDocDescription: string | null;
    document_url: string;
  }>;
  source: { title: string; publisher: string; url: string; retrieved_at: string };
  limitations: string[];
}

export async function getSecFilings(cik: string, forms: string, limit: number): Promise<SecFilingsResult> {
  const query = new URLSearchParams({ forms, limit: String(limit) });
  const res = await request(`/finance/sec/companies/${encodeURIComponent(cik)}/filings?${query}`);
  return res.json();
}

export interface SecCompanyFactsResult {
  cik:string;
  name:string|null;
  facts:Array<{concept:string;label:string;unit:string;observations:Array<{
    value:number;unit:string;start:string|null;end:string;filed:string;form:string;
    accession:string;filing_url:string;fiscal_year:number|null;fiscal_period:string|null;frame:string|null;
  }>}>;
  source:{title:string;publisher:string;url:string;retrieved_at:string;response_sha256:string;response_bytes:number};
  limitations:string[];
}
export async function getSecCompanyFacts(cik:string):Promise<SecCompanyFactsResult> {
  const res=await request(`/finance/sec/companies/${encodeURIComponent(cik)}/facts`);
  return res.json();
}

export async function getFinanceMarketObservation(
  kind: FinanceMarketKind, symbol: string, quote = "USD",
): Promise<Record<string, unknown>> {
  const res = await request(financeMarketPath(kind, symbol, quote));
  return res.json();
}

export interface RealEstateAnalysisInput {
  purchase_price: number;
  monthly_rent: number;
  vacancy_rate: number;
  annual_operating_expenses: number;
  annual_capex_reserve: number;
  loan_amount: number;
  annual_interest_rate: number;
  loan_term_years: number;
}

export interface AuditedFinanceAnalysis {
  analysis_type: string;
  inputs: Record<string, unknown>;
  outputs: Record<string, unknown>;
  formulas: Array<Record<string, unknown>>;
  warnings: string[];
  calculation_trace: Array<Record<string, unknown>>;
  market_data?: Record<string, unknown>;
  artifact?: SavedArtifact;
  report_artifact?: SavedArtifact;
  workbook_artifact?: { name: string; download: string };
}

export interface SavedArtifact {
  artifact_id: string;
  name: string;
  type: string;
  size_bytes: number;
  created_at: number;
  download: string;
}

export interface SavedFinanceCalculation extends SavedArtifact {
  status: "ready" | "unreadable" | "integrity_failed";
  integrity?: "verified" | "legacy_unverified" | "integrity_failed";
  record?: AuditedFinanceAnalysis;
  error?: string;
  report_artifact?: SavedArtifact;
  workbook_artifact?: { name: string; download: string };
}

export async function listSavedFinanceCalculations(): Promise<SavedFinanceCalculation[]> {
  const res = await request("/finance/calculations");
  const data = await res.json();
  return data.calculations || [];
}

export async function saveFinanceCalculation(result: AuditedFinanceAnalysis): Promise<SavedArtifact & { workbook_artifact?: { name: string; download: string } }> {
  const res = await request("/finance/calculations", {
    method: "POST",
    body: JSON.stringify({ analysis_type: result.analysis_type, inputs: result.inputs }),
  });
  return res.json();
}

export async function analyzeRealEstate(input: RealEstateAnalysisInput): Promise<AuditedFinanceAnalysis> {
  const res = await request("/finance/real-estate/analyze", {
    method: "POST",
    body: JSON.stringify(input),
  });
  return res.json();
}

export interface UnitEconomicsInput {
  selling_price_per_unit: number;
  variable_cost_per_unit: number;
  fixed_costs: number;
  expected_units: number;
  customer_acquisition_cost?: number;
  customer_lifetime_units: number;
}

export async function analyzeUnitEconomics(input: UnitEconomicsInput): Promise<AuditedFinanceAnalysis> {
  const res = await request("/finance/business/unit-economics", {
    method: "POST",
    body: JSON.stringify(input),
  });
  return res.json();
}

export interface CashFlowPeriodInput {
  period: string;
  revenue: number;
  other_inflows: number;
  cost_of_goods_sold: number;
  operating_expenses: number;
  capital_expenditures: number;
  debt_service: number;
  taxes: number;
  other_outflows: number;
}

export async function forecastCashFlow(input: {
  opening_cash: number;
  periods_per_year: number;
  periods: CashFlowPeriodInput[];
}): Promise<AuditedFinanceAnalysis> {
  const res = await request("/finance/cash-flow/forecast", {
    method: "POST",
    body: JSON.stringify(input),
  });
  return res.json();
}

export interface BudgetCategoryInput {
  name: string;
  category_type: "revenue" | "expense" | "other";
  budget: number;
  actual: number;
  favorable_when?: "higher" | "lower";
}

export async function analyzeBudget(input: {
  categories: BudgetCategoryInput[];
  materiality_threshold: number;
}): Promise<AuditedFinanceAnalysis> {
  const res = await request("/finance/budget/analyze", {
    method: "POST",
    body: JSON.stringify(input),
  });
  return res.json();
}

export interface PortfolioHoldingInput {
  name: string;
  weight: number;
  returns: number[];
}

export interface PortfolioStressScenarioInput {
  name: string;
  shocks: Record<string, number>;
}

export async function analyzePortfolio(input: {
  holdings: PortfolioHoldingInput[];
  periods_per_year: number;
  risk_free_rate: number;
  confidence_level: number;
  normalize_weights: boolean;
  scenarios?: PortfolioStressScenarioInput[];
}): Promise<AuditedFinanceAnalysis> {
  const res = await request("/finance/portfolio/analyze", {
    method: "POST",
    body: JSON.stringify(input),
  });
  return res.json();
}

export async function analyzeMarketPortfolio(input: {
  holdings: { symbol: string; weight: number }[];
  weeks: number;
  risk_free_rate: number;
  confidence_level: number;
  normalize_weights: boolean;
  scenarios?: PortfolioStressScenarioInput[];
}): Promise<AuditedFinanceAnalysis & { market_data: { currency: string; aligned_dates: string[]; citations: unknown[] } }> {
  const res = await request("/finance/portfolio/analyze-market", {
    method: "POST", body: JSON.stringify(input),
  });
  return res.json();
}

export async function analyzeFixedRateBond(input: {
  face_value: number;
  annual_coupon_rate: number;
  years_to_maturity: number;
  annual_yield: number;
  payments_per_year: number;
}): Promise<AuditedFinanceAnalysis> {
  const res = await request("/finance/fixed-income/bond/analyze", {
    method: "POST",
    body: JSON.stringify(input),
  });
  return res.json();
}

/** Fetch a protected artifact without placing the bearer token in the URL. */
export async function downloadFinanceArtifact(download: string): Promise<Blob> {
  const configuredBase = new URL(BASE, window.location.origin);
  let url: URL;

  if (/^https?:\/\//i.test(download)) {
    url = new URL(download);
  } else if (download.startsWith("/api/")) {
    url = new URL(download, configuredBase.origin);
  } else {
    const path = download.startsWith("/") ? download : `/${download}`;
    url = new URL(`${configuredBase.pathname.replace(/\/$/, "")}${path}`, configuredBase.origin);
  }

  const headers = new Headers();
  if (url.origin !== configuredBase.origin || url.username || url.password ||
      !/\/artifacts\/[^/]+$/.test(url.pathname) || url.search || url.hash) {
    throw new Error("Refusing an artifact download outside the Falcon API.");
  }
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const res = await fetch(url.toString(), { headers, redirect: "error" });
  if (!res.ok) {
    throw new ApiError(res.statusText || "Artifact download failed.", res.status);
  }

  return res.blob();
}

export type FinanceAssetType = "stock" | "etf" | "fx" | "crypto" | "commodity";

export interface FinanceWatchlistItem {
  id: string;
  watchlist_id: string;
  symbol: string;
  asset_type: FinanceAssetType;
  notes: string;
  created_at?: string;
}

export interface FinanceAlertEvent {
  id: number;
  alert_id: string;
  type: "checked" | "triggered" | "error" | string;
  observed_value?: number | null;
  threshold: number;
  message: string;
  source?: Record<string, unknown>;
  created_at?: string;
}

export interface FinanceAlert {
  id: string;
  watchlist_id?: string | null;
  symbol: string;
  asset_type: FinanceAssetType;
  condition: "above" | "below";
  threshold: number;
  quote_currency?: string | null;
  label: string;
  enabled: boolean;
  status: "active" | "triggered" | "paused" | "error" | string;
  check_interval_minutes: number;
  last_value?: number | null;
  last_checked_at?: string | null;
  next_check_at?: string | null;
  triggered_at?: string | null;
  created_at?: string;
  updated_at?: string;
  events?: FinanceAlertEvent[];
}

export interface FinanceWatchlist {
  id: string;
  project_id?: string | null;
  name: string;
  description: string;
  item_count?: number;
  alert_count?: number;
  items?: FinanceWatchlistItem[];
  alerts?: FinanceAlert[];
  created_at?: string;
  updated_at?: string;
}

export async function listFinanceWatchlists(projectId?: string): Promise<FinanceWatchlist[]> {
  const query = projectId ? `?project_id=${encodeURIComponent(projectId)}` : "";
  const res = await request(`/finance/watchlists${query}`);
  return res.json();
}

export async function getFinanceWatchlist(id: string): Promise<FinanceWatchlist> {
  const res = await request(`/finance/watchlists/${encodeURIComponent(id)}`);
  return res.json();
}

export async function createFinanceWatchlist(input: {
  name: string;
  description?: string;
  project_id?: string;
}): Promise<FinanceWatchlist> {
  const res = await request("/finance/watchlists", {
    method: "POST",
    body: JSON.stringify(input),
  });
  return res.json();
}

export async function deleteFinanceWatchlist(id: string): Promise<void> {
  await request(`/finance/watchlists/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export async function addFinanceWatchlistItem(
  watchlistId: string,
  input: { symbol: string; asset_type: FinanceAssetType; notes?: string },
): Promise<FinanceWatchlistItem> {
  const res = await request(`/finance/watchlists/${encodeURIComponent(watchlistId)}/items`, {
    method: "POST",
    body: JSON.stringify(input),
  });
  return res.json();
}

export async function removeFinanceWatchlistItem(
  watchlistId: string,
  itemId: string,
): Promise<void> {
  await request(
    `/finance/watchlists/${encodeURIComponent(watchlistId)}/items/${encodeURIComponent(itemId)}`,
    { method: "DELETE" },
  );
}

export async function listFinanceAlerts(): Promise<FinanceAlert[]> {
  const res = await request("/finance/alerts");
  return res.json();
}

export async function getFinanceAlert(id: string): Promise<FinanceAlert> {
  const res = await request(`/finance/alerts/${encodeURIComponent(id)}`);
  return res.json();
}

export async function createFinanceAlert(input: {
  symbol: string;
  asset_type: FinanceAssetType;
  condition: "above" | "below";
  threshold: number;
  quote_currency?: string;
  label?: string;
  watchlist_id?: string;
  check_interval_minutes?: number;
}): Promise<FinanceAlert> {
  const res = await request("/finance/alerts", {
    method: "POST",
    body: JSON.stringify(input),
  });
  return res.json();
}

export async function updateFinanceAlert(
  id: string,
  input: Partial<Pick<FinanceAlert, "condition" | "threshold" | "label" | "enabled" | "check_interval_minutes">>,
): Promise<FinanceAlert> {
  const res = await request(`/finance/alerts/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: JSON.stringify(input),
  });
  return res.json();
}

export async function deleteFinanceAlert(id: string): Promise<void> {
  await request(`/finance/alerts/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export async function evaluateFinanceAlert(id: string): Promise<{
  matched: boolean;
  observation: Record<string, unknown>;
  alert: FinanceAlert;
  event: FinanceAlertEvent;
}> {
  const res = await request(`/finance/alerts/${encodeURIComponent(id)}/evaluate`, {
    method: "POST",
  });
  return res.json();
}
