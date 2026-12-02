import AuthAside from "../components/AuthAside";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../lib/api";

export default function VerifyEmail() {
  const [params] = useSearchParams();
  const [status, setStatus] = useState<"working" | "ok" | "error">("working");
  const [error, setError] = useState("");

  useEffect(() => {
    const token = params.get("token") || "";
    if (!token) {
      setStatus("error");
      setError("Verification token is missing.");
      return;
    }
    void api.verifyEmail(token).then(() => setStatus("ok")).catch((err) => {
      setStatus("error");
      setError(err instanceof Error ? err.message : "Verification failed");
    });
  }, [params]);

  return (
    <div className="auth-screen">
      <div className="auth-panel">
        <Link className="brand" to="/">Saker <span>Code</span></Link>
        <h1>Email verification</h1>
        {status === "working" && <p className="muted">Verifying your account…</p>}
        {status === "ok" && <p>Verified. Your account is ready.</p>}
        {status === "error" && <div className="error">{error}</div>}
        <Link to="/login"><button className="primary" type="button">Continue to sign in</button></Link>
      </div>
      <AuthAside />
    </div>
  );
}
