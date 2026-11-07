import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

function apiOrigin(value: string): string {
  try { const url = new URL(value); if (!url.username && !url.password && url.pathname === "/" && !url.search && !url.hash &&
    (url.protocol === "https:" || (url.protocol === "http:" && ["localhost", "127.0.0.1"].includes(url.hostname)))) return url.origin;
  } catch { /* invalid URL */ }
  return "";
}
const API = apiOrigin(import.meta.env.VITE_FALCON_API_URL || "http://localhost:8000");
class ApiError extends Error { constructor(message: string, readonly status: number) { super(message); } }
type Hub = { id: string; name: string };
type Approval = { id: string; step_id: string; scope_hash: string; risk_level: number; status: string };
type Step = { id: string; title: string; status: string; approval_required: boolean; input?: Record<string, unknown>; capability?: string | null };
type Run = { id: string; project_id: string; title: string; goal: string; status: string; error?: string | null;
  proof_available: boolean; updated_at?: string; steps?: Step[]; approvals?: Approval[] };
type Login = { access_token?: string; mfa_required?: boolean; mfa_challenge?: string };

async function api<T>(path: string, token: string | null, options: RequestInit = {}): Promise<T> {
  if (!API) throw new Error("Configure a valid HTTPS Falcon API origin.");
  const response = await fetch(`${API}${path}`, { ...options, headers: {
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(options.body ? { "Content-Type": "application/json" } : {}), ...options.headers,
  } });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try { const body = await response.json(); message = String(body.detail || message); } catch { /* status is retained */ }
    throw new ApiError(message, response.status);
  }
  return response.json();
}

