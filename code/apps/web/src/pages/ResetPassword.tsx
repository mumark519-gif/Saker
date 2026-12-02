import AuthAside from "../components/AuthAside";
import { FormEvent, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../lib/api";

export default function ResetPassword() {
  const [params] = useSearchParams();
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    if (password !== confirm) {
      setError("The two passwords don't match.");
      return;
    }
    const token = params.get("token") || "";
    if (!token) {
      setError("This reset link is incomplete. Request a new one from the sign-in page.");
      return;
    }
    try {
      await api.passwordResetConfirm(token, password);
      setDone(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Password reset failed");
    }
  }

  return (
    <div className="auth-screen">
      <div className="auth-panel">
        <Link className="brand" to="/">Saker <span>Code</span></Link>
        <h1>Choose a new password</h1>
        {done ? (
          <>
            <p>Your password is updated and you've been signed out everywhere else.</p>
            <Link to="/login"><button className="primary" type="button">Sign in</button></Link>
          </>
        ) : (
          <form className="form-stack" onSubmit={submit}>
            <label><span>New password</span><input type="password" minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} required /></label>
            <label><span>Confirm password</span><input type="password" minLength={8} value={confirm} onChange={(e) => setConfirm(e.target.value)} required /></label>
            {error && <div className="error">{error}</div>}
            <button className="primary" type="submit">Save new password</button>
          </form>
        )}
      </div>
      <AuthAside />
    </div>
  );
}
