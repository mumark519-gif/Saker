// Saker Work core API client: authentication and the shared request helper.
// Product calls live next to their screens (see src/work/api.ts).
import { withStoreApp } from "./storeApp";
import { expireCurrentSession } from "./authExpiration";

const BASE = (import.meta as any).env?.VITE_API_URL || "/api/v1";
const TOKEN_KEY = "falcon_token";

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

const DAY_MS = 24 * 60 * 60 * 1000;

function tokenExpiresAt(token: string): number | null {
  try {
    const part = token.split(".")[1];
    const payload = JSON.parse(atob(part.replace(/-/g, "+").replace(/_/g, "/")));
    return typeof payload.exp === "number" ? payload.exp * 1000 : null;
  } catch {
    return null;
  }
}

// Stay signed in like Claude: a sign-in lasts 30 days and is swapped for a fresh one
// at most twice a day while you use Saker, so people who keep using it never sign in again.
let renewing: Promise<void> | null = null;
export function renewSessionIfDue(): Promise<void> {
  const token = getToken();
  if (!token || token.startsWith("falcon_")) return Promise.resolve();
  const expiresAt = tokenExpiresAt(token);
  if (expiresAt === null || expiresAt - Date.now() > 29.5 * DAY_MS) return Promise.resolve();
  renewing ??= fetch(`${BASE}/session/renew`, { method: "POST", headers: { Authorization: `Bearer ${token}` } })
    .then(async res => {
      if (!res.ok) return;
      const data = await res.json().catch(() => null);
      // Another tab may have signed out or renewed meanwhile; only replace the sign-in we renewed.
      if (data?.access_token && getToken() === token) setToken(data.access_token);
    })
    .catch(() => undefined)
    .finally(() => { renewing = null; });
  return renewing;
}

export function logout(): void {
  // Revoke the session on the server too, then forget it here.
  const token = getToken();
  if (token) {
    void fetch(`${BASE}/account/logout`, { method: "POST", headers: { Authorization: `Bearer ${token}` }, keepalive: true }).catch(() => undefined);
  }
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

  let res = await fetch(`${BASE}${path}`, {
    ...init,
    headers,
  });

  // A busy server answers 429. Reads are safe to repeat, so wait as asked and try again
  // (twice at most) instead of showing "rate limit" errors on screen.
  const method = (init.method || "GET").toUpperCase();
  for (let attempt = 0; res.status === 429 && method === "GET" && attempt < 2; attempt++) {
    const wait = Math.min(8, Math.max(1, Number(res.headers.get("Retry-After")) || 2));
    await new Promise(done => setTimeout(done, wait * 1000));
    res = await fetch(`${BASE}${path}`, { ...init, headers });
  }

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
): Promise<{access_token?:string;token_type?:string;mfa_required?:boolean;mfa_challenge?:string;email_verification_required?:boolean}> {
  const form = new URLSearchParams();

  form.set("username", username);
  form.set("password", password);

  const res = await request("/login", {
    method: "POST",
    body: form,
  });

  const data = await res.json();

  if (data?.email_verification_required) {
    return { email_verification_required: true };
  }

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

export async function exchangeSocialTicket(ticket: string): Promise<{access_token?:string;mfa_required?:boolean;mfa_challenge?:string;new_account?:boolean}> {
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

export const workRequest = request;

/** Upload with progress (videos can be hundreds of MB). Resolves with the parsed JSON reply. */
export function uploadWithProgress<T>(path: string, form: FormData, onProgress?: (fraction: number) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${BASE}${path}`);
    const token = getToken();
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress?.(e.loaded / e.total); };
    xhr.onload = () => {
      let body: unknown = null;
      try { body = JSON.parse(xhr.responseText); } catch { /* not JSON */ }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as T);
      else reject(new Error((body as { detail?: string } | null)?.detail || (xhr.status === 413 ? "That file is too large." : "Upload failed")));
    };
    xhr.onerror = () => reject(new Error("Upload failed. Check your connection and try again."));
    xhr.send(form);
  });
}

// One Saker sign-in: open Saker Code already signed in, or finish a sign-in that started there.
export async function handoffToCode(next = "/app"): Promise<string> {
  const data = await (await request("/account/handoff/code", { method: "POST", body: JSON.stringify({ next }) })).json();
  return withStoreApp(String(data.url));
}

export async function exchangeHandoff(token: string): Promise<{ access_token?: string; mfa_required?: boolean; mfa_challenge?: string }> {
  const data = await (await request("/account/handoff/exchange", { method: "POST", body: JSON.stringify({ token }) })).json();
  if (data.access_token) setToken(data.access_token);
  return data;
}

export async function requestPasswordReset(usernameOrEmail: string): Promise<{ message: string }> {
  return (await request(`/account/request-password-reset?username=${encodeURIComponent(usernameOrEmail)}`, { method: "POST" })).json();
}

/** Email a 6-digit sign-in code (works for new and existing accounts). */
export async function requestEmailCode(email: string): Promise<{ sent: boolean; delivery: string; code?: string }> {
  return (await request("/account/email-code", { method: "POST", body: JSON.stringify({ email }) })).json();
}

/** Sign in with the emailed code. Creates the account the first time. */
export async function verifyEmailCode(email: string, code: string): Promise<{ access_token?: string; mfa_required?: boolean; mfa_challenge?: string; new_account?: boolean }> {
  const data = await (await request("/account/email-code/verify", { method: "POST", body: JSON.stringify({ email, code }) })).json();
  if (data?.access_token) setToken(data.access_token);
  return data;
}

export async function resetPassword(token: string, newPassword: string): Promise<{ message: string }> {
  return (await request("/account/reset-password", { method: "POST", body: JSON.stringify({ token, new_password: newPassword }) })).json();
}

/** A WebSocket address for an API path (same server as the API, ws:// or wss://). */
export function socketUrl(path: string): string {
  const base = BASE.startsWith("http") ? BASE : `${window.location.origin}${BASE}`;
  return base.replace(/^http/, "ws") + path;
}
