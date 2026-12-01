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
      setError("Passwords do not match");
      return;
    }
    const token = params.get("token") || "";
    if (!token) {
      setError("Reset token is missing.");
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
        <h1>Reset password</h1>
        {done ? (
          <>
            <p>Password updated. Existing sessions were revoked.</p>
            <Link to="/login"><button className="primary" type="button">Log in</button></Link>
          </>
        ) : (
          <form className="form-stack" onSubmit={submit}>
            <label><span>New password</span><input type="password" minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} required /></label>
            <label><span>Confirm password</span><input type="password" minLength={8} value={confirm} onChange={(e) => setConfirm(e.target.value)} required /></label>
            {error && <div className="error">{error}</div>}
            <button className="primary" type="submit">Reset password</button>
          </form>
        )}
      </div>
    </div>
  );
}
