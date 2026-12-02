import { usePageTitle } from "../lib/pageTitle";
import { FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";

export default function Signup() {
  usePageTitle("/signup");
  const nav = useNavigate();
  const { refresh } = useAuth();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [audience, setAudience] = useState<"individual" | "business">("individual");
  const [accepted, setAccepted] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    if (!accepted) {
      setError("Accept Terms and Privacy to continue");
      return;
    }
    setBusy(true);
    try {
      await api.register({ name, email, password });
      await refresh();
      nav(audience === "business" ? "/app/settings/plans" : "/app");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Signup failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-screen">
      <div className="auth-panel">
        <Link className="brand" to="/">Saker <span>Code</span></Link>
        <h1>Create your Saker Code account</h1>
        <p className="muted">Free plan includes limited Agent, IDE, skills, and credit wallet. Upgrade when billing is configured.</p>
        <div className="cta-row">
          <button type="button" className={audience === "individual" ? "primary" : ""} onClick={() => setAudience("individual")}>Individual</button>
          <button type="button" className={audience === "business" ? "primary" : ""} onClick={() => setAudience("business")}>Business</button>
        </div>
        <form className="form-stack" onSubmit={onSubmit}>
          <label>
            <span>Name</span>
            <input value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" />
          </label>
          <label>
            <span>Work email</span>
            <input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          </label>
          <label>
            <span>Password (min 8)</span>
            <input type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8} />
          </label>
          <label className="check-row">
            <input type="checkbox" checked={accepted} onChange={(e) => setAccepted(e.target.checked)} />
            <span>I agree to the <Link to="/terms">Terms</Link> and <Link to="/privacy">Privacy</Link> policy.</span>
          </label>
          {error && <div className="error">{error}</div>}
          <button className="primary" type="submit" disabled={busy}>{busy ? "Creating…" : "Create account"}</button>
        </form>
        <p className="muted auth-foot">
          Already have an account? <Link to="/login">Log in</Link>
        </p>
      </div>
      <aside className="auth-aside">
        <h2>{audience === "business" ? "Built for engineering orgs" : "Built for shipping developers"}</h2>
        <p>
          {audience === "business"
            ? "Team and Enterprise add seats, an admin console, shared skills and spend controls."
            : "Pro and Max add more credits, cloud agents, GitHub and every model we offer."}
        </p>
        <Link to="/pricing">Compare plans</Link>
      </aside>
    </div>
  );
}
