import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { usePageTitle } from "../lib/pageTitle";
import { BRAND } from "../brand";
import Login from "./Login";
import Signup from "./Signup";
import { safeNext, sharedSignIn, signInUrl } from "../lib/sharedSignIn";

function Waiting({ text, error, onRetry }: { text: string; error?: string; onRetry?: () => void }) {
  return (
    <div className="handoff-screen" role="status">
      {error ? (
        <div className="handoff-card">
          <strong>Couldn't sign you in</strong>
          <p>{error}</p>
          {onRetry && <button type="button" className="primary" onClick={onRetry}>Sign in again</button>}
        </div>
      ) : (
        <><span className="handoff-spinner" aria-hidden="true" />{text}</>
      )}
    </div>
  );
}

/** /login and /signup: one Saker sign-in, shared with Saker Work. */
export function SakerSignIn({ mode }: { mode: "login" | "register" }) {
  const [params] = useSearchParams();
  const location = useLocation();
  usePageTitle(mode === "register" ? "/signup" : "/login");
  const next = safeNext(params.get("next") || (location.state as { from?: string } | null)?.from);
  useEffect(() => {
    if (sharedSignIn) window.location.replace(signInUrl(next, mode));
  }, [mode, next]);
  if (!sharedSignIn) return mode === "register" ? <Signup /> : <Login />;
  return <Waiting text="Taking you to Saker sign-in…" />;
}

/** /auth/continue#token=…&next=… : finish a sign-in that happened in Saker Work. */
export function AuthContinue() {
  const navigate = useNavigate();
  const { refresh } = useAuth();
  const [error, setError] = useState("");
  const started = useRef(false);
  usePageTitle("/login", "Signing in · Saker Code");
  const hash = new URLSearchParams(window.location.hash.replace(/^#/, ""));
  const next = safeNext(hash.get("next"));

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    const token = hash.get("token");
    window.history.replaceState({}, "", window.location.pathname);
    if (!token) { setError("This sign-in link is incomplete."); return; }
    api.handoff(token)
      .then(() => refresh())
      .then(() => navigate(next, { replace: true }))
      .catch((err) => setError(err instanceof Error ? err.message : "Sign in again to continue."));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return <Waiting text="Signing you in to Saker Code…" error={error} onRetry={() => window.location.assign(signInUrl(next))} />;
}

/** /auth/signout?from=work : Saker Work signed out, so sign out here too and go back. */
export function AuthSignOut() {
  const started = useRef(false);
  usePageTitle("/login", "Signing out · Saker");
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    void api.logout().catch(() => undefined).finally(() => window.location.replace(`${BRAND.workUrl.replace(/\/$/, "")}/#/`));
  }, []);
  return <Waiting text="Signing you out…" />;
}
