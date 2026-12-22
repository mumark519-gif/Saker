/** Effort, like Claude's: chosen in the model menu, sent with every chat and agent task. */
export type Effort = "low" | "medium" | "high" | "max";
export function getEffort(): Effort {
  try { const v = localStorage.getItem("saker_code_effort"); if (v === "low" || v === "high" || v === "max") return v; } catch { /* storage unavailable */ }
  return "medium";
}
export function setEffortPref(e: Effort) { try { localStorage.setItem("saker_code_effort", e); } catch { /* storage unavailable */ } }

const API_BASE = import.meta.env.VITE_API_URL || "";
// The desktop app (Tauri) runs on its own origin, so it can't rely on the API's cookies.
// It asks for its session token at sign-in and sends it as a bearer token instead.
// Saker for desktop now loads Saker Code from its own address (cookies work there), so only the old bundled
// copy, on tauri://localhost or http://tauri.localhost, needs the bearer token.
const IS_DESKTOP = typeof window !== "undefined" && /^(tauri:|https?:\/\/tauri\.localhost)/.test(window.location.origin) && Boolean(
  (window as Window & { __TAURI_INTERNALS__?: unknown; __TAURI__?: unknown }).__TAURI_INTERNALS__
  || (window as Window & { __TAURI__?: unknown }).__TAURI__,
);
let desktopToken = IS_DESKTOP ? localStorage.getItem("saker_desktop_session") || "" : "";

function authHeaders(headers: Headers) {
  if (!IS_DESKTOP) return;
  headers.set("X-Saker-Client", "desktop");
  if (desktopToken) headers.set("Authorization", `Bearer ${desktopToken}`);
}

function rememberSession(res: Response) {
  const token = res.headers.get("X-Session-Token");
  if (IS_DESKTOP && token) {
    desktopToken = token;
    localStorage.setItem("saker_desktop_session", token);
  }
}

export function clearDesktopSession() {
  desktopToken = "";
  if (IS_DESKTOP) localStorage.removeItem("saker_desktop_session");
}

/** WebSocket address for an API path; the desktop app also passes its session as a subprotocol. */
export function apiWebSocket(path: string): WebSocket {
  const base = API_BASE ? new URL(API_BASE) : new URL(window.location.href);
  const proto = base.protocol === "https:" ? "wss" : "ws";
  const url = `${proto}://${base.host}${path}`;
  return IS_DESKTOP && desktopToken ? new WebSocket(url, ["saker.bearer", desktopToken]) : new WebSocket(url);
}

let csrfToken = localStorage.getItem("saker_csrf") || "";

export function setCsrf(token: string) {
  csrfToken = token;
  localStorage.setItem("saker_csrf", token);
}

export function getCsrf() {
  return csrfToken;
}