function App() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [mfaCode, setMfaCode] = useState("");
  const [challenge, setChallenge] = useState<string | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [hubs, setHubs] = useState<Hub[]>([]);
  const [hubId, setHubId] = useState("");
  const [runs, setRuns] = useState<Run[]>([]);
  const [selected, setSelected] = useState<Run | null>(null);
  const [proof, setProof] = useState<Record<string, unknown> | null>(null);
  const [goal, setGoal] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  function handleError(cause: unknown) {
    if (cause instanceof ApiError && cause.status === 401) {
      setToken(null); setRuns([]); setSelected(null); setProof(null);
      setError("Falcon session expired or was revoked. Sign in again.");
    } else setError(String(cause));
  }

  async function signOut() {
    let serverFailed = false;
    try { if (token) await api<{ message: string }>("/account/logout", token, { method: "POST" }); }
    catch { serverFailed = true; }
    setToken(null); setRuns([]); setSelected(null); setProof(null);
    if (serverFailed) setError("Local session cleared, but server revocation could not be confirmed. Review sessions in Falcon Settings.");
  }

  async function refresh(accessToken = token, selectedId = selected?.id) {
    if (!accessToken) return;
    const [projects, jobs] = await Promise.all([
      api<Hub[]>("/projects", accessToken), api<{ jobs: Run[] }>("/work/jobs", accessToken),
    ]);
    setHubs(projects); setHubId(current => current || projects[0]?.id || ""); setRuns(jobs.jobs);
    if (selectedId) setSelected(await api<Run>(`/work/jobs/${encodeURIComponent(selectedId)}`, accessToken));
  }

  useEffect(() => {
    if (!token) return;
    void refresh(token).catch(handleError);
    const timer = window.setInterval(() => void refresh(token).catch(handleError), 10000);
    return () => window.clearInterval(timer);
  }, [token, selected?.id]);

  async function signIn(event: React.FormEvent) {
    event.preventDefault(); setBusy(true); setError("");
    try {
      const response = await fetch(`${API}/login`, { method: "POST",
        body: new URLSearchParams({ username, password }),
        headers: { "Content-Type": "application/x-www-form-urlencoded" } });
      const data: Login & { detail?: string } = await response.json();
      if (!response.ok) throw new Error(data.detail || `Sign-in failed (${response.status})`);
      if (data.mfa_required && data.mfa_challenge) { setChallenge(data.mfa_challenge); return; }
      if (!data.access_token) throw new Error("Sign-in returned no session token");
      setToken(data.access_token); setPassword("");
    } catch (cause) { handleError(cause); }
    finally { setBusy(false); }
  }

  async function verifyMfa(event: React.FormEvent) {
    event.preventDefault(); if (!challenge) return;
    setBusy(true); setError("");
    try {
      const data = await api<Login>("/account/mfa/login", null, { method: "POST",
        body: JSON.stringify({ challenge_token: challenge, code: mfaCode }) });
      if (!data.access_token) throw new Error("MFA verification returned no session token");
      setToken(data.access_token); setChallenge(null); setMfaCode(""); setPassword("");
    } catch (cause) { handleError(cause); }
    finally { setBusy(false); }
  }

  async function openRun(id: string) {
    if (!token) return;
    setBusy(true); setError(""); setProof(null);
    try { setSelected(await api<Run>(`/work/jobs/${encodeURIComponent(id)}`, token)); }
    catch (cause) { handleError(cause); }
    finally { setBusy(false); }
  }

  async function createRun(event: React.FormEvent) {
    event.preventDefault(); if (!token || !hubId || goal.trim().length < 10) return;
    setBusy(true); setError("");
    try {
      const job = await api<Run>("/work/jobs", token, { method: "POST",
        body: JSON.stringify({ project_id: hubId, goal: goal.trim(), kind: "general" }) });
      setGoal(""); await refresh(token, job.id);
    } catch (cause) { handleError(cause); }
    finally { setBusy(false); }
  }

  async function runAction(action: "run" | "resume" | "cancel") {
    if (!token || !selected) return;
    setBusy(true); setError("");
    try { await api<Run>(`/work/jobs/${encodeURIComponent(selected.id)}/${action}`, token, { method: "POST" }); await refresh(token); }
    catch (cause) { handleError(cause); }
    finally { setBusy(false); }
  }

  async function decide(approval: Approval, decision: "approve" | "reject") {
    if (!token || !selected) return;
    const step = selected.steps?.find(item => item.id === approval.step_id);
    if (!step || !step.input) { setError("Exact step input is unavailable; review this Decision in Falcon web."); return; }
    const inputText = JSON.stringify(step.input);
    if (inputText.length > 2000) { setError("Step input is too large for a safe desktop confirmation. Review this Decision in Falcon web."); return; }
    if (!window.confirm(`${decision === "approve" ? "Approve" : "Reject"} this scoped step?\n\nRun: ${selected.title}\nStep: ${step.title}\nCapability: ${step.capability || "unspecified"}\nRisk: ${approval.risk_level}\nInput: ${inputText}\nScope: ${approval.scope_hash}`)) return;
    setBusy(true); setError("");
    try { await api(`/work/jobs/${encodeURIComponent(selected.id)}/steps/${encodeURIComponent(approval.step_id)}/${decision}`, token,
      { method: "POST", body: JSON.stringify({ scope_hash: approval.scope_hash }) }); await refresh(token); }
    catch (cause) { handleError(cause); }
    finally { setBusy(false); }
  }

  return <main><header><div><small>FALCON DESKTOP</small><h1>Work continuity</h1></div>
    {token && <button onClick={() => void signOut()}>Sign out</button>}</header>
    {error && <p className="error" role="alert">{error}</p>}
    {!API && <p className="error">Configure VITE_FALCON_API_URL with an HTTPS Falcon API origin.</p>}
    {!token ? <section className="login"><h2>Sign in to Falcon</h2>
      {challenge ? <form onSubmit={event => void verifyMfa(event)}><label>MFA or recovery code
        <input value={mfaCode} onChange={event => setMfaCode(event.target.value)} autoComplete="one-time-code" /></label>
        <button disabled={busy || mfaCode.length < 6}>Verify</button></form>
      : <form onSubmit={event => void signIn(event)}><label>Username<input value={username} onChange={event => setUsername(event.target.value)} autoComplete="username" /></label>
        <label>Password<input type="password" value={password} onChange={event => setPassword(event.target.value)} autoComplete="current-password" /></label>
        <button disabled={busy || !username || !password}>Sign in</button></form>}
      <p>Session credentials stay in window memory and clear on sign-out or reload.</p></section>
    : <div className="layout"><section><div className="section-head"><h2>Runs</h2><button disabled={busy} onClick={() => void refresh().catch(handleError)}>Refresh</button></div>
      <form onSubmit={event => void createRun(event)}><label>Hub<select value={hubId} onChange={event => setHubId(event.target.value)}>
        {hubs.map(hub => <option value={hub.id} key={hub.id}>{hub.name}</option>)}</select></label>
        {!hubs.length && <p>Create a Hub in Falcon web before starting a Run.</p>}
        <label>Outcome<textarea value={goal} onChange={event => setGoal(event.target.value)} placeholder="What outcome should Falcon own?" /></label>
        <button disabled={busy || !hubId || goal.trim().length < 10}>Create Run</button></form>
      <ul className="runs">{runs.map(run => <li key={run.id}><button onClick={() => void openRun(run.id)}><strong>{run.title}</strong><span>{run.status} · {hubs.find(hub => hub.id === run.project_id)?.name || "Hub"}</span></button></li>)}</ul>
      {!runs.length && <p>No Runs yet.</p>}</section><section className="detail">{selected ? <>
        <div className="section-head"><h2>{selected.title}</h2><span className="status">{selected.status}</span></div>
        <p>{selected.goal}</p><p>Updated {selected.updated_at ? new Date(selected.updated_at).toLocaleString() : "unknown"}</p>
        {selected.error && <p className="error">{selected.error}</p>}
        <div className="actions">{selected.status === "pending" && <button disabled={busy} onClick={() => void runAction("run")}>Start Run</button>}
          {["paused", "blocked", "failed"].includes(selected.status) && <button disabled={busy} onClick={() => void runAction("resume")}>Resume</button>}
          {!["completed", "cancelled"].includes(selected.status) && <button disabled={busy} onClick={() => void runAction("cancel")}>Cancel</button>}</div>
        <h3>Steps</h3>{selected.steps?.length ? <ol>{selected.steps.map(step => <li key={step.id}>{step.title} · {step.status} {step.approval_required && "· decision required"}</li>)}</ol> : <p>No persisted steps yet.</p>}
        <h3>Decisions</h3>{selected.approvals?.filter(item => item.status === "pending").map(item => <article key={item.id}>
          <p>Step: {selected.steps?.find(step => step.id === item.step_id)?.title || item.step_id}</p>
          <p>Risk tier: {item.risk_level} · scope: <code>{item.scope_hash}</code></p>
          <pre>{JSON.stringify(selected.steps?.find(step => step.id === item.step_id)?.input || {}, null, 2)}</pre>
          <button disabled={busy || !selected.steps?.find(step => step.id === item.step_id)?.input} onClick={() => void decide(item, "approve")}>Approve scoped step</button>
          <button disabled={busy} onClick={() => void decide(item, "reject")}>Reject</button></article>)}
        <h3>Proof</h3>{selected.proof_available ? <><button disabled={busy} onClick={() => void api<Record<string, unknown>>(`/work/jobs/${selected.id}/proof`, token).then(setProof).catch(handleError)}>Load Proof</button>
          {proof && <pre>{JSON.stringify(proof, null, 2)}</pre>}</> : <p>No verified Proof is available yet.</p>}
      </> : <p>Select a Run to inspect its persisted state.</p>}</section></div>}
  </main>;
}

createRoot(document.getElementById("root")!).render(<App />);
