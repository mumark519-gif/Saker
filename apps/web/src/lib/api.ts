const API_BASE = import.meta.env.VITE_API_URL || "";

let csrfToken = localStorage.getItem("kernel_csrf") || "";

export function setCsrf(token: string) {
  csrfToken = token;
  localStorage.setItem("kernel_csrf", token);
}

export function getCsrf() {
  return csrfToken;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers || {});
  if (!headers.has("Content-Type") && init.body) headers.set("Content-Type", "application/json");
  if (csrfToken) headers.set("X-CSRF-Token", csrfToken);
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    credentials: "include",
  });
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
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export type User = {
  id: string;
  email: string;
  name: string;
  email_verified: boolean;
  plan: string;
};

export type Project = {
  id: string;
  name: string;
  description: string;
  default_branch: string;
  github_repo: string | null;
  github_branch: string | null;
  created_at: string;
};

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

export const api = {
  register: (body: { email: string; password: string; name: string }) =>
    request<User>("/api/auth/register", { method: "POST", body: JSON.stringify(body) }),
  login: (body: { email: string; password: string }) =>
    request<User>("/api/auth/login", { method: "POST", body: JSON.stringify(body) }),
  logout: () => request<{ ok: boolean }>("/api/auth/logout", { method: "POST", body: "{}" }),
  me: () => request<User>("/api/auth/me"),
  csrf: () => request<{ csrf_token: string }>("/api/auth/csrf"),
  projects: () => request<Project[]>("/api/projects"),
  createProject: (body: { name: string; description?: string }) =>
    request<Project>("/api/projects", { method: "POST", body: JSON.stringify(body) }),
  project: (id: string) => request<Project>(`/api/projects/${id}`),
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
  deletePath: (projectId: string, path: string) =>
    request<{ ok: boolean }>(`/api/projects/${projectId}/files/content?path=${encodeURIComponent(path)}`, {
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
  models: () => request<{ models: { id: string; name: string; provider: string; configured: boolean; roles: string[] }[] }>("/api/ai/models"),
  chat: (body: Record<string, unknown>) => request<{ content: string; conversation_id: string; model_id: string }>("/api/ai/chat", { method: "POST", body: JSON.stringify(body) }),
  inlineEdit: (body: Record<string, unknown>) =>
    request<{ path: string; proposed: string; diff: string; applied: boolean; model_id: string }>("/api/ai/inline-edit", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  createAgentTask: (body: Record<string, unknown>) =>
    request<AgentTask>("/api/agent/tasks", { method: "POST", body: JSON.stringify(body) }),
  checkpoints: (projectId: string) =>
    request<{ checkpoints: { task_id: string; files?: string[]; updated_at?: string }[] }>(`/api/agent/projects/${projectId}/checkpoints`),
  restoreCheckpoint: (projectId: string, taskId: string) =>
    request<{ restored: { path: string; action: string }[] }>(`/api/agent/projects/${projectId}/checkpoints/${taskId}/restore`, {
      method: "POST",
      body: "{}",
    }),
  agentTasks: (projectId?: string, surface?: string, status?: string) => {
    const qs = new URLSearchParams();
    if (projectId) qs.set("project_id", projectId);
    if (surface) qs.set("surface", surface);
    if (status) qs.set("status", status);
    const q = qs.toString();
    return request<AgentTask[]>(`/api/agent/tasks${q ? `?${q}` : ""}`);
  },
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
  marketplaceInstall: (plugin_id: string) =>
    request<Record<string, unknown>>("/api/marketplace/install", { method: "POST", body: JSON.stringify({ plugin_id }) }),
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
  credits: () => request<{ balance: number; monthly_grant: number; plan: string; period_end?: string | null }>("/api/billing/credits"),
  creditTransactions: () => request<{ transactions: Record<string, unknown>[] }>("/api/billing/credits/transactions"),
  checkout: (plan: string) => request<Record<string, unknown>>("/api/billing/checkout", { method: "POST", body: JSON.stringify({ plan }) }),
  githubStatus: () => request<Record<string, unknown>>("/api/github/status"),
  githubConnect: () => request<{ authorize_url: string }>("/api/github/connect"),
  githubRepos: () => request<{ repos: { full_name: string; default_branch: string; private: boolean }[] }>("/api/github/repos"),
  githubImport: (full_name: string, branch?: string) => {
    const qs = new URLSearchParams({ full_name });
    if (branch) qs.set("branch", branch);
    return request<{ project_id: string; imported_files: number }>(`/api/github/import?${qs}`, { method: "POST", body: "{}" });
  },
  ready: () => request<Record<string, unknown>>("/ready"),
};