/** One sentence a person can read, whatever the server sent (never JSON or an empty string). */
export function plainError(status: number, detail: unknown): string {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail) && detail[0]?.msg) {
    const field = String(detail[0].loc?.[detail[0].loc.length - 1] ?? "").replace(/_/g, " ");
    return `${field && field !== "body" ? `${field[0].toUpperCase()}${field.slice(1)}: ` : ""}${String(detail[0].msg).replace(/^Value error, /, "")}`;
  }
  if (detail && typeof detail === "object" && typeof (detail as { message?: unknown }).message === "string") return (detail as { message: string }).message;
  if (status === 401) return "Please sign in again.";
  if (status === 403) return "You don't have access to that.";
  if (status === 404) return "That couldn't be found.";
  if (status === 413) return "That's too large.";
  if (status === 429) return "Too many requests. Wait a moment and try again.";
  return "Something went wrong on our side. Try again in a moment.";
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers || {});
  if (!headers.has("Content-Type") && init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  if (csrfToken) headers.set("X-CSRF-Token", csrfToken);
  authHeaders(headers);
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    credentials: "include",
  });
  rememberSession(res);
  if (res.status === 401) clearDesktopSession();
  const csrf = res.headers.get("X-CSRF-Token");
  if (csrf) setCsrf(csrf);
  if (!res.ok) {
    throw new Error(plainError(res.status, await res.json().then((d) => d?.detail, () => null)));
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export type User = {
  id: string;
  email: string;
  name: string;
  email_verified: boolean;
  plan: string;
  trial_ends_at?: string | null;
  trial_active?: boolean;
};

export type MarketplaceItem = { id: string; name: string; publisher: string; version: string; description: string; icon?: string | null; downloads: number; rating?: number | null };

export type Project = {
  id: string;
  name: string;
  description: string;
  default_branch: string;
  github_repo: string | null;
  github_branch: string | null;
  local_path?: string | null;
  /** Set for a parallel session: a copy of that project on its own branch. */
  parent_project_id?: string | null;
  created_at: string;
};

export type CodeReviewFinding = { path: string; line: number | null; severity: "important" | "pre_existing" | "nit"; title: string; body: string; suggestion: string; focus: string };
export type CodeReview = { id: string; pr_url: string; repo: string; number: number; title: string; depth: string; post: boolean;
  status: "running" | "done" | "failed"; summary: string; findings: CodeReviewFinding[]; counts: { important: number; pre_existing: number; nit: number };
  review_url: string | null; error: string | null; created_at: string | null; finished_at: string | null };

export type SecurityCenterData = {
  settings: { require_sso: boolean; allowed_domains: string[]; ip_allowlist: string[]; block_mobile: boolean; disable_sharing: boolean };
  your_ip: string; members: { active: number; total: number; admins: number };
  events: { action: string; who: string; ip: string | null; resource: string; at: string | null }[];
};

export type ParallelSession = { id: string; name: string; created_at: string | null; branch: string | null; changed_files: number; running: boolean };

export type AgentTask = {
  id: string;
  project_id: string;
  surface: "agent" | "ide";
  goal: string;
  status: string;
  model_id: string;
  plan: Record<string, unknown>;
  result: Record<string, unknown>;
  error: string | null;
  tokens_in: number;
  tokens_out: number;
  cost_micros: number;
  cloud?: boolean;
  attempt?: number;
  worker_id?: string | null;
  pause_requested?: boolean;
  cancel_requested?: boolean;
  started_at?: string | null;
  finished_at?: string | null;
  created_at: string;
  updated_at: string;
};

export type ProviderKey = { provider: string; name: string; connected: boolean; last4: string | null; added_at: string | null };

export type CloudStatus = { enabled: boolean; running: boolean; sandbox_id: string | null; idle_seconds: number };

export type CloudEnvironment = { id: string; name: string; network: "on" | "off"; variables: string[]; setup: string; builtin: boolean };

export const api = {
  environments: () => request<{ environments: CloudEnvironment[] }>("/api/environments").then((r) => r.environments),
  saveEnvironment: (body: { name: string; network: "on" | "off"; setup: string; variables: Record<string, string | null> }, id?: string) =>
    request<CloudEnvironment>(id ? `/api/environments/${id}` : "/api/environments", { method: id ? "PUT" : "POST", body: JSON.stringify(body) }),
  deleteEnvironment: (id: string) => request<{ ok: boolean }>(`/api/environments/${id}`, { method: "DELETE" }),
  projectEnvironment: (projectId: string) => request<{ environment_id: string }>(`/api/environments/projects/${projectId}`),
  chooseEnvironment: (projectId: string, environmentId: string) =>
    request<{ environment_id: string }>(`/api/environments/projects/${projectId}`, { method: "PUT", body: JSON.stringify({ environment_id: environmentId }) }),
  projectCloud: (projectId: string) => request<CloudStatus>(`/api/projects/${projectId}/files/cloud`),
  cloudPreview: (projectId: string, port: number) =>
    request<{ url: string; port: number }>(`/api/projects/${projectId}/files/preview?port=${encodeURIComponent(String(port))}`),
  cloudStop: (projectId: string) => request<{ stopped: boolean }>(`/api/projects/${projectId}/files/cloud/stop`, { method: "POST", body: "{}" }),
  register: (body: { email: string; password: string; name: string }) =>
    request<User>("/api/auth/register", { method: "POST", body: JSON.stringify(body) }),
  login: (body: { email: string; password: string }) =>
    request<User>("/api/auth/login", { method: "POST", body: JSON.stringify(body) }),
  exportMyData: () => request<Record<string, unknown>>("/api/auth/export"),
  deleteMyAccount: (confirm_email: string) =>
    request<{ ok: boolean }>("/api/auth/me", { method: "DELETE", body: JSON.stringify({ confirm_email }) }).finally(clearDesktopSession),
  logout: () => request<{ ok: boolean }>("/api/auth/logout", { method: "POST", body: "{}" }).finally(clearDesktopSession),
  handoff: (token: string) => request<User>("/api/auth/handoff", { method: "POST", body: JSON.stringify({ token }) }),
  handoffToWork: () => request<{ url: string }>("/api/auth/handoff/work", { method: "POST", body: "{}" }),
  me: () => request<User>("/api/auth/me"),
  csrf: () => request<{ csrf_token: string }>("/api/auth/csrf"),
  verifyEmail: (token: string) =>
    request<{ ok: boolean }>("/api/auth/verify-email", { method: "POST", body: JSON.stringify({ token }) }),
  passwordResetRequest: (email: string) =>
    request<{ ok: boolean; email_delivery: string }>("/api/auth/password-reset/request", {
      method: "POST",
      body: JSON.stringify({ email }),
    }),
  passwordResetConfirm: (token: string, newPassword: string) =>
    request<{ ok: boolean }>("/api/auth/password-reset/confirm", {
      method: "POST",
      body: JSON.stringify({ token, new_password: newPassword }),
    }),
  passwordChange: (currentPassword: string, newPassword: string) =>
    request<{ ok: boolean }>("/api/auth/password-change", {
      method: "POST",
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    }),
  updateProfile: (name: string) =>
    request<User>("/api/auth/profile", { method: "PUT", body: JSON.stringify({ name }) }),
  authSessions: () =>
    request<{ sessions: { id: string; current: boolean; expires_at: string; created_at: string | null; revoked: boolean }[] }>("/api/auth/sessions"),
  projects: () => request<Project[]>("/api/projects"),
  deleteProject: (id: string) => request<{ ok: boolean }>(`/api/projects/${id}`, { method: "DELETE" }),
  createProject: (body: { name: string; description?: string }) =>
    request<Project>("/api/projects", { method: "POST", body: JSON.stringify(body) }),
  project: (id: string) => request<Project>(`/api/projects/${id}`),
  codeReviews: () => request<{ reviews: CodeReview[] }>("/api/reviews").then((r) => r.reviews),
  startCodeReview: (body: { url: string; depth: string; post: boolean }) =>
    request<CodeReview>("/api/reviews", { method: "POST", body: JSON.stringify(body) }),
  parallelSessions: (projectId: string) => request<{ sessions: ParallelSession[] }>(`/api/projects/${projectId}/sessions`).then((r) => r.sessions),
  startParallelSession: (projectId: string, name: string) =>
    request<Project>(`/api/projects/${projectId}/sessions`, { method: "POST", body: JSON.stringify({ name }) }),
  fileTree: (projectId: string) => request<{ entries: { path: string; type: string }[] }>(`/api/projects/${projectId}/files/tree`),
  readFile: (projectId: string, path: string) =>
    request<{ path: string; content: string }>(`/api/projects/${projectId}/files/content?path=${encodeURIComponent(path)}`),
  writeFile: (projectId: string, path: string, content: string) =>
    request<{ ok: boolean }>(`/api/projects/${projectId}/files/content`, {
      method: "PUT",
      body: JSON.stringify({ path, content }),
    }),
  mkdir: (projectId: string, path: string) =>
    request<{ ok: boolean }>(`/api/projects/${projectId}/files/mkdir`, {
      method: "POST",
      body: JSON.stringify({ path }),
    }),
  renamePath: (projectId: string, from_path: string, to_path: string) =>
    request<{ ok: boolean }>(`/api/projects/${projectId}/files/rename`, {
      method: "POST",
      body: JSON.stringify({ from_path, to_path }),
    }),
  deletePath: (projectId: string, path: string, recursive = false) =>
    request<{ ok: boolean }>(`/api/projects/${projectId}/files/content?path=${encodeURIComponent(path)}${recursive ? "&recursive=true" : ""}`, {
      method: "DELETE",
    }),
  execute: (projectId: string, command: string, approved = false) =>
    request<{
      ok: boolean;
      blocked: boolean;
      reason?: string;
      exit_code: number;
      stdout: string;
      stderr: string;
      sandbox: Record<string, unknown>;
    }>(`/api/projects/${projectId}/files/execute`, {
      method: "POST",
      body: JSON.stringify({ command, approved }),
    }),
  searchFiles: (projectId: string, query: string) =>
    request<{ hits: { path: string; line: number; snippet: string }[] }>(`/api/projects/${projectId}/files/search`, {
      method: "POST",
      body: JSON.stringify({ query }),
    }),
  models: () => request<{ models: { id: string; name: string; provider: string; configured: boolean; roles: string[]; popular?: boolean; tier?: string; usage?: number | null; description?: string; plan_locked?: boolean; plan_needed?: string }[] }>("/api/ai/models"),
  conversations: () =>
    request<{
      conversations: {
        id: string;
        title: string;
        snippet: string;
        updated_at: string | null;
        model_id: string;
        surface: string;
        project_id: string | null;
      }[];
    }>("/api/ai/conversations"),
  conversation: (id: string) =>
    request<{
      id: string;
      title: string;
      model_id: string;
      surface: string;
      project_id: string | null;
      created_at: string | null;
      updated_at: string | null;
      messages: { id: string; role: string; content: string; meta: Record<string, unknown>; created_at: string | null }[];
    }>(`/api/ai/conversations/${id}`),
  deleteConversation: (id: string) =>
    request<{ ok: boolean }>(`/api/ai/conversations/${id}`, { method: "DELETE" }),
  mcpServers: () =>
    request<{
      servers: {
        id: string;
        name: string;
        transport: string;
        command: string | null;
        url: string | null;
        enabled: boolean;
        status: string;
        tools: Record<string, unknown>[];
        secret_names?: string[];
        sign_in?: { signed_in: boolean; can_refresh: boolean; issuer: string | null } | null;
        created_at: string | null;
      }[];
    }>("/api/mcp/servers"),
  mcpPolicy: () =>
    request<{
      stdio: "off" | "allowlist" | "open";
      approved_commands: string[];
      private_urls: boolean;
      max_servers: number;
      plan_allows: boolean;
      upgrade_message: string;
    }>("/api/mcp/policy"),
  createMcpServer: (body: Record<string, unknown>) =>
    request<Record<string, unknown>>("/api/mcp/servers", { method: "POST", body: JSON.stringify(body) }),
  updateMcpServer: (id: string, body: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/api/mcp/servers/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  startMcpSignIn: (id: string, client?: { client_id: string; client_secret?: string }) =>
    request<{ authorize_url?: string; needs_client_id?: boolean; message?: string; redirect_uri: string }>(
      `/api/mcp/servers/${id}/oauth/start`,
      { method: "POST", body: JSON.stringify(client || {}) },
    ),
  signOutMcpServer: (id: string) =>
    request<Record<string, unknown>>(`/api/mcp/servers/${id}/oauth/sign-out`, { method: "POST", body: "{}" }),
  deleteMcpServer: (id: string) => request<{ ok: boolean }>(`/api/mcp/servers/${id}`, { method: "DELETE" }),
  probeMcpServer: (id: string) =>
    request<{ status: string; tools: Record<string, unknown>[]; note?: string }>(`/api/mcp/servers/${id}/probe`, {
      method: "POST",
      body: "{}",
    }),
  callMcpTool: (id: string, name: string, arguments_: Record<string, unknown> = {}) =>
    request<{ ok: boolean; result?: unknown }>(`/api/mcp/servers/${id}/call`, {
      method: "POST",
      body: JSON.stringify({ name, arguments: arguments_ }),
    }),
  chat: (body: Record<string, unknown>) => request<{ content: string; conversation_id: string; model_id: string }>("/api/ai/chat", { method: "POST", body: JSON.stringify({ effort: getEffort(), ...body }) }),
  chatStream: async (
    body: Record<string, unknown>,
    handlers: {
      onMeta?: (m: { conversation_id: string; model_id: string }) => void;
      onToken?: (text: string) => void;
      onDone?: (d: { conversation_id: string; content: string; model_id: string }) => void;
      onError?: (message: string) => void;
      signal?: AbortSignal;
    },
  ) => {
    const headers = new Headers({ "Content-Type": "application/json" });
    if (csrfToken) headers.set("X-CSRF-Token", csrfToken);
    authHeaders(headers);
    const res = await fetch(`${API_BASE}/api/ai/chat/stream`, {
      method: "POST",
      headers,
      credentials: "include",
      body: JSON.stringify({ effort: getEffort(), ...body }),
      signal: handlers.signal,
    });
    const csrf = res.headers.get("X-CSRF-Token");
    if (csrf) setCsrf(csrf);
    if (!res.ok || !res.body) {
      let detail = res.statusText;
      try {
        const data = await res.json();
        detail = data.detail || JSON.stringify(data);
      } catch {
        /* ignore */
      }
      throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split("\n\n");
      buffer = parts.pop() || "";
      for (const part of parts) {
        const line = part.split("\n").find((l) => l.startsWith("data: "));
        if (!line) continue;
        try {
          const payload = JSON.parse(line.slice(6)) as Record<string, unknown>;
          if (payload.type === "meta") handlers.onMeta?.(payload as { conversation_id: string; model_id: string });
          else if (payload.type === "token") handlers.onToken?.(String(payload.text || ""));
          else if (payload.type === "done") handlers.onDone?.(payload as { conversation_id: string; content: string; model_id: string });
          else if (payload.type === "error") handlers.onError?.(String(payload.message || "stream error"));
        } catch {
          /* ignore malformed chunk */
        }
      }
    }
  },
  uploadFile: async (file: File, projectId?: string) => {
    const form = new FormData();
    form.append("file", file);
    if (projectId) form.append("project_id", projectId);
    const headers = new Headers();
    if (csrfToken) headers.set("X-CSRF-Token", csrfToken);
    const res = await fetch(`${API_BASE}/api/uploads`, { method: "POST", headers, credentials: "include", body: form });
    const csrf = res.headers.get("X-CSRF-Token");
    if (csrf) setCsrf(csrf);
    if (!res.ok) {
      let detail = res.statusText;
      try {
        const data = await res.json();
        detail = data.detail || JSON.stringify(data);
      } catch {
        /* ignore */
      }
      throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    }
    return res.json() as Promise<{ ok: boolean; path: string; name: string; bytes: number; project_id: string | null }>;
  },
  findInFiles: (projectId: string, body: FindQuery) =>
    request<{ hits: FindHit[]; truncated: boolean; first_only: boolean }>(`/api/projects/${projectId}/files/find`, { method: "POST", body: JSON.stringify(body) }),
  replaceInFiles: (projectId: string, body: FindQuery & { replacement: string; paths: string[] }) =>
    request<{ files: string[]; count: number }>(`/api/projects/${projectId}/files/replace`, { method: "POST", body: JSON.stringify(body) }),
  rawFile: async (projectId: string, path: string): Promise<Blob> => {
    const headers = new Headers();
    authHeaders(headers);
    const res = await fetch(`${API_BASE}/api/projects/${projectId}/files/raw?path=${encodeURIComponent(path)}`, { headers, credentials: "include" });
    if (!res.ok) throw new Error(plainError(res.status, await res.json().then((d) => d?.detail, () => null)));
    return res.blob();
  },
  gitStatus: (projectId: string) => request<GitStatus>(`/api/projects/${projectId}/git/status`),
  gitInit: (projectId: string) => request<{ ok: boolean; initialized: boolean }>(`/api/projects/${projectId}/git/init`, { method: "POST", body: "{}" }),
  gitDiff: (projectId: string, staged = false, path?: string) => {
    const qs = new URLSearchParams({ staged: String(staged) });
    if (path) qs.set("path", path);
    return request<{ diff: string; staged: boolean }>(`/api/projects/${projectId}/git/diff?${qs}`);
  },
  gitPaths: (projectId: string, action: "add" | "unstage" | "discard", paths?: string[]) =>
    request<{ ok: boolean }>(`/api/projects/${projectId}/git/${action}`, { method: "POST", body: JSON.stringify({ paths: paths || null }) }),
  gitCommit: (projectId: string, message: string, opts: { all?: boolean; amend?: boolean } = {}) =>
    request<{ ok: boolean; sha: string }>(`/api/projects/${projectId}/git/commit`, { method: "POST", body: JSON.stringify({ message, ...opts }) }),
  gitLog: (projectId: string, limit = 50, path?: string) =>
    request<{ commits: GitCommit[] }>(`/api/projects/${projectId}/git/log?limit=${limit}${path ? `&path=${encodeURIComponent(path)}` : ""}`),
  gitFile: (projectId: string, path: string, ref = "HEAD") =>
    request<{ exists: boolean; content: string }>(`/api/projects/${projectId}/git/file?path=${encodeURIComponent(path)}&ref=${encodeURIComponent(ref)}`),
  gitBlame: (projectId: string, path: string) =>
    request<GitBlame>(`/api/projects/${projectId}/git/blame?path=${encodeURIComponent(path)}`),
  gitCommitFiles: (projectId: string, sha: string) => request<{ files: { path: string; status: string }[] }>(`/api/projects/${projectId}/git/commits/${sha}`),
  gitBranches: (projectId: string) => request<{ branches: string[]; remote: string[]; current: string | null }>(`/api/projects/${projectId}/git/branches`),
  gitCheckout: (projectId: string, branch: string, create = false) =>
    request<{ ok: boolean; branch: string }>(`/api/projects/${projectId}/git/checkout`, { method: "POST", body: JSON.stringify({ branch, create }) }),
  gitStash: (projectId: string, action: "push" | "pop") => request<{ ok: boolean }>(`/api/projects/${projectId}/git/stash`, { method: "POST", body: JSON.stringify({ action }) }),
  gitSync: (projectId: string, action: "fetch" | "pull" | "push") => request<{ ok: boolean }>(`/api/projects/${projectId}/git/sync`, { method: "POST", body: JSON.stringify({ action }) }),
  commitMessage: (projectId: string) => request<{ message: string }>("/api/ai/commit-message", { method: "POST", body: JSON.stringify({ project_id: projectId }) }),
  agentEventsStreamUrl: (taskId: string) => `${API_BASE}/api/agent/tasks/${taskId}/events/stream`,
  inlineEdit: (body: Record<string, unknown>) =>
    request<{
      path: string;
      proposed: string;
      diff: string;
      applied: boolean;
      model_id: string;
      before?: string;
      after?: string;
      checkpoint_task_id?: string | null;
      hunks?: Array<{ index: number; tag: string; before: string; after: string }>;
    }>("/api/ai/inline-edit", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  inlineComplete: (body: {
    project_id: string;
    path: string;
    prefix: string;
    suffix: string;
    model_id?: string;
  }) =>
    request<{ insert: string; model_id: string; path: string }>("/api/ai/inline-complete", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  applyHunk: (
    projectId: string,
    body: {
      path: string;
      before: string;
      after: string;
      hunk_index: number;
      action: "keep" | "reject";
      checkpoint_task_id?: string;
    },
  ) =>
    request<{
      path: string;
      action: string;
      hunk_index: number;
      content: string;
      before: string;
      diff: string;
      remaining_hunks: Array<{ index: number; tag: string; before: string; after: string }>;
    }>(`/api/agent/projects/${projectId}/hunks`, { method: "POST", body: JSON.stringify(body) }),
  projectHooks: (projectId: string) =>
    request<{ pre_tool: unknown[]; post_tool: unknown[] }>(`/api/agent/projects/${projectId}/hooks`),
  createAgentTask: (body: Record<string, unknown>) =>
    request<AgentTask>("/api/agent/tasks", { method: "POST", body: JSON.stringify({
      ...body, context: { effort: getEffort(), ...((body.context as Record<string, unknown>) || {}) } }) }),
  checkpoints: (projectId: string) =>
    request<{ checkpoints: { task_id: string; files?: string[]; updated_at?: string }[] }>(`/api/agent/projects/${projectId}/checkpoints`),
  acceptCheckpoint: (projectId: string, taskId: string, path?: string) =>
    request<{ accepted: string[]; remaining: string[] }>(`/api/agent/projects/${projectId}/checkpoints/${taskId}/accept`, {
      method: "POST",
      body: JSON.stringify(path ? { path } : {}),
    }),
  restoreCheckpoint: (projectId: string, taskId: string, path?: string) =>
    request<{ restored: { path: string; action: string }[] }>(`/api/agent/projects/${projectId}/checkpoints/${taskId}/restore`, {
      method: "POST",
      body: JSON.stringify(path ? { path } : {}),
    }),
  agentTasks: (projectId?: string, surface?: string, status?: string) => {
    const qs = new URLSearchParams();
    if (projectId) qs.set("project_id", projectId);
    if (surface) qs.set("surface", surface);
    if (status) qs.set("status", status);
    const q = qs.toString();
    return request<AgentTask[]>(`/api/agent/tasks${q ? `?${q}` : ""}`);
  },
  recordAgentTurn: (body: { task_id: string; text: string; conversation_id?: string }) =>
    request<{ conversation_id: string }>("/api/ai/conversations/agent-turn", { method: "POST", body: JSON.stringify(body) }),
  undoLastTurn: (id: string) => request<{ text: string }>(`/api/ai/conversations/${id}/undo-last`, { method: "POST", body: "{}" }),
  renameConversation: (id: string, title: string) =>
    request<{ id: string; title: string }>(`/api/ai/conversations/${id}`, { method: "PATCH", body: JSON.stringify({ title }) }),
  agentTask: (taskId: string) => request<AgentTask>(`/api/agent/tasks/${taskId}`),
  agentEvents: (taskId: string) => request<{ id: string; kind: string; payload: Record<string, unknown>; created_at: string }[]>(`/api/agent/tasks/${taskId}/events`),
  cancelTask: (taskId: string) => request<AgentTask>(`/api/agent/tasks/${taskId}/cancel`, { method: "POST", body: "{}" }),
  pauseTask: (taskId: string) => request<AgentTask>(`/api/agent/tasks/${taskId}/pause`, { method: "POST", body: "{}" }),
  resumeTask: (taskId: string) => request<AgentTask>(`/api/agent/tasks/${taskId}/resume`, { method: "POST", body: "{}" }),
  approveTask: (taskId: string, approved: boolean, note = "") =>
    request<AgentTask>(`/api/agent/tasks/${taskId}/approve`, { method: "POST", body: JSON.stringify({ approved, note }) }),
  cloudStatus: () => request<{
    cloud_execution: boolean;
    browser_independent: boolean;
    active_tasks: number;
    running_tasks: number;
    concurrent_limit: number;
    max_execution_seconds: number;
    note: string;
  }>("/api/agent/cloud"),
  taskArtifacts: (taskId: string) => request<{ task_id: string; files: string[]; path: string }>(`/api/agent/tasks/${taskId}/artifacts`),
  sandbox: () => request<Record<string, unknown>>("/api/agent/sandbox"),
  usage: () => request<Record<string, unknown>>("/api/billing/usage"),
  subscription: () => request<Record<string, unknown>>("/api/billing/subscription"),
  plans: () => request<{
    plans: Record<string, unknown>[];
    individuals?: Record<string, unknown>[];
    business?: Record<string, unknown>[];
    matrix?: Record<string, unknown>[];
    faq?: { q: string; a: string }[];
    notes?: string[];
    currency: string;
    billing_configured: boolean;
  }>("/api/billing/plans"),
  marketplaceCatalog: (kind?: string) => {
    const qs = kind ? `?kind=${encodeURIComponent(kind)}` : "";
    return request<{ items: Record<string, unknown>[] }>(`/api/marketplace/catalog${qs}`);
  },
  marketplaceInstalled: () => request<{ installed: string[] }>("/api/marketplace/installed"),
  marketplaceInstall: (plugin_id: string, project_id?: string) =>
    request<Record<string, unknown>>("/api/marketplace/install", {
      method: "POST",
      body: JSON.stringify({ plugin_id, project_id: project_id || null }),
    }),
  marketplaceUninstall: (plugin_id: string) =>
    request<Record<string, unknown>>("/api/marketplace/uninstall", { method: "POST", body: JSON.stringify({ plugin_id }) }),
  bundledSkills: () => request<{ skills: Record<string, unknown>[] }>("/api/marketplace/skills"),
  projectSkills: (projectId: string) =>
    request<{ skills: Record<string, unknown>[] }>(`/api/marketplace/projects/${projectId}/skills`),
  createProjectSkill: (projectId: string, name: string, content: string) =>
    request<Record<string, unknown>>(`/api/marketplace/projects/${projectId}/skills`, {
      method: "POST",
      body: JSON.stringify({ name, content }),
    }),
  projectRules: (projectId: string) =>
    request<{ path: string; content: string; exists: boolean }>(`/api/marketplace/projects/${projectId}/rules`),
  saveProjectRules: (projectId: string, content: string) =>
    request<{ ok: boolean; path: string }>(`/api/marketplace/projects/${projectId}/rules`, {
      method: "PUT",
      body: JSON.stringify({ content }),
    }),
  credits: () => request<import("./usage").UsageStatus>("/api/billing/credits"),
  creditTransactions: () => request<{ transactions: Record<string, unknown>[] }>("/api/billing/credits/transactions"),
  billingPortal: () => request<{ url: string }>("/api/billing/portal", { method: "POST" }),
  previewPlanChange: (plan: string, interval: "month" | "year") =>
    request<{ currency: string; due_today: number; credit: number; renews_at: number; next_billed_at: string | null }>(
      "/api/billing/subscription/change/preview", { method: "POST", body: JSON.stringify({ plan, interval }) }),
  changePlan: (plan: string, interval: "month" | "year") =>
    request<Record<string, unknown>>("/api/billing/subscription/change", { method: "POST", body: JSON.stringify({ plan, interval }) }),
  cancelPlan: () => request<{ ok: boolean; until: string | null }>("/api/billing/subscription/cancel", { method: "POST" }),
  resumePlan: () => request<{ ok: boolean }>("/api/billing/subscription/resume", { method: "POST" }),
  receipt: (transactionId: string) => request<{ url: string }>(`/api/billing/receipts/${encodeURIComponent(transactionId)}`),
  checkout: (plan: string, interval: "month" | "year" = "month") =>
    request<Record<string, unknown>>("/api/billing/checkout", { method: "POST", body: JSON.stringify({ plan, interval }) }),
  paddleConfig: () => request<{ environment: string; client_token: string }>("/api/billing/paddle-config"),
  buyExtraUsage: (usd: number) =>
    request<{ checkout_url: string; credits: number }>("/api/billing/extra-usage", { method: "POST", body: JSON.stringify({ usd }) }),
  githubStatus: () => request<Record<string, unknown>>("/api/github/status"),
  githubConnect: () => request<{ authorize_url: string }>("/api/github/connect"),
  githubRepos: () => request<{ repos: { full_name: string; default_branch: string; private: boolean }[] }>("/api/github/repos"),
  githubImport: (full_name: string, branch?: string) => {
    const qs = new URLSearchParams({ full_name });
    if (branch) qs.set("branch", branch);
    return request<{ project_id: string; imported_files: number }>(`/api/github/import?${qs}`, { method: "POST", body: "{}" });
  },
  githubClone: (repo: string, branch?: string) =>
    request<{ project_id: string; name: string; repo: string; branch: string; files?: number; existing: boolean }>(
      "/api/github/clone",
      { method: "POST", body: JSON.stringify({ repo, branch: branch || null }) },
    ),
  githubPublish: (projectId: string, title: string, body = "", branch?: string) =>
    request<{ url: string; number: number | null; branch: string; sha: string; updated: boolean; manual?: boolean }>(
      `/api/github/projects/${projectId}/publish`,
      { method: "POST", body: JSON.stringify({ title, body, branch: branch || null }) },
    ),
  bridgePair: () => request<{ code: string; expires_in: number }>("/api/bridge/pair", { method: "POST", body: "{}" }),
  bridgeStatus: (projectId: string) =>
    request<{ local: boolean; online: boolean; folder?: string; os?: string; path?: string }>(`/api/bridge/projects/${projectId}/status`),
  bridgeProjects: () => request<{ projects: { id: string; name: string; online: boolean }[] }>("/api/bridge/pending"),
  importFiles: (projectId: string, items: { file: File; path: string }[]) => {
    const form = new FormData();
    for (const it of items) { form.append("files", it.file, it.file.name); form.append("paths", it.path); }
    return request<{ written: number; skipped: number }>(`/api/projects/${projectId}/import`, { method: "POST", body: form });
  },
  githubCheckout: (projectId: string, branch: string) =>
    request<{ branch: string }>(`/api/github/projects/${projectId}/checkout`, { method: "POST", body: JSON.stringify({ branch }) }),
  steerTask: (taskId: string, text: string) =>
    request<{ ok: boolean }>(`/api/agent/tasks/${taskId}/steer`, { method: "POST", body: JSON.stringify({ text }) }),
  prChecks: (url: string) =>
    request<{ state: "pending" | "passing" | "failing" | "none"; failed: number; merged: boolean; pr_state: string;
      checks: { name: string; status: string; conclusion: string | null; url: string }[] }>("/api/github/pr/checks", { method: "POST", body: JSON.stringify({ url }) }),
  mergePr: (url: string, method: "merge" | "squash" | "rebase" = "merge") =>
    request<{ merged: boolean; already: boolean; number: number }>("/api/github/pr/merge", { method: "POST", body: JSON.stringify({ url, method }) }),
  fixChecks: (url: string, projectId: string) =>
    request<{ task_id: string; failed: number }>("/api/github/pr/fix-checks", { method: "POST", body: JSON.stringify({ url, project_id: projectId, model_id: "auto" }) }),
  shareConversation: (id: string) => request<{ token: string; path: string }>(`/api/ai/conversations/${id}/share`, { method: "POST", body: "{}" }),
  unshareConversation: (id: string) => request<{ ok: boolean }>(`/api/ai/conversations/${id}/share`, { method: "DELETE" }),
  sharedConversation: (token: string) =>
    request<{ title: string; created_at: string | null; messages: { role: string; content: string }[] }>(`/api/ai/shared/${encodeURIComponent(token)}`),
  ready: () => request<Record<string, unknown>>("/ready"),
  automations: () => request<{ automations: Record<string, unknown>[] }>("/api/automations"),
  createAutomation: (body: Record<string, unknown>) =>
    request<Record<string, unknown>>("/api/automations", { method: "POST", body: JSON.stringify(body) }),
  updateAutomation: (id: string, body: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/api/automations/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteAutomation: (id: string) =>
    request<{ ok: boolean }>(`/api/automations/${id}`, { method: "DELETE" }),
  runAutomation: (id: string, body?: { project_id?: string; model_id?: string }) =>
    request<{ ok: boolean; task_id: string; status: string; project_id: string }>(`/api/automations/${id}/run`, {
      method: "POST",
      body: JSON.stringify(body || {}),
    }),
  fireAutomations: (trigger: "on_open" | "schedule", projectId?: string) =>
    request<{ ok: boolean; fired: Record<string, unknown>[] }>("/api/automations/fire", {
      method: "POST",
      body: JSON.stringify({ trigger, project_id: projectId }),
    }),
  fleetStatus: () => request<Record<string, unknown>>("/api/fleet/status"),
  provisionSandbox: (projectId: string) =>
    request<{ id: string; status: string; container_id?: string }>("/api/fleet/sandboxes", {
      method: "POST",
      body: JSON.stringify({ project_id: projectId }),
    }),
  terminateSandbox: (id: string) => request<Record<string, unknown>>(`/api/fleet/sandboxes/${id}`, { method: "DELETE" }),
  createPtySession: (body: { project_id: string; cols?: number; rows?: number; sandbox_id?: string; shell?: string }) =>
    request<{ id: string; mode: string; ws_path: string; cols: number; rows: number }>("/api/pty/sessions", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  deletePtySession: (id: string) => request<{ ok: boolean }>(`/api/pty/sessions/${id}`, { method: "DELETE" }),
  listPtySessions: () => request<{ sessions: { id: string; mode: string; alive: boolean; project_id: string }[] }>("/api/pty/sessions"),
  lspServers: () => request<{ available: Record<string, boolean> }>("/api/lsp/servers"),
  startLspSession: (body: { project_id: string; language_id: string; path?: string; client_init?: boolean }) =>
    request<{ id: string; language_id: string; ws_path: string }>("/api/lsp/sessions", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  stopLspSession: (id: string) => request<{ ok: boolean }>(`/api/lsp/sessions/${id}`, { method: "DELETE" }),
  debugAdapters: () => request<{ available: Record<string, boolean> }>("/api/debug/adapters"),
  startDebugSession: (body: { project_id: string; adapter: string; program: string; args?: string[] }) =>
    request<{ id: string; adapter: string; ws_path: string }>("/api/debug/sessions", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  setDebugBreakpoints: (sessionId: string, path: string, lines: number[]) =>
    request<{ ok: boolean }>(`/api/debug/sessions/${sessionId}/breakpoints`, {
      method: "POST",
      body: JSON.stringify({ path, lines }),
    }),
  debugCommand: (sessionId: string, command: string, arguments_: Record<string, unknown> = {}) =>
    request<{ ok: boolean; seq: number }>(`/api/debug/sessions/${sessionId}/command`, {
      method: "POST",
      body: JSON.stringify({ command, arguments: arguments_ }),
    }),
  stopDebugSession: (id: string) => request<{ ok: boolean }>(`/api/debug/sessions/${id}`, { method: "DELETE" }),
  extensionCatalog: (q = "") =>
    request<{ items: Record<string, unknown>[] }>(`/api/extensions/catalog${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  extensionsInstalled: () =>
    request<{ extensions: Record<string, unknown>[]; runtime: Record<string, unknown> }>("/api/extensions/installed"),
  installExtension: (extension_id: string) =>
    request<Record<string, unknown>>("/api/extensions/install", {
      method: "POST",
      body: JSON.stringify({ extension_id }),
    }),
  uninstallExtension: (extension_id: string) =>
    request<Record<string, unknown>>("/api/extensions/uninstall", {
      method: "POST",
      body: JSON.stringify({ extension_id }),
    }),
  /** Open VSX, the open VS Code extension marketplace (themes, snippets and file types work in Saker). */
  vsxSearch: (q = "") =>
    request<{ items: MarketplaceItem[] }>(`/api/extensions/marketplace${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  vsxInstall: (extension_id: string) =>
    request<Record<string, unknown>>("/api/extensions/marketplace/install", { method: "POST", body: JSON.stringify({ extension_id }) }),
  enableExtension: (extension_id: string, enabled: boolean) =>
    request<Record<string, unknown>>("/api/extensions/enable", {
      method: "POST",
      body: JSON.stringify({ extension_id, enabled }),
    }),
  githubCommit: (projectId: string, message: string, paths?: string[], branch?: string) =>
    request<{ ok: boolean; sha: string; branch: string; url: string }>(`/api/github/projects/${projectId}/commit`, {
      method: "POST",
      body: JSON.stringify({ message, paths, branch }),
    }),
  githubBranches: (projectId: string) =>
    request<{ branches: { name: string; sha?: string }[]; current?: string }>(`/api/github/projects/${projectId}/branches`),
  githubCreateBranch: (projectId: string, name: string, from_branch?: string) =>
    request<{ ok: boolean; name: string }>(`/api/github/projects/${projectId}/branches`, {
      method: "POST",
      body: JSON.stringify({ name, from_branch }),
    }),
  githubIssues: (projectId: string, state = "open") =>
    request<{ issues: { number: number; title: string; state: string; url?: string }[] }>(
      `/api/github/projects/${projectId}/issues?state=${encodeURIComponent(state)}`,
    ),
  githubCreateIssue: (projectId: string, title: string, body = "") =>
    request<{ number: number; url?: string }>(`/api/github/projects/${projectId}/issues`, {
      method: "POST",
      body: JSON.stringify({ title, body }),
    }),
  billingHistory: () => request<{ events: Record<string, unknown>[] }>("/api/billing/history"),
  billingSubscription: () => request<Record<string, unknown>>("/api/billing/subscription"),
  getPreferences: () => request<{ data: Record<string, unknown>; email_available?: boolean }>("/api/preferences"),
  providerKeys: () => request<{ keys: ProviderKey[] }>("/api/provider-keys"),
  saveProviderKey: (provider: string, key: string) =>
    request<{ keys: ProviderKey[] }>(`/api/provider-keys/${encodeURIComponent(provider)}`, { method: "PUT", body: JSON.stringify({ key }) }),
  deleteProviderKey: (provider: string) =>
    request<{ keys: ProviderKey[] }>(`/api/provider-keys/${encodeURIComponent(provider)}`, { method: "DELETE" }),
  putPreferences: (data: Record<string, unknown>) =>
    request<{ data: Record<string, unknown> }>("/api/preferences", {
      method: "PUT",
      body: JSON.stringify({ data }),
    }),
  organizations: () => request<{ organizations: { id: string; name: string; role: string; seat_limit: number; status?: "active" | "invited" }[] }>("/api/organizations"),
  acceptOrganization: (id: string) => request<{ ok: boolean }>(`/api/organizations/${id}/accept`, { method: "POST", body: "{}" }),
  declineOrganization: (id: string) => request<{ ok: boolean }>(`/api/organizations/${id}/decline`, { method: "POST", body: "{}" }),
  securityCenter: (id: string) => request<SecurityCenterData>(`/api/organizations/${id}/security`),
  createOrganization: (name: string) =>
    request<{ id: string; name: string; role: string; seat_limit: number }>("/api/organizations", {
      method: "POST",
      body: JSON.stringify({ name }),
    }),
  organizationMembers: (id: string) =>
    request<{ members: { email: string; role: string; status: string }[] }>(`/api/organizations/${id}/members`),
  addOrganizationMember: (id: string, email: string, role = "member") =>
    request<{ ok: boolean; member: string; role: string }>(`/api/organizations/${id}/members`, {
      method: "POST",
      body: JSON.stringify({ email, role }),
    }),
  organizationSettings: (id: string, body: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/api/organizations/${id}/settings`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  githubCreatePr: (projectId: string, title: string, body = "", head?: string, base?: string) => {
    const qs = new URLSearchParams({ title, body });
    if (head) qs.set("head", head);
    if (base) qs.set("base", base);
    return request<{ number: number; url?: string; state?: string }>(
      `/api/github/projects/${projectId}/pull-request?${qs}`,
      { method: "POST", body: "{}" },
    );
  },
};

export type FindQuery = { query: string; case?: boolean; word?: boolean; regex?: boolean; include?: string; exclude?: string };
export type FindHit = { path: string; line: number; col?: number; length?: number; snippet: string; at?: number };
export type GitChange = { path: string; status: string; staged: boolean; from?: string };
export type GitStatus = {
  is_repo: boolean; branch: string | null; staged: string[]; unstaged: string[]; untracked: string[]; conflicts: string[]; changes: GitChange[];
  upstream: string | null; ahead: number; behind: number; remote: boolean; clean: boolean;
};
export type GitCommit = { sha: string; author: string; when: string; subject: string };
export type GitBlame = { lines: string[]; commits: Record<string, { sha: string; author?: string; time?: number; subject?: string }> };
