import { FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import AuthAside from "../components/AuthAside";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";

export default function Login() {
  const nav = useNavigate();
  const { refresh } = useAuth();
  const [email, setEmail] = useState("");
  const [resetOpen, setResetOpen] = useState(false);
  const [resetSent, setResetSent] = useState(false);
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
        <p className="muted">Sign in to your agents, projects and Saker Editor.</p>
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
        {resetOpen && (
          <form className="form-stack auth-reset" onSubmit={(e) => {
            e.preventDefault();
            if (!email.trim()) return;
            void api.passwordResetRequest(email.trim()).catch(() => undefined).finally(() => setResetSent(true));
          }}>
            {resetSent ? (
              <p className="muted" role="status">If an account exists for {email}, we've sent a link to reset your password. It expires in 2 hours.</p>
            ) : (
              <>
                <p className="muted">Enter your email above and we'll send you a link to reset your password.</p>
                <button type="submit" className="ghost" disabled={!email.trim()}>Send reset link</button>
              </>
            )}
          </form>
        )}
        <p className="muted auth-foot">
          <button type="button" className="auth-link" onClick={() => { setResetOpen((v) => !v); setResetSent(false); }}>Forgot password?</button>
          {" · "}
          No account? <Link to="/signup">Create one</Link>
          {" · "}
          <Link to="/pricing">View plans</Link>
        </p>
      </div>
      <AuthAside />
    </div>
  );
}
