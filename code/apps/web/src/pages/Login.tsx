import { FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";

export default function Login() {
  const nav = useNavigate();
  const { refresh } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      await api.login({ email, password });
      await refresh();
      nav("/app");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-screen">
      <div className="auth-panel">
        <Link className="brand" to="/">Saker <span>Code</span></Link>
        <h1>Welcome back</h1>
        <p className="muted">Sign in to Agent, IDE, usage, and cloud tasks on this account.</p>
        <form className="form-stack" onSubmit={onSubmit}>
          <label>
            <span>Work email</span>
            <input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          </label>
          <label>
            <span>Password</span>
            <input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
          </label>
          {error && <div className="error">{error}</div>}
          <button className="primary" type="submit" disabled={busy}>{busy ? "Signing in…" : "Continue"}</button>
        </form>
        <p className="muted auth-foot">
          <button type="button" className="ghost" onClick={() => {
            const email = window.prompt("Enter your account email");
            if (email) void api.passwordResetRequest(email).catch(() => undefined);
          }}>Forgot password</button>
          {" · "}
          No account? <Link to="/signup">Create one</Link>
          {" · "}
          <Link to="/pricing">View plans</Link>
        </p>
      </div>
      <aside className="auth-aside">
        <h2>Agents that keep working after you leave</h2>
        <p>Hand an agent a task, close your laptop, and come back to a change that passed your tests.</p>
        <ul>
          <li>Changes proven with your test suite</li>
          <li>Models from Anthropic, OpenAI, Google and xAI</li>
          <li>Skills, extensions and MCP servers</li>
        </ul>
      </aside>
    </div>
  );
}
